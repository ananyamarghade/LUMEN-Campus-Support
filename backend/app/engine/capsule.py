import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.engine.signals import parse_iso
from backend.app.models import (
    ActionItem,
    Assessment,
    CapsuleAccessLog,
    ContextCapsule,
    Course,
    Finding,
    SignalObservation,
    Student,
)

ALLOWED_SECTIONS = {
    "what_changed_and_when",
    "evidence_timeline",
    "actions_and_trend",
    "upcoming_deadlines",
    "wellbeing_trend",
}


def build_capsule_snapshot(
    db: Session,
    student_id: str,
    sections: list[str],
) -> dict[str, Any]:
    chosen = [s for s in sections if s in ALLOWED_SECTIONS]
    student = db.query(Student).filter(Student.id == student_id).first()
    finding = (
        db.query(Finding)
        .filter(Finding.student_id == student_id, Finding.finding_key == "PRIMARY")
        .first()
    )
    courses = db.query(Course).filter(Course.student_id == student_id).all()
    course_names = {c.course_id: c.name for c in courses}

    snapshot: dict[str, Any] = {
        "student_name": student.name if student else "Student",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "included_sections": chosen,
    }

    if "what_changed_and_when" in chosen:
        if finding:
            snapshot["what_changed_and_when"] = {
                "state": finding.state,
                "primary_pattern": finding.primary_pattern,
                "secondary_pattern": finding.secondary_pattern,
                "course_name": course_names.get(finding.course_id, "Multiple courses") if finding.course_id else "Multiple courses",
                "strength_label": finding.strength_label,
                "onset_at": finding.onset_at,
                "summary": finding.summary_text,
            }
        else:
            snapshot["what_changed_and_when"] = {
                "state": "HEALTHY",
                "summary": "No active pattern findings.",
            }

    if "evidence_timeline" in chosen:
        ledger = json.loads(finding.evidence_ledger_json) if finding else {"support": [], "counter_evidence": []}
        obs_rows = (
            db.query(SignalObservation)
            .filter(SignalObservation.student_id == student_id, SignalObservation.in_alarm == True)
            .order_by(SignalObservation.observed_at.asc())
            .all()
        )
        timeline = [
            {
                "course_name": course_names.get(o.course_id, o.course_id),
                "signal": o.signal_name,
                "observed_at": o.observed_at,
                "week_index": o.week_index,
                "onset_at": o.onset_at,
            }
            for o in obs_rows
        ]
        snapshot["evidence_timeline"] = {
            "support": ledger.get("support", []),
            "counter_evidence": ledger.get("counter_evidence", []),
            "alarm_markers": timeline,
        }

    if "actions_and_trend" in chosen:
        actions = (
            db.query(ActionItem)
            .filter(ActionItem.student_id == student_id)
            .order_by(ActionItem.updated_at.desc())
            .all()
        )
        snapshot["actions_and_trend"] = [
            {
                "title": a.title,
                "route": a.route,
                "status": a.status,
                "completed_at": a.completed_at.strftime("%Y-%m-%d") if a.completed_at else None,
                "recovery_status": a.recovery_status,
                "recovery_label": a.recovery_label,
            }
            for a in actions
        ]

    if "upcoming_deadlines" in chosen:
        all_obs = (
            db.query(SignalObservation)
            .filter(SignalObservation.student_id == student_id)
            .order_by(SignalObservation.observed_at.asc())
            .all()
        )
        ref_now = parse_iso(all_obs[-1].observed_at) if all_obs else parse_iso("2026-12-07T10:00:00Z")
        assessments = (
            db.query(Assessment)
            .filter(Assessment.student_id == student_id)
            .order_by(Assessment.due_at.asc())
            .all()
        )
        upcoming = []
        for a in assessments:
            due_dt = parse_iso(a.due_at)
            if due_dt >= ref_now:
                upcoming.append(
                    {
                        "course_name": course_names.get(a.course_id, a.course_id),
                        "title": a.title,
                        "due_at": a.due_at,
                        "weight_pct": a.weight_pct,
                    }
                )
        snapshot["upcoming_deadlines"] = upcoming[:8]

    if "wellbeing_trend" in chosen:
        from backend.app.wellbeing.db import WellbeingSessionLocal
        from backend.app.wellbeing.models import ConsentRecord, WellbeingFinding

        wb_db = WellbeingSessionLocal()
        try:
            consent = (
                wb_db.query(ConsentRecord)
                .filter(
                    ConsentRecord.student_id == student_id,
                    ConsentRecord.scope == "capsule_sharing",
                    ConsentRecord.granted_at.isnot(None),
                    ConsentRecord.revoked_at.is_(None),
                )
                .first()
            )
            wb_finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == student_id).first()
            if consent and wb_finding:
                snapshot["wellbeing_trend"] = {
                    "state": wb_finding.state,
                    "strength_label": wb_finding.strength_label,
                    "onset_at": wb_finding.onset_at,
                    "summary": wb_finding.summary_text,
                    "trend_statements": json.loads(wb_finding.statements_json or "[]"),
                    "context_link": wb_finding.context_link_text,
                }
            else:
                snapshot["wellbeing_trend"] = {
                    "state": "UNAVAILABLE",
                    "summary": "Wellbeing trend statements require active capsule sharing consent.",
                    "trend_statements": [],
                }
        finally:
            wb_db.close()

    return snapshot


def create_context_capsule(
    db: Session,
    student_id: str,
    title: str,
    sections: list[str],
    expires_hours: int = 72,
    view_limit: int | None = None,
) -> ContextCapsule:
    chosen = [s for s in sections if s in ALLOWED_SECTIONS]
    if not chosen:
        raise ValueError("at_least_one_section_required")
    snapshot = build_capsule_snapshot(db, student_id, chosen)
    now = datetime.now(timezone.utc)
    capsule = ContextCapsule(
        id=f"cap_{secrets.token_hex(6)}",
        student_id=student_id,
        token=secrets.token_urlsafe(24),
        title=title.strip() or "Academic Context Capsule",
        sections_json=json.dumps(chosen),
        snapshot_json=json.dumps(snapshot),
        expires_at=now + timedelta(hours=max(1, min(720, expires_hours))),
        view_limit=view_limit if (view_limit is not None and view_limit > 0) else None,
        view_count=0,
        revoked=False,
        created_at=now,
    )
    db.add(capsule)
    db.commit()
    return capsule


def read_shared_capsule(
    db: Session,
    token: str,
    viewer_context: str,
) -> tuple[ContextCapsule | None, str | None]:
    capsule = db.query(ContextCapsule).filter(ContextCapsule.token == token).first()
    if not capsule:
        return None, "capsule_not_found"
    if capsule.revoked:
        return None, "capsule_revoked"
    now = datetime.now(timezone.utc)
    exp = capsule.expires_at.replace(tzinfo=timezone.utc) if capsule.expires_at.tzinfo is None else capsule.expires_at
    if now > exp:
        return None, "capsule_expired"
    if capsule.view_limit is not None and capsule.view_count >= capsule.view_limit:
        return None, "capsule_view_limit_reached"

    capsule.view_count += 1
    db.add(
        CapsuleAccessLog(
            capsule_id=capsule.id,
            accessed_at=now,
            viewer_context=viewer_context[:200],
            sections_shared_json=capsule.sections_json,
        )
    )
    db.commit()
    return capsule, None
