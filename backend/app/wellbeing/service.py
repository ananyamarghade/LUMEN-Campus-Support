import csv
import io
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.engine.capsule import ALLOWED_SECTIONS, create_context_capsule
from backend.app.models import CapsuleAccessLog, ContextCapsule, Course, Finding, Student
from backend.app.sse import broker
from backend.app.wellbeing.config import (
    load_campus_directory_config,
    load_desks_config,
    load_helplines_config,
    load_templates_config,
    load_vocabulary_config,
    load_wellbeing_engine_config,
    load_wellbeing_patterns_config,
)
from backend.app.wellbeing.engine import (
    compute_wellbeing_series,
    get_adaptive_checkin_form,
    recompute_wellbeing_for_student,
)
from backend.app.wellbeing.models import (
    CheckIn,
    ConsentRecord,
    FollowUp,
    OfficerReview,
    SupportRequest,
    SupportRequestEvent,
    UrgentRequest,
    WellbeingAccount,
    WellbeingAuditLog,
    WellbeingEvidence,
    WellbeingFinding,
)
from backend.app.wellbeing.policy import record_audit
from backend.app.wellbeing.retention import get_retention_days
from backend.app.wellbeing.security import decrypt_note, encrypt_note


def _valid_sources() -> set[str]:
    vocab = load_vocabulary_config()
    return set(vocab.get("allowed_sources") or ["Demo history", "Your check-in", "Student Services desk", "Imported file"])


def _consent_scope_defs() -> list[dict[str, Any]]:
    vocab = load_vocabulary_config()
    return list(vocab.get("consent_scopes") or [])


def _category_department_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for desk in load_desks_config():
        default_cat = str(desk.get("category") or "")
        if default_cat and default_cat not in mapping:
            mapping[default_cat] = str(desk["department"])
        for cat_item in desk.get("categories") or []:
            key = str(cat_item.get("key") or "")
            if key and key not in mapping:
                mapping[key] = str(desk["department"])
    return mapping


def _allowed_capsule_sections() -> set[str]:
    vocab = load_vocabulary_config()
    secs = vocab.get("capsule_sections") or []
    return {str(s["key"]) for s in secs} if secs else set(ALLOWED_SECTIONS)


def has_consent(wb_db: Session, student_id: str, scope: str) -> bool:
    row = (
        wb_db.query(ConsentRecord)
        .filter(ConsentRecord.student_id == student_id, ConsentRecord.scope == scope)
        .first()
    )
    return bool(row and row.granted_at is not None and row.revoked_at is None)


def list_consents(wb_db: Session, student_id: str) -> list[dict[str, Any]]:
    rows = {
        r.scope: r
        for r in wb_db.query(ConsentRecord).filter(ConsentRecord.student_id == student_id).all()
    }
    scope_defs = _consent_scope_defs()
    result = []
    for item in scope_defs:
        scope = str(item["scope"])
        r = rows.get(scope)
        active = bool(r and r.granted_at is not None and r.revoked_at is None)
        result.append(
            {
                "scope": scope,
                "label": str(item.get("label", scope)),
                "active": active,
                "description": str(item.get("description", "")),
                "default_on": bool(item.get("default_on", False)),
                "granted_at": r.granted_at.isoformat() if r and r.granted_at else None,
                "revoked_at": r.revoked_at.isoformat() if r and r.revoked_at else None,
            }
        )
    return result


def update_consent_scope(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    scope: str,
    granted: bool,
) -> dict[str, Any]:
    valid_scopes = {str(s["scope"]) for s in _consent_scope_defs()}
    if scope not in valid_scopes:
        raise HTTPException(status_code=400, detail=f"invalid_consent_scope:{scope}")
    now = datetime.now(timezone.utc)
    row = (
        wb_db.query(ConsentRecord)
        .filter(ConsentRecord.student_id == account.id, ConsentRecord.scope == scope)
        .first()
    )
    if not row:
        row = ConsentRecord(student_id=account.id, scope=scope)
        wb_db.add(row)

    deleted_counts: dict[str, int] = {}
    if granted:
        row.granted_at = now
        row.revoked_at = None
        record_audit(wb_db, actor=f"student:{account.id}", action="consent_granted", target=scope)
    else:
        row.revoked_at = now
        if scope == "checkins":
            deleted_counts["checkins"] = wb_db.query(CheckIn).filter(CheckIn.student_id == account.id).delete()
            f = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
            if f:
                wb_db.query(WellbeingEvidence).filter(WellbeingEvidence.finding_id == f.id).delete()
                wb_db.delete(f)
        elif scope == "support_request_sharing":
            reqs = wb_db.query(SupportRequest).filter(SupportRequest.student_id == account.id).all()
            req_ids = [r.id for r in reqs]
            if req_ids:
                wb_db.query(FollowUp).filter(FollowUp.request_id.in_(req_ids)).delete(synchronize_session=False)
                wb_db.query(SupportRequestEvent).filter(SupportRequestEvent.request_id.in_(req_ids)).delete(
                    synchronize_session=False
                )
                deleted_counts["support_requests"] = wb_db.query(SupportRequest).filter(
                    SupportRequest.id.in_(req_ids)
                ).delete(synchronize_session=False)
        elif scope == "capsule_sharing":
            updated = (
                wb_db.query(SupportRequest)
                .filter(SupportRequest.student_id == account.id, SupportRequest.capsule_id.isnot(None))
                .all()
            )
            for req in updated:
                req.capsule_id = None
                req.capsule_sections_json = "[]"
            deleted_counts["detached_capsules"] = len(updated)
            if academic_db is not None:
                caps = academic_db.query(ContextCapsule).filter(ContextCapsule.student_id == account.id).all()
                for c in caps:
                    c.revoked = True
                academic_db.commit()
        elif scope == "staff_contact_suggestion":
            f = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
            if f:
                f.clarifying_routed_department = None
        elif scope == "officer_review":
            deleted_counts["officer_reviews"] = wb_db.query(OfficerReview).filter(
                OfficerReview.student_id == account.id,
                OfficerReview.trigger_source == "academic_pattern_consent",
                OfficerReview.status == "pending",
            ).delete(synchronize_session=False)
        record_audit(wb_db, actor=f"student:{account.id}", action="consent_revoked_and_data_deleted", target=scope)

    wb_db.commit()
    if scope in ("checkins", "support_request_sharing") and has_consent(wb_db, account.id, "checkins"):
        recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db)
        wb_db.commit()
    return {"scope": scope, "active": granted, "deleted": deleted_counts}


def submit_checkin(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    *,
    week_start: str | None,
    stress: int | None,
    overwhelm: int | None,
    connection: int | None,
    routine: int | None,
    financial_strain: int | None,
    help_topic: str | None = None,
    wants_support: bool,
    note: str | None,
    source: str = "Your check-in",
    submitted_at: datetime | None = None,
) -> dict[str, Any]:
    if not has_consent(wb_db, account.id, "checkins"):
        raise HTTPException(status_code=403, detail="checkins_consent_required")
    if source not in _valid_sources():
        raise HTTPException(status_code=400, detail="invalid_source_tag")

    vocab = load_vocabulary_config()
    valid_topics = {str(item["key"]) for item in (vocab.get("help_topic_options") or [])}
    if help_topic is not None and help_topic != "" and help_topic not in valid_topics:
        raise HTTPException(status_code=400, detail="invalid_help_topic")

    for field_name, val in (
        ("stress", stress),
        ("overwhelm", overwhelm),
        ("connection", connection),
        ("routine", routine),
        ("financial_strain", financial_strain),
    ):
        if val is not None and not (1 <= int(val) <= 5):
            raise HTTPException(status_code=400, detail=f"invalid_rating_range:{field_name}")

    now = submitted_at or datetime.now(timezone.utc)
    wk = week_start or (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")
    enc_note = encrypt_note(note)

    existing = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == account.id, CheckIn.week_start == wk)
        .first()
    )
    if existing:
        existing.submitted_at = now
        existing.stress = stress
        existing.overwhelm = overwhelm
        existing.connection = connection
        existing.routine = routine
        existing.financial_strain = financial_strain if account.financial_strain_enabled else None
        if help_topic is not None:
            existing.help_topic = help_topic or None
        existing.wants_support = wants_support
        if enc_note is not None:
            existing.note_encrypted = enc_note
        existing.source = source
        row = existing
    else:
        row = CheckIn(
            id=f"chk_{secrets.token_hex(6)}",
            student_id=account.id,
            week_start=wk,
            submitted_at=now,
            stress=stress,
            overwhelm=overwhelm,
            connection=connection,
            routine=routine,
            financial_strain=financial_strain if account.financial_strain_enabled else None,
            help_topic=help_topic or None,
            wants_support=wants_support,
            note_encrypted=enc_note,
            source=source,
        )
        wb_db.add(row)

    if wants_support:
        existing_rev = (
            wb_db.query(OfficerReview)
            .filter(
                OfficerReview.student_id == account.id,
                OfficerReview.trigger_source == "student_requested",
                OfficerReview.status == "pending",
            )
            .first()
        )
        if not existing_rev:
            wb_db.add(
                OfficerReview(
                    id=f"rev_{secrets.token_hex(6)}",
                    student_id=account.id,
                    trigger_source="student_requested",
                    status="pending",
                    reason="",
                    created_at=now,
                )
            )

    record_audit(wb_db, actor=f"student:{account.id}", action="checkin_recorded", target=wk)
    wb_db.commit()
    finding = recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    return {"id": row.id, "week_start": row.week_start, "help_topic": row.help_topic, "source": row.source, "finding_state": finding.state}


def answer_wellbeing_question(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    finding_id: str,
    selected_option: str,
) -> dict[str, Any]:
    finding = (
        wb_db.query(WellbeingFinding)
        .filter(WellbeingFinding.id == finding_id, WellbeingFinding.student_id == account.id)
        .first()
    )
    if not finding:
        raise HTTPException(status_code=404, detail="wellbeing_finding_not_found")
    q_cfg = load_wellbeing_patterns_config()["clarifying_question"]
    if selected_option not in q_cfg["options"]:
        raise HTTPException(status_code=400, detail="invalid_clarifying_option")

    opt = q_cfg["options"][selected_option]
    finding.clarifying_answer = selected_option
    finding.clarifying_routed_department = opt["routed_department"] or None
    finding.updated_at = datetime.now(timezone.utc)
    record_audit(wb_db, actor=f"student:{account.id}", action="wellbeing_question_answered", target=selected_option)
    wb_db.commit()
    return build_wellbeing_home(wb_db, academic_db, account)


def _desk_typical_response_days(wb_db: Session) -> dict[str, float | None]:
    responded = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.first_response_at.isnot(None))
        .all()
    )
    by_dept: dict[str, list[float]] = {}
    for r in responded:
        c_at = r.created_at.replace(tzinfo=timezone.utc) if r.created_at.tzinfo is None else r.created_at
        f_at = r.first_response_at.replace(tzinfo=timezone.utc) if r.first_response_at.tzinfo is None else r.first_response_at
        days = max(0.1, (f_at - c_at).total_seconds() / 86400.0)
        by_dept.setdefault(r.department, []).append(days)
    return {
        dept: round(float(np.median(vals)), 1)
        for dept, vals in by_dept.items()
    }


def _is_desk_open_now(desk: dict[str, Any], now: datetime) -> bool:
    if now.weekday() not in desk.get("days", []):
        return False
    cur_hhmm = now.strftime("%H:%M")
    return desk["open_time"] <= cur_hhmm <= desk["close_time"]


def get_campus_directory_ranked(
    clarifying_answer: str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    desks = load_campus_directory_config()
    ref_now = now or datetime.now(timezone.utc)
    scored: list[tuple[int, dict[str, Any]]] = []
    for idx, d in enumerate(desks):
        match_score = 1 if (clarifying_answer and clarifying_answer in d.get("tags", [])) else 0
        item = dict(d)
        item["recommended"] = bool(match_score)
        item["open_now"] = _is_desk_open_now(d, ref_now)
        scored.append((-match_score * 100 + idx, item))
    scored.sort(key=lambda x: x[0])
    return [item for _, item in scored]


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _notify_campus_desk(endpoint_path: str, payload: dict[str, Any]) -> None:
    import httpx
    from backend.app.env_config import get_campus_lms_url, get_inprocess_campus_client, get_webhook_secret

    try:
        inproc = get_inprocess_campus_client()
        if inproc is not None:
            inproc.post(
                endpoint_path,
                json=payload,
                headers={"X-Service-Secret": get_webhook_secret()},
            )
            return
        httpx.post(
            f"{get_campus_lms_url()}{endpoint_path}",
            json=payload,
            headers={"X-Service-Secret": get_webhook_secret()},
            timeout=3.0,
        )
    except Exception:
        return


def _build_journey_steps(
    req: SupportRequest,
    events: list[SupportRequestEvent],
    latest_followup: FollowUp | None,
    typical_days: float | None,
    ref_now: datetime,
) -> list[dict[str, Any]]:
    vocab = load_vocabulary_config()
    step_defs = list(vocab.get("journey_steps") or [])
    c_at = _as_utc(req.created_at) or ref_now
    f_resp = _as_utc(req.first_response_at)
    assigned_dt: datetime | None = None
    resolved_dt: datetime | None = None
    followup_dt = _as_utc(latest_followup.created_at) if latest_followup else None
    for ev in events:
        ev_dt = _as_utc(ev.occurred_at)
        if ev.event_type == "assigned" and assigned_dt is None:
            assigned_dt = ev_dt
        elif ev.event_type == "resolved" or (ev.event_type == "status_changed" and "resolved" in (ev.detail or "").lower()):
            if resolved_dt is None:
                resolved_dt = ev_dt
        elif ev.event_type in ("followup_sent", "followup") and followup_dt is None:
            followup_dt = ev_dt

    seen_done = f_resp is not None or req.status in ("in_progress", "resolved")
    with_person_done = assigned_dt is not None or (req.assignee and req.assignee != "Unassigned") or req.status in ("in_progress", "resolved")
    followup_done = followup_dt is not None
    closed_done = req.status == "resolved"

    step_status_map = {
        "sent": True,
        "seen": seen_done,
        "with_person": with_person_done,
        "followup": followup_done,
        "closed": closed_done,
    }
    closed_ref = resolved_dt or (_as_utc(req.updated_at) if closed_done else None)
    sent_end = f_resp or (closed_ref or ref_now)
    sent_days = round(max(0.0, (sent_end - c_at).total_seconds() / 86400.0), 1)
    seen_start = f_resp
    seen_end = assigned_dt or (closed_ref or ref_now if closed_done else ref_now)
    seen_days = round(max(0.0, (seen_end - seen_start).total_seconds() / 86400.0), 1) if (seen_start and seen_end) else 0.0
    person_start = assigned_dt or f_resp
    person_end = closed_ref or ref_now
    person_days = round(max(0.0, (person_end - person_start).total_seconds() / 86400.0), 1) if (person_start and person_end) else 0.0
    fu_days = round(max(0.0, (ref_now - followup_dt).total_seconds() / 86400.0), 1) if followup_dt else 0.0
    closed_days = round(max(0.0, (ref_now - closed_ref).total_seconds() / 86400.0), 1) if (closed_done and closed_ref) else 0.0

    days_map = {
        "sent": sent_days,
        "seen": seen_days,
        "with_person": person_days,
        "followup": fu_days,
        "closed": closed_days,
    }

    current_key = "closed" if closed_done else ("followup" if followup_done else ("with_person" if with_person_done else ("seen" if seen_done else "sent")))
    steps_out: list[dict[str, Any]] = []
    for sd in step_defs:
        key = str(sd["key"])
        days_here = days_map.get(key, 0.0)
        exceeded = bool(
            typical_days is not None
            and key in ("sent", "seen", "with_person")
            and days_here > float(typical_days)
        )
        steps_out.append(
            {
                "key": key,
                "label": str(sd["label"]),
                "completed": bool(step_status_map.get(key, False)),
                "current": key == current_key,
                "days": days_here,
                "exceeded_typical": exceeded,
            }
        )
    return steps_out


def serialize_support_request(
    wb_db: Session,
    academic_db: Session | None,
    req: SupportRequest,
    typical_map: dict[str, float | None],
    now: datetime | None = None,
) -> dict[str, Any]:
    ref_now = now or datetime.now(timezone.utc)
    c_at = _as_utc(req.created_at) or ref_now
    days_open = round((ref_now - c_at).total_seconds() / 86400.0, 1)

    events = (
        wb_db.query(SupportRequestEvent)
        .filter(SupportRequestEvent.request_id == req.id)
        .order_by(SupportRequestEvent.occurred_at.asc())
        .all()
    )
    latest_followup = (
        wb_db.query(FollowUp)
        .filter(FollowUp.request_id == req.id)
        .order_by(FollowUp.created_at.desc())
        .first()
    )
    cooldown_h = int(load_wellbeing_engine_config()["process_signals"]["followup_cooldown_hours"])
    can_followup = req.status != "resolved"
    next_followup_at: str | None = None
    if latest_followup:
        f_dt = _as_utc(latest_followup.created_at) or ref_now
        unlock_at = f_dt + timedelta(hours=cooldown_h)
        if ref_now < unlock_at:
            can_followup = False
            next_followup_at = unlock_at.isoformat()

    capsule_logs: list[dict[str, Any]] = []
    if req.capsule_id and academic_db is not None:
        logs = (
            academic_db.query(CapsuleAccessLog)
            .filter(CapsuleAccessLog.capsule_id == req.capsule_id)
            .order_by(CapsuleAccessLog.accessed_at.desc())
            .all()
        )
        capsule_logs = [
            {
                "id": lg.id,
                "accessed_at": lg.accessed_at.isoformat(),
                "viewer_context": lg.viewer_context,
                "sections_shared": json.loads(lg.sections_shared_json),
            }
            for lg in logs
        ]

    typical_days = typical_map.get(req.department)
    journey_steps = _build_journey_steps(req, events, latest_followup, typical_days, ref_now)
    vocab = load_vocabulary_config()
    closure_cfg = vocab.get("closure_options") or {}

    return {
        "id": req.id,
        "student_id": req.student_id,
        "department": req.department,
        "category": req.category,
        "status": req.status,
        "assignee": req.assignee,
        "followup_due_at": req.followup_due_at.isoformat() if req.followup_due_at else None,
        "created_at": req.created_at.isoformat(),
        "first_response_at": req.first_response_at.isoformat() if req.first_response_at else None,
        "reply_status": "Replied" if req.first_response_at else "No reply yet",
        "days_open": days_open,
        "redirected_count": req.redirected_count,
        "typical_first_response_days": typical_days,
        "journey_steps": journey_steps,
        "closure_pending": req.status == "resolved" and req.closure_answer is None,
        "closure_answer": req.closure_answer,
        "closure_outcome": req.closure_outcome,
        "closure_prompt": str(closure_cfg.get("question", "Did you get the help you needed?")),
        "closure_choices": list(closure_cfg.get("choices") or []),
        "capsule_id": req.capsule_id,
        "capsule_sections": json.loads(req.capsule_sections_json or "[]"),
        "capsule_access_log": capsule_logs,
        "can_followup": can_followup,
        "next_followup_at": next_followup_at,
        "source": req.source,
        "events": [
            {
                "id": ev.id,
                "event_type": ev.event_type,
                "occurred_at": ev.occurred_at.isoformat(),
                "department": ev.department,
                "detail": ev.detail,
                "source": ev.source,
            }
            for ev in events
        ],
    }


def create_support_request(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    *,
    category: str,
    department: str | None,
    attach_capsule: bool,
    capsule_sections: list[str],
    detail: str = "",
) -> dict[str, Any]:
    if not has_consent(wb_db, account.id, "support_request_sharing"):
        raise HTTPException(status_code=403, detail="support_request_sharing_consent_required")

    dept_map = _category_department_map()
    vocab = load_vocabulary_config()
    defaults = vocab.get("defaults") or {}
    allowed_secs = _allowed_capsule_sections()
    dept = department or dept_map.get(category, "Student Affairs")
    now = datetime.now(timezone.utc)
    cap_id: str | None = None
    confirmed_sections: list[str] = []

    if attach_capsule:
        if not has_consent(wb_db, account.id, "capsule_sharing"):
            raise HTTPException(status_code=403, detail="capsule_sharing_consent_required")
        if academic_db is None:
            raise HTTPException(status_code=500, detail="academic_db_unavailable")
        confirmed_sections = [s for s in capsule_sections if s in allowed_secs]
        if not confirmed_sections:
            raise HTTPException(status_code=400, detail="at_least_one_capsule_section_required")
        cap = create_context_capsule(
            academic_db,
            student_id=account.id,
            title=f"Support Context for {dept}",
            sections=confirmed_sections,
            expires_hours=int(defaults.get("capsule_attach_expires_hours", 168)),
            view_limit=int(defaults.get("capsule_attach_view_limit", 20)),
        )
        cap_id = cap.id

    req = SupportRequest(
        id=f"req_{secrets.token_hex(6)}",
        student_id=account.id,
        department=dept,
        category=category,
        status="open",
        created_at=now,
        updated_at=now,
        redirected_count=0,
        capsule_id=cap_id,
        capsule_sections_json=json.dumps(confirmed_sections),
        source="Student Services desk",
    )
    wb_db.add(req)
    wb_db.flush()
    ev_detail = detail.strip() or f"Support request submitted to {dept}."
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="request_created",
            occurred_at=now,
            department=dept,
            detail=ev_detail,
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"student:{account.id}", action="support_request_created", target=f"{req.id}:{dept}")
    wb_db.commit()
    if has_consent(wb_db, account.id, "checkins"):
        recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
        wb_db.commit()
    _notify_campus_desk(
        "/desk/api/requests/upsert",
        {
            "id": req.id,
            "student_id": account.id,
            "department": dept,
            "category": category,
            "status": "open",
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "detail": ev_detail,
        },
    )
    broker.publish(account.id, "request_updated", {"student_id": account.id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def create_batch_support_requests(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    *,
    departments: list[str],
    category: str = "",
    attach_capsule: bool,
    capsule_sections: list[str],
    detail: str = "",
) -> dict[str, Any]:
    if not has_consent(wb_db, account.id, "support_request_sharing"):
        raise HTTPException(status_code=403, detail="support_request_sharing_consent_required")
    desk_by_dept = {str(d["department"]): d for d in load_desks_config()}
    chosen_depts = [d for d in dict.fromkeys(departments) if d in desk_by_dept]
    if not chosen_depts:
        raise HTTPException(status_code=400, detail="at_least_one_valid_desk_required")

    vocab = load_vocabulary_config()
    defaults = vocab.get("defaults") or {}
    allowed_secs = _allowed_capsule_sections()
    now = datetime.now(timezone.utc)
    shared_cap_id: str | None = None
    confirmed_sections: list[str] = []

    if attach_capsule:
        if not has_consent(wb_db, account.id, "capsule_sharing"):
            raise HTTPException(status_code=403, detail="capsule_sharing_consent_required")
        if academic_db is None:
            raise HTTPException(status_code=500, detail="academic_db_unavailable")
        confirmed_sections = [s for s in capsule_sections if s in allowed_secs]
        if not confirmed_sections:
            raise HTTPException(status_code=400, detail="at_least_one_capsule_section_required")
        cap = create_context_capsule(
            academic_db,
            student_id=account.id,
            title=f"Support Context ({', '.join(chosen_depts)})",
            sections=confirmed_sections,
            expires_hours=int(defaults.get("capsule_attach_expires_hours", 168)),
            view_limit=int(defaults.get("capsule_attach_view_limit", 20)),
        )
        shared_cap_id = cap.id

    created_reqs: list[SupportRequest] = []
    for dept in chosen_depts:
        desk_cfg = desk_by_dept[dept]
        req_cat = category or str(desk_cfg.get("category") or "other")
        req = SupportRequest(
            id=f"req_{secrets.token_hex(6)}",
            student_id=account.id,
            department=dept,
            category=req_cat,
            status="open",
            created_at=now,
            updated_at=now,
            redirected_count=0,
            capsule_id=shared_cap_id,
            capsule_sections_json=json.dumps(confirmed_sections),
            source="Student Services desk",
        )
        wb_db.add(req)
        wb_db.flush()
        ev_detail = detail.strip() or f"Support request submitted to {dept}."
        wb_db.add(
            SupportRequestEvent(
                request_id=req.id,
                event_type="request_created",
                occurred_at=now,
                department=dept,
                detail=ev_detail,
                source="Student Services desk",
            )
        )
        record_audit(wb_db, actor=f"student:{account.id}", action="support_request_created", target=f"{req.id}:{dept}")
        _notify_campus_desk(
            "/desk/api/requests/upsert",
            {
                "id": req.id,
                "student_id": account.id,
                "department": dept,
                "category": req_cat,
                "status": "open",
                "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "detail": ev_detail,
            },
        )
        created_reqs.append(req)

    wb_db.commit()
    if has_consent(wb_db, account.id, "checkins"):
        recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
        wb_db.commit()
    typical = _desk_typical_response_days(wb_db)
    broker.publish(account.id, "request_updated", {"student_id": account.id, "count": len(created_reqs)})
    return {
        "capsule_id": shared_cap_id,
        "requests": [serialize_support_request(wb_db, academic_db, r, typical, now=now) for r in created_reqs],
    }


def submit_request_closure(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    request_id: str,
    answer: str,
) -> dict[str, Any]:
    vocab = load_vocabulary_config()
    valid_choices = {str(c["key"]) for c in (vocab.get("closure_options") or {}).get("choices", [])}
    norm_ans = answer.strip().lower()
    if norm_ans not in valid_choices:
        raise HTTPException(status_code=400, detail="invalid_closure_answer")

    req = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.id == request_id, SupportRequest.student_id == account.id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")

    now = datetime.now(timezone.utc)
    req.closure_answer = norm_ans
    req.closure_at = now
    req.updated_at = now
    if norm_ans in ("partly", "no"):
        req.status = "open"
        detail_txt = f"Student answered '{norm_ans}' on help check and reopened request with {req.department}."
        ev_type = "reopened_by_student"
    else:
        detail_txt = f"Student confirmed request resolved cleanly ('{norm_ans}')."
        ev_type = "closure_confirmed"

    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type=ev_type,
            occurred_at=now,
            department=req.department,
            detail=detail_txt,
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"student:{account.id}", action=f"closure_{norm_ans}", target=req.id)
    wb_db.commit()
    if norm_ans in ("partly", "no"):
        _notify_campus_desk(
            "/desk/api/requests/upsert",
            {
                "id": req.id,
                "student_id": account.id,
                "department": req.department,
                "category": req.category,
                "status": "open",
                "created_at": (_as_utc(req.created_at) or now).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "detail": detail_txt,
            },
        )
    if has_consent(wb_db, account.id, "checkins"):
        recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
        wb_db.commit()
    broker.publish(account.id, "request_updated", {"student_id": account.id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def create_urgent_request(wb_db: Session, account: WellbeingAccount) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    helplines = load_helplines_config()
    templates_cfg = load_templates_config()
    urg = UrgentRequest(
        id=f"urg_{secrets.token_hex(6)}",
        student_id=account.id,
        contact_ref=account.email,
        status="open",
        created_at=now,
        updated_at=now,
    )
    wb_db.add(urg)
    record_audit(wb_db, actor=f"student:{account.id}", action="urgent_help_requested", target=urg.id)
    wb_db.commit()
    return {
        "id": urg.id,
        "status": urg.status,
        "created_at": urg.created_at.isoformat(),
        "acknowledged_at": None,
        "acknowledged_by": None,
        "acknowledgement_label": "Pending on-call acknowledgement",
        "not_monitored_notice": str((templates_cfg.get("student_messages") or {}).get("urgent_not_monitored", helplines["notice"])),
        "emergency_steps": helplines["emergency_steps"],
        "helplines": helplines["helplines"],
    }


def list_student_urgent_requests(wb_db: Session, account: WellbeingAccount) -> list[dict[str, Any]]:
    rows = (
        wb_db.query(UrgentRequest)
        .filter(UrgentRequest.student_id == account.id)
        .order_by(UrgentRequest.created_at.desc())
        .limit(5)
        .all()
    )
    out = []
    for r in rows:
        ack_label = (
            f"Acknowledged by {r.acknowledged_by} at {r.acknowledged_at.strftime('%b %d %H:%M UTC')}"
            if r.acknowledged_at and r.acknowledged_by
            else "Pending on-call acknowledgement"
        )
        out.append(
            {
                "id": r.id,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
                "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
                "acknowledged_by": r.acknowledged_by,
                "action_note": r.action_note,
                "acknowledgement_label": ack_label,
            }
        )
    return out


def build_ui_config_payload() -> dict[str, Any]:
    vocab = load_vocabulary_config()
    templates_cfg = load_templates_config()
    helplines = load_helplines_config()
    return {
        "checkin_scales": vocab.get("checkin_scales") or {},
        "help_topic_options": vocab.get("help_topic_options") or [],
        "capsule_sections": vocab.get("capsule_sections") or [],
        "consent_scopes": vocab.get("consent_scopes") or [],
        "integration_scopes": vocab.get("integration_scopes") or [],
        "journey_steps": vocab.get("journey_steps") or [],
        "closure_options": vocab.get("closure_options") or {},
        "tour_steps": vocab.get("tour_steps") or [],
        "allowed_sources": vocab.get("allowed_sources") or [],
        "defaults": vocab.get("defaults") or {},
        "desks": load_desks_config(),
        "student_messages": templates_cfg.get("student_messages") or {},
        "helpline_notice": helplines["notice"],
    }


def send_request_followup(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    request_id: str,
) -> dict[str, Any]:
    req = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.id == request_id, SupportRequest.student_id == account.id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    if req.status == "resolved":
        raise HTTPException(status_code=400, detail="request_already_resolved")

    now = datetime.now(timezone.utc)
    cooldown_h = int(load_wellbeing_engine_config()["process_signals"]["followup_cooldown_hours"])
    latest = (
        wb_db.query(FollowUp)
        .filter(FollowUp.request_id == req.id)
        .order_by(FollowUp.created_at.desc())
        .first()
    )
    if latest:
        prev_dt = latest.created_at.replace(tzinfo=timezone.utc) if latest.created_at.tzinfo is None else latest.created_at
        if (now - prev_dt) < timedelta(hours=cooldown_h):
            raise HTTPException(status_code=429, detail="followup_rate_limited_48h")

    wb_db.add(FollowUp(request_id=req.id, created_at=now))
    capsule_note = ""
    if req.capsule_id and academic_db is not None:
        cap = academic_db.query(ContextCapsule).filter(ContextCapsule.id == req.capsule_id, ContextCapsule.revoked == False).first()
        if cap:
            capsule_note = f" Attached capsule link: /capsule/{cap.token}"

    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="followup_sent",
            occurred_at=now,
            department=req.department,
            detail=f"Student sent a follow-up to {req.department}.{capsule_note}",
            source="Student Services desk",
        )
    )
    req.updated_at = now
    record_audit(wb_db, actor=f"student:{account.id}", action="support_followup_sent", target=req.id)
    wb_db.commit()
    broker.publish(account.id, "request_updated", {"student_id": account.id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def attach_capsule_to_request(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    request_id: str,
    sections: list[str],
) -> dict[str, Any]:
    if not has_consent(wb_db, account.id, "capsule_sharing"):
        raise HTTPException(status_code=403, detail="capsule_sharing_consent_required")
    req = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.id == request_id, SupportRequest.student_id == account.id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    confirmed = [s for s in sections if s in ALLOWED_SECTIONS]
    if not confirmed:
        raise HTTPException(status_code=400, detail="at_least_one_capsule_section_required")
    if academic_db is None:
        raise HTTPException(status_code=500, detail="academic_db_unavailable")

    cap = create_context_capsule(
        academic_db,
        student_id=account.id,
        title=f"Support Context for {req.department}",
        sections=confirmed,
        expires_hours=168,
        view_limit=20,
    )
    now = datetime.now(timezone.utc)
    req.capsule_id = cap.id
    req.capsule_sections_json = json.dumps(confirmed)
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="capsule_attached",
            occurred_at=now,
            department=req.department,
            detail=f"Student attached a Context Capsule ({', '.join(confirmed)}).",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"student:{account.id}", action="capsule_attached", target=f"{req.id}:{cap.id}")
    wb_db.commit()
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def detach_capsule_from_request(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
    request_id: str,
) -> dict[str, Any]:
    req = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.id == request_id, SupportRequest.student_id == account.id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    now = datetime.now(timezone.utc)
    old_cap = req.capsule_id
    req.capsule_id = None
    req.capsule_sections_json = "[]"
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="capsule_detached",
            occurred_at=now,
            department=req.department,
            detail="Student detached the Context Capsule from this request.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"student:{account.id}", action="capsule_detached", target=f"{req.id}:{old_cap}")
    wb_db.commit()
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def _assert_staff_desk_access(staff: WellbeingAccount, req: SupportRequest) -> None:
    if staff.role in ("desk_staff", "services_staff") and staff.department:
        if req.department != staff.department:
            raise HTTPException(status_code=403, detail="cross_desk_access_denied")


def _read_desk_internal_note(req: SupportRequest, department: str) -> str:
    raw = decrypt_note(req.internal_note_encrypted)
    if not raw:
        return ""
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return str(parsed.get(department, ""))
    except Exception:
        return ""
    return ""


def _write_desk_internal_note(req: SupportRequest, department: str, note: str) -> None:
    raw = decrypt_note(req.internal_note_encrypted)
    notes_map: dict[str, str] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                notes_map = {str(k): str(v) for k, v in parsed.items()}
        except Exception:
            notes_map = {}
    notes_map[department] = note.strip()
    req.internal_note_encrypted = encrypt_note(json.dumps(notes_map))


def staff_list_desk_requests(
    wb_db: Session,
    staff: WellbeingAccount,
    status_filter: str | None = None,
    category_filter: str | None = None,
) -> dict[str, Any]:
    q = wb_db.query(SupportRequest)
    if staff.role in ("desk_staff", "services_staff") and staff.department:
        q = q.filter(SupportRequest.department == staff.department)
    if status_filter:
        q = q.filter(SupportRequest.status == status_filter)
    if category_filter:
        q = q.filter(SupportRequest.category == category_filter)
    reqs = q.order_by(SupportRequest.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    typical = _desk_typical_response_days(wb_db)
    acct_map = {a.id: a.name for a in wb_db.query(WellbeingAccount).all()}
    items = []
    for r in reqs:
        c_at = _as_utc(r.created_at) or now
        days_open = round((now - c_at).total_seconds() / 86400.0, 1)
        tip = typical.get(r.department)
        items.append(
            {
                "id": r.id,
                "student_id": r.student_id,
                "student_name": acct_map.get(r.student_id, r.student_id),
                "department": r.department,
                "category": r.category,
                "status": r.status,
                "assignee": r.assignee,
                "followup_due_at": r.followup_due_at.isoformat() if r.followup_due_at else None,
                "closure_outcome": r.closure_outcome,
                "closure_answer": r.closure_answer,
                "created_at": r.created_at.isoformat(),
                "first_response_at": r.first_response_at.isoformat() if r.first_response_at else None,
                "days_open": days_open,
                "typical_first_response_days": tip,
                "exceeded_typical": bool(r.first_response_at is None and tip is not None and days_open > tip),
                "redirected_count": r.redirected_count,
                "has_capsule": bool(r.capsule_id),
                "capsule_sections": json.loads(r.capsule_sections_json or "[]"),
                "source": r.source,
            }
        )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_listed_requests", target=f"{staff.department or 'all'}:{len(items)}")
    wb_db.commit()
    return {"requests": items, "department": staff.department, "typical_by_desk": typical}


def staff_get_request_detail(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    serialized = serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db))
    events = (
        wb_db.query(SupportRequestEvent)
        .filter(SupportRequestEvent.request_id == req.id)
        .order_by(SupportRequestEvent.occurred_at.asc())
        .all()
    )
    stated_need = events[0].detail if events else ""
    note_dept = staff.department if staff.role in ("desk_staff", "services_staff") and staff.department else req.department
    internal_note = _read_desk_internal_note(req, note_dept) if staff.role in ("desk_staff", "services_staff") else ""
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_read_request", target=f"{req.id}:{req.department}")
    wb_db.commit()
    serialized["stated_need"] = stated_need
    serialized["internal_note"] = internal_note
    return serialized


def staff_save_internal_note(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    note: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    dept = staff.department or req.department
    _write_desk_internal_note(req, dept, note)
    req.updated_at = datetime.now(timezone.utc)
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_saved_internal_note", target=f"{req.id}:{dept}")
    wb_db.commit()
    return {"id": req.id, "department": dept, "internal_note": _read_desk_internal_note(req, dept)}


def staff_set_followup_due(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    followup_due_at: str | None,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    parsed: datetime | None = None
    if followup_due_at and followup_due_at.strip():
        try:
            raw = followup_due_at.strip().replace("Z", "+00:00")
            parsed = datetime.fromisoformat(raw)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid_followup_date") from exc
    req.followup_due_at = parsed
    req.updated_at = datetime.now(timezone.utc)
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_set_followup_due", target=req.id)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db))


def staff_close_request_outcome(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    outcome: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    if req.first_response_at is None:
        req.first_response_at = now
    clean_outcome = outcome.strip() or f"Closed by {req.department}."
    req.status = "resolved"
    req.closure_outcome = clean_outcome
    req.closure_answer = None
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="resolved",
            occurred_at=now,
            department=req.department,
            detail=clean_outcome,
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_closed_outcome", target=req.id)
    wb_db.commit()
    recompute_wellbeing_for_student(wb_db, req.student_id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": "resolved"})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def staff_respond_request(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    detail: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    if req.first_response_at is None:
        req.first_response_at = now
    req.status = "in_progress"
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="staff_responded",
            occurred_at=now,
            department=req.department,
            detail=detail.strip() or f"{req.department} sent an initial reply.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_responded", target=req.id)
    wb_db.commit()
    recompute_wellbeing_for_student(wb_db, req.student_id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def staff_redirect_request(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    new_department: str,
    detail: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    old_dept = req.department
    req.department = new_department
    req.redirected_count += 1
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="redirected",
            occurred_at=now,
            department=new_department,
            detail=detail.strip() or f"Transferred from {old_dept} to {new_department}.",
            source="Student Services desk",
        )
    )
    record_audit(
        wb_db, actor=f"{staff.role}:{staff.id}", action="staff_redirected", target=f"{req.id}:{old_dept}->{new_department}"
    )
    wb_db.commit()
    recompute_wellbeing_for_student(wb_db, req.student_id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": req.status, "department": new_department})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def staff_resolve_request(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    detail: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    if req.first_response_at is None:
        req.first_response_at = now
    req.status = "resolved"
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="resolved",
            occurred_at=now,
            department=req.department,
            detail=detail.strip() or f"Request resolved by {req.department}.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_resolved", target=req.id)
    wb_db.commit()
    recompute_wellbeing_for_student(wb_db, req.student_id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": req.status, "department": req.department})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def staff_assign_request(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    assignee: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    clean_assignee = assignee.strip() or staff.name
    req.assignee = clean_assignee
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="assigned",
            occurred_at=now,
            department=req.department,
            detail=f"Assigned to {clean_assignee}.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_assigned", target=f"{req.id}:{assignee}")
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def staff_update_status_request(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
    status: str,
    detail: str = "",
) -> dict[str, Any]:
    if status not in ("open", "in_progress", "resolved"):
        raise HTTPException(status_code=400, detail="invalid_request_status")
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    now = datetime.now(timezone.utc)
    if req.first_response_at is None and status in ("in_progress", "resolved"):
        req.first_response_at = now
    req.status = status
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="status_changed",
            occurred_at=now,
            department=req.department,
            detail=detail.strip() or f"Status set to {status} by {req.department}.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_status_changed", target=f"{req.id}:{status}")
    wb_db.commit()
    recompute_wellbeing_for_student(wb_db, req.student_id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    broker.publish(req.student_id, "request_updated", {"student_id": req.student_id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


def list_checkin_history(wb_db: Session, account: WellbeingAccount) -> dict[str, Any]:
    rows = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == account.id)
        .order_by(CheckIn.week_start.desc())
        .all()
    )
    return {
        "checkins": [
            {
                "id": c.id,
                "week_start": c.week_start,
                "submitted_at": c.submitted_at.isoformat(),
                "stress": c.stress,
                "overwhelm": c.overwhelm,
                "connection": c.connection,
                "routine": c.routine,
                "financial_strain": c.financial_strain,
                "wants_support": c.wants_support,
                "has_note": bool(c.note_encrypted),
                "source": c.source,
            }
            for c in rows
        ]
    }


def build_manager_insights(wb_db: Session, actor: WellbeingAccount, min_cell_size: int = 5) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    all_reqs = wb_db.query(SupportRequest).all()
    total_count = len(all_reqs)
    responded_days: list[float] = []
    by_dept: dict[str, list[SupportRequest]] = {}
    weekly_counts: dict[str, int] = {}

    for d in load_desks_config():
        by_dept.setdefault(d["department"], [])

    for r in all_reqs:
        by_dept.setdefault(r.department, []).append(r)
        c_at = _as_utc(r.created_at) or now
        wk_key = c_at.strftime("%Y-W%W")
        weekly_counts[wk_key] = weekly_counts.get(wk_key, 0) + 1
        if r.first_response_at is not None:
            f_at = _as_utc(r.first_response_at) or c_at
            responded_days.append(max(0.1, (f_at - c_at).total_seconds() / 86400.0))

    department_breakdown: list[dict[str, Any]] = []
    all_desks_status: list[dict[str, Any]] = []
    suppressed_departments = 0
    for dept, reqs in sorted(by_dept.items()):
        cnt = len(reqs)
        if cnt < min_cell_size:
            suppressed_departments += 1
            all_desks_status.append(
                {
                    "department": dept,
                    "suppressed": True,
                    "request_count": None,
                    "display_note": "Not enough requests to show",
                }
            )
            continue

        dept_days: list[float] = []
        close_days: list[float] = []
        open_over_7d = 0
        redirected_cnt = 0
        closure_counts = {"yes": 0, "partly": 0, "no": 0}
        for r in reqs:
            c_at = _as_utc(r.created_at) or now
            if r.first_response_at is not None:
                f_at = _as_utc(r.first_response_at) or c_at
                dept_days.append(max(0.1, (f_at - c_at).total_seconds() / 86400.0))
            if r.status == "resolved":
                u_at = _as_utc(r.updated_at) or c_at
                close_days.append(max(0.1, (u_at - c_at).total_seconds() / 86400.0))
            elif (now - c_at).total_seconds() / 86400.0 > 7.0:
                open_over_7d += 1
            if r.redirected_count > 0:
                redirected_cnt += 1
            if r.closure_answer in closure_counts:
                closure_counts[r.closure_answer] += 1

        row_data = {
            "department": dept,
            "suppressed": False,
            "request_count": cnt,
            "open_count": sum(1 for r in reqs if r.status != "resolved"),
            "open_over_7_days_count": open_over_7d,
            "redirect_rate_pct": round((redirected_cnt / cnt) * 100.0, 1),
            "median_first_response_days": round(float(np.median(dept_days)), 1) if len(dept_days) >= min_cell_size else None,
            "median_close_days": round(float(np.median(close_days)), 1) if len(close_days) >= min_cell_size else None,
            "closure_counts": closure_counts,
            "display_note": None,
        }
        department_breakdown.append(row_data)
        all_desks_status.append(row_data)

    weekly_volume = [
        {"week": wk, "count": cnt if cnt >= min_cell_size else None, "suppressed": cnt < min_cell_size}
        for wk, cnt in sorted(weekly_counts.items())
    ]

    record_audit(wb_db, actor=f"{actor.role}:{actor.id}", action="viewed_manager_insights", target="aggregate")
    wb_db.commit()

    return {
        "min_cell_size": min_cell_size,
        "total_requests": total_count if total_count >= min_cell_size else None,
        "suppressed_small_cells": total_count < min_cell_size,
        "suppressed_department_count": suppressed_departments,
        "overall_median_first_response_days": round(float(np.median(responded_days)), 1) if len(responded_days) >= min_cell_size else None,
        "department_breakdown": department_breakdown,
        "all_desks_status": all_desks_status,
        "weekly_volume": weekly_volume,
    }


def build_manager_insights_csv(wb_db: Session, actor: WellbeingAccount, min_cell_size: int = 5) -> str:
    data = build_manager_insights(wb_db, actor, min_cell_size=min_cell_size)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "department",
            "request_count",
            "open_count",
            "open_over_7_days",
            "median_first_response_days",
            "median_close_days",
            "redirect_rate_pct",
            "closure_yes",
            "closure_partly",
            "closure_no",
            "note",
        ]
    )
    for row in data["all_desks_status"]:
        if row["suppressed"]:
            writer.writerow([row["department"], "", "", "", "", "", "", "", "", "", row["display_note"]])
        else:
            cc = row["closure_counts"]
            writer.writerow(
                [
                    row["department"],
                    row["request_count"],
                    row["open_count"],
                    row["open_over_7_days_count"],
                    row["median_first_response_days"] if row["median_first_response_days"] is not None else "Suppressed",
                    row["median_close_days"] if row["median_close_days"] is not None else "Suppressed",
                    row["redirect_rate_pct"],
                    cc["yes"],
                    cc["partly"],
                    cc["no"],
                    "",
                ]
            )
    return buf.getvalue()


def staff_read_attached_capsule(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
    _assert_staff_desk_access(staff, req)
    if not req.capsule_id:
        raise HTTPException(status_code=404, detail="no_capsule_attached")
    if not has_consent(wb_db, req.student_id, "capsule_sharing"):
        raise HTTPException(status_code=403, detail="capsule_sharing_revoked")
    if academic_db is None:
        raise HTTPException(status_code=500, detail="academic_db_unavailable")

    cap = academic_db.query(ContextCapsule).filter(ContextCapsule.id == req.capsule_id).first()
    if not cap or cap.revoked:
        raise HTTPException(status_code=410, detail="capsule_unavailable")

    now = datetime.now(timezone.utc)
    viewer_label = f"Desk: {req.department} ({staff.name})"
    cap.view_count += 1
    academic_db.add(
        CapsuleAccessLog(
            capsule_id=cap.id,
            accessed_at=now,
            viewer_context=viewer_label,
            sections_shared_json=cap.sections_json,
        )
    )
    academic_db.commit()

    record_audit(
        wb_db,
        actor=f"{staff.role}:{staff.id}",
        action="staff_read_capsule",
        target=f"{req.id}:{req.department}:{cap.id}",
    )
    wb_db.commit()
    return {
        "request_id": req.id,
        "department": req.department,
        "capsule_id": cap.id,
        "title": cap.title,
        "content": json.loads(cap.snapshot_json),
    }


def build_wellbeing_home(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
) -> dict[str, Any]:
    cfg = load_wellbeing_engine_config()
    pat_cfg = load_wellbeing_patterns_config()
    form = get_adaptive_checkin_form(wb_db, account)
    finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
    checkins = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == account.id)
        .order_by(CheckIn.week_start.asc())
        .all()
    )
    latest_checkin = checkins[-1] if checkins else None
    series = {
        sig: compute_wellbeing_series(checkins, sig, cfg)
        for sig in ("stress", "overwhelm", "connection", "routine", "financial_strain")
    }

    q_cfg = pat_cfg["clarifying_question"]
    clarifying_question = None
    if finding and finding.state in ("EMERGING", "MULTIPLE_PERSISTENT"):
        clarifying_question = {
            "finding_id": finding.id,
            "question_id": q_cfg["id"],
            "prompt": q_cfg["prompt"],
            "selected_option": finding.clarifying_answer,
            "options": [{"key": k, "label": v["label"]} for k, v in q_cfg["options"].items()],
        }

    routed_suggestion = None
    if (
        finding
        and finding.clarifying_routed_department
        and has_consent(wb_db, account.id, "staff_contact_suggestion")
    ):
        routed_suggestion = {
            "department": finding.clarifying_routed_department,
            "label": f"You told us: {finding.clarifying_answer.replace('_', ' ')} — suggested desk: {finding.clarifying_routed_department}",
        }

    what_we_noticed = None
    if finding:
        ev_rows = (
            wb_db.query(WellbeingEvidence)
            .filter(WellbeingEvidence.finding_id == finding.id)
            .all()
        )
        counter_ev_list = [e.detail for e in ev_rows if e.kind == "counter_evidence"]
        what_we_noticed = {
            "finding_id": finding.id,
            "state": finding.state,
            "primary_pattern": finding.primary_pattern,
            "patterns": json.loads(finding.patterns_json or "[]"),
            "strength_label": finding.strength_label,
            "onset_at": finding.onset_at,
            "summary": finding.summary_text,
            "statements": json.loads(finding.statements_json or "[]"),
            "counter_evidence": counter_ev_list,
            "watching_notes": json.loads(finding.watching_notes_json or "[]"),
            "context_link": finding.context_link_text,
            "academic_context": finding.academic_context_text,
            "trend_status": finding.trend_status,
            "clarifying_answer": finding.clarifying_answer,
            "source": latest_checkin.source if latest_checkin else "Demo history",
        }

    checkin_history = [
        {
            "id": c.id,
            "week_start": c.week_start,
            "stress": c.stress,
            "overwhelm": c.overwhelm,
            "connection": c.connection,
            "routine": c.routine,
            "financial_strain": c.financial_strain,
            "help_topic": c.help_topic,
            "wants_support": c.wants_support,
            "has_note": bool(c.note_encrypted),
            "source": c.source,
        }
        for c in reversed(checkins[-8:])
    ]

    latest_help_topic = latest_checkin.help_topic if latest_checkin else None
    all_desks = load_desks_config()
    vocab = load_vocabulary_config()
    templates_cfg = load_templates_config()
    sug_tpl = templates_cfg.get("suggestions") or {}
    topic_labels = {str(o["key"]): str(o["label"]) for o in (vocab.get("help_topic_options") or [])}
    ref_now = datetime.now(timezone.utc)

    your_options: list[dict[str, Any]] = []
    if latest_help_topic and latest_help_topic != "nothing_right_now":
        for d in all_desks:
            if d.get("counselling_only_if_asked") and latest_help_topic != "someone_to_talk_to":
                continue
            if latest_help_topic in (d.get("help_topics") or []):
                purpose = str(d.get("purpose") or d.get("description") or "")
                why_text = (
                    str(sug_tpl.get("family_or_money_why", ""))
                    if latest_help_topic == "family_or_money"
                    else str(sug_tpl.get("generic_desk_why", "")).format(
                        topic_label=topic_labels.get(latest_help_topic, latest_help_topic.replace("_", " ")),
                        desk_name=d.get("name", d["department"]),
                        desk_purpose_lower=purpose.lower(),
                    )
                )
                your_options.append(
                    {
                        "id": d["id"],
                        "department": d["department"],
                        "name": d.get("name", d["department"]),
                        "purpose": purpose,
                        "hours": d.get("hours", ""),
                        "location": d.get("location", ""),
                        "category": d.get("category", "other"),
                        "open_now": _is_desk_open_now(d, ref_now),
                        "why_seeing_this": why_text,
                    }
                )
    elif finding and finding.state in ("EMERGING", "MULTIPLE_PERSISTENT"):
        ans = finding.clarifying_answer
        for d in all_desks:
            if d.get("counselling_only_if_asked") and ans != "relationships":
                continue
            if ans and ans in (d.get("tags") or []):
                purpose = str(d.get("purpose") or d.get("description") or "")
                your_options.append(
                    {
                        "id": d["id"],
                        "department": d["department"],
                        "name": d.get("name", d["department"]),
                        "purpose": purpose,
                        "hours": d.get("hours", ""),
                        "location": d.get("location", ""),
                        "category": d.get("category", "other"),
                        "open_now": _is_desk_open_now(d, ref_now),
                        "why_seeing_this": (
                            f"You mentioned {ans.replace('_', ' ')} recently. "
                            f"{d.get('name', d['department'])} handles {purpose.lower()}"
                        ),
                    }
                )

    officer_reviews = [
        {
            "id": rv.id,
            "status": rv.status,
            "trigger_source": rv.trigger_source,
            "notice": str((templates_cfg.get("student_messages") or {}).get("officer_review_notice", "A support officer is reviewing this.")),
            "target_desk": rv.target_desk,
            "case_number": rv.case_number,
            "assigned_owner": rv.assigned_owner,
            "created_at": rv.created_at.isoformat(),
        }
        for rv in wb_db.query(OfficerReview)
        .filter(OfficerReview.student_id == account.id, OfficerReview.status.in_(["pending", "approved", "redirected"]))
        .order_by(OfficerReview.created_at.desc())
        .all()
    ]

    return {
        "adaptive_form": form,
        "what_we_noticed": what_we_noticed,
        "clarifying_question": clarifying_question,
        "routed_suggestion": routed_suggestion,
        "latest_help_topic": latest_help_topic,
        "your_options": your_options,
        "officer_reviews": officer_reviews,
        "urgent_requests": list_student_urgent_requests(wb_db, account),
        "series": series,
        "glance_charts": _build_glance_charts(checkins, series, vocab, templates_cfg),
        "recent_checkins": checkin_history,
        "helpline_notice": load_helplines_config()["notice"],
    }


def _build_glance_charts(
    checkins: list[CheckIn],
    series: dict[str, list[dict[str, Any]]],
    vocab: dict[str, Any],
    templates_cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    if not checkins:
        return []
    charts_tpl = templates_cfg.get("charts") or {}
    scales = vocab.get("checkin_scales") or {}
    week_dates: list[str] = []
    start_dt = datetime.fromisoformat(checkins[0].week_start)
    end_dt = datetime.fromisoformat(checkins[-1].week_start)
    cur_dt = start_dt
    while cur_dt <= end_dt:
        week_dates.append(cur_dt.strftime("%Y-%m-%d"))
        cur_dt += timedelta(days=7)

    chk_by_week = {c.week_start: c for c in checkins}
    out: list[dict[str, Any]] = []
    for sig in ("stress", "connection", "overwhelm", "routine", "financial_strain"):
        reported = [getattr(c, sig) for c in checkins if getattr(c, sig) is not None]
        if not reported:
            continue
        s_pts = series.get(sig) or []
        band_low = max(1.0, round(s_pts[-1]["baseline_mu"] - s_pts[-1]["baseline_sigma"], 2)) if s_pts else 1.5
        band_high = min(5.0, round(s_pts[-1]["baseline_mu"] + s_pts[-1]["baseline_sigma"], 2)) if s_pts else 3.5
        onset_wk = s_pts[-1].get("onset_at") if s_pts else None
        pts_out = []
        for idx, wk in enumerate(week_dates, start=1):
            c_obj = chk_by_week.get(wk)
            val = getattr(c_obj, sig) if c_obj else None
            pts_out.append(
                {
                    "week_label": f"W{idx}",
                    "week_start": wk,
                    "value": val,
                    "band_low": band_low,
                    "band_high": band_high,
                    "is_onset": bool(onset_wk and wk == onset_wk),
                }
            )
        if len(reported) >= 2:
            diff = reported[-1] - reported[-2]
            direction = "up" if diff > 0 else "down" if diff < 0 else "steady"
        else:
            direction = "steady"
        lbl = str((scales.get(sig) or {}).get("label") or sig.replace("_", " ").title())
        tpl_key = (
            "wellbeing_title_up"
            if direction == "up"
            else "wellbeing_title_down"
            if direction == "down"
            else "wellbeing_title_steady"
        )
        title = str(charts_tpl.get(tpl_key, "Your {item_label} stayed steady")).format(
            item_label=lbl.lower(),
            count=min(3, len(reported)),
        )
        out.append(
            {
                "metric": sig,
                "label": lbl,
                "direction": direction,
                "title": title,
                "caption": str(charts_tpl.get("wellbeing_caption", "")),
                "info": str(charts_tpl.get("wellbeing_info", "")),
                "unit_label": "1-5 rating",
                "band_low": band_low,
                "band_high": band_high,
                "points": pts_out,
            }
        )
    return out


def build_checkin_calendar(wb_db: Session, student_id: str) -> list[dict[str, Any]]:
    checkins = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == student_id)
        .order_by(CheckIn.week_start.asc())
        .all()
    )
    if not checkins:
        return []
    start_dt = datetime.fromisoformat(checkins[0].week_start)
    end_dt = datetime.fromisoformat(checkins[-1].week_start)
    chk_by_week = {c.week_start: c for c in checkins}
    cfg = load_wellbeing_engine_config()
    series = {
        "stress": compute_wellbeing_series(checkins, "stress", cfg),
        "connection": compute_wellbeing_series(checkins, "connection", cfg),
    }
    in_alarm_weeks = {
        p["week_start"]
        for pts in series.values()
        for p in pts
        if p.get("in_alarm")
    }
    cal: list[dict[str, Any]] = []
    cur = start_dt
    wk_idx = 1
    while cur <= end_dt:
        wk_str = cur.strftime("%Y-%m-%d")
        c_obj = chk_by_week.get(wk_str)
        if not c_obj:
            cal.append(
                {
                    "week_label": f"Wk {wk_idx}",
                    "week_start": wk_str,
                    "submitted": False,
                    "direction": "Not submitted",
                }
            )
        else:
            direction = "Shifted" if wk_str in in_alarm_weeks else "Steady"
            cal.append(
                {
                    "week_label": f"Wk {wk_idx}",
                    "week_start": wk_str,
                    "submitted": True,
                    "direction": direction,
                }
            )
        cur += timedelta(days=7)
        wk_idx += 1
    return cal


def build_privacy_overview(wb_db: Session, academic_db: Session | None, account: WellbeingAccount) -> dict[str, Any]:
    checkins_cnt = wb_db.query(CheckIn).filter(CheckIn.student_id == account.id).count()
    reqs_cnt = wb_db.query(SupportRequest).filter(SupportRequest.student_id == account.id).count()
    findings_cnt = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).count()
    caps_cnt = (
        academic_db.query(ContextCapsule).filter(ContextCapsule.student_id == account.id).count()
        if academic_db is not None
        else 0
    )
    return {
        "consents": list_consents(wb_db, account.id),
        "financial_strain_enabled": account.financial_strain_enabled,
        "retention_days": get_retention_days(),
        "stored_counts": {
            "checkins": checkins_cnt,
            "support_requests": reqs_cnt,
            "wellbeing_findings": findings_cnt,
            "context_capsules": caps_cnt,
        },
        "who_can_see_what": [
            {
                "role": "Student (you)",
                "access": "Your check-ins, encrypted notes, findings, support requests, and consent controls.",
            },
            {
                "role": "Campus Services staff",
                "access": str(load_templates_config().get("student_messages", {}).get("privacy_staff_access", "")),
            },
            {
                "role": "Services manager / Admin",
                "access": "Desk response-time totals and audit logs. Never individual check-in answers or notes.",
            },
        ],
    }


def export_student_wellbeing_data(wb_db: Session, account: WellbeingAccount) -> dict[str, Any]:
    checkins = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == account.id)
        .order_by(CheckIn.week_start.asc())
        .all()
    )
    requests = wb_db.query(SupportRequest).filter(SupportRequest.student_id == account.id).all()
    finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
    record_audit(wb_db, actor=f"student:{account.id}", action="privacy_data_exported", target=account.id)
    wb_db.commit()
    return {
        "student": {"id": account.id, "name": account.name, "email": account.email},
        "consents": list_consents(wb_db, account.id),
        "checkins": [
            {
                "week_start": c.week_start,
                "submitted_at": c.submitted_at.isoformat(),
                "stress": c.stress,
                "overwhelm": c.overwhelm,
                "connection": c.connection,
                "routine": c.routine,
                "financial_strain": c.financial_strain,
                "wants_support": c.wants_support,
                "note": decrypt_note(c.note_encrypted),
                "source": c.source,
            }
            for c in checkins
        ],
        "support_requests": [
            {
                "id": r.id,
                "department": r.department,
                "category": r.category,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
                "redirected_count": r.redirected_count,
                "source": r.source,
            }
            for r in requests
        ],
        "finding": {
            "state": finding.state,
            "summary": finding.summary_text,
            "patterns": json.loads(finding.patterns_json or "[]"),
        }
        if finding
        else None,
    }


def delete_all_student_wellbeing_data(
    wb_db: Session,
    academic_db: Session | None,
    account: WellbeingAccount,
) -> dict[str, int]:
    c_del = wb_db.query(CheckIn).filter(CheckIn.student_id == account.id).delete()
    reqs = wb_db.query(SupportRequest).filter(SupportRequest.student_id == account.id).all()
    req_ids = [r.id for r in reqs]
    r_del = 0
    if req_ids:
        wb_db.query(FollowUp).filter(FollowUp.request_id.in_(req_ids)).delete(synchronize_session=False)
        wb_db.query(SupportRequestEvent).filter(SupportRequestEvent.request_id.in_(req_ids)).delete(
            synchronize_session=False
        )
        r_del = wb_db.query(SupportRequest).filter(SupportRequest.id.in_(req_ids)).delete(synchronize_session=False)
    f = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
    if f:
        wb_db.query(WellbeingEvidence).filter(WellbeingEvidence.finding_id == f.id).delete()
        wb_db.delete(f)
    if academic_db is not None:
        caps = academic_db.query(ContextCapsule).filter(ContextCapsule.student_id == account.id).all()
        for cap in caps:
            cap.revoked = True
        academic_db.commit()
    record_audit(wb_db, actor=f"student:{account.id}", action="privacy_all_data_deleted", target=account.id)
    wb_db.commit()
    return {"deleted_checkins": int(c_del), "deleted_requests": int(r_del)}


def sync_academic_officer_reviews(wb_db: Session, academic_db: Session | None) -> int:
    if academic_db is None:
        return 0
    consented_sids = {
        c.student_id
        for c in wb_db.query(ConsentRecord)
        .filter(ConsentRecord.scope == "officer_review", ConsentRecord.revoked_at.is_(None), ConsentRecord.granted_at.isnot(None))
        .all()
    }
    if not consented_sids:
        return 0
    created = 0
    findings = (
        academic_db.query(Finding)
        .filter(
            Finding.student_id.in_(list(consented_sids)),
            Finding.finding_key == "PRIMARY",
            Finding.state.in_(["CLEAR", "COMPOUND", "AMBIGUOUS"]),
        )
        .all()
    )
    now = datetime.now(timezone.utc)
    for f in findings:
        exists = (
            wb_db.query(OfficerReview)
            .filter(OfficerReview.student_id == f.student_id, OfficerReview.trigger_source == "academic_pattern")
            .first()
        )
        if exists:
            continue
        wb_db.add(
            OfficerReview(
                id=f"rev_{secrets.token_hex(6)}",
                student_id=f.student_id,
                trigger_source="academic_pattern",
                status="pending",
                reason="",
                created_at=now,
            )
        )
        created += 1
    if created:
        wb_db.commit()
    return created


def list_officer_reviews(
    wb_db: Session,
    academic_db: Session | None,
    officer: WellbeingAccount,
) -> dict[str, Any]:
    sync_academic_officer_reviews(wb_db, academic_db)
    acct_map = {a.id: a for a in wb_db.query(WellbeingAccount).filter(WellbeingAccount.role == "student").all()}
    consented_sids = {
        c.student_id
        for c in wb_db.query(ConsentRecord)
        .filter(ConsentRecord.scope == "officer_review", ConsentRecord.revoked_at.is_(None), ConsentRecord.granted_at.isnot(None))
        .all()
    }
    reviews = wb_db.query(OfficerReview).order_by(OfficerReview.created_at.desc()).all()
    course_map = (
        {c.id: c.name for c in academic_db.query(Course).all()} if academic_db is not None else {}
    )
    items: list[dict[str, Any]] = []
    for rv in reviews:
        if rv.trigger_source == "academic_pattern" and rv.student_id not in consented_sids:
            continue
        stu = acct_map.get(rv.student_id)
        f_obj = None
        if academic_db is not None:
            f_obj = (
                academic_db.query(Finding)
                .filter(Finding.student_id == rv.student_id, Finding.finding_key == "PRIMARY")
                .first()
            )
        ledger = json.loads(f_obj.evidence_ledger_json) if f_obj and f_obj.evidence_ledger_json else {"support": [], "counter_evidence": []}
        rivals = json.loads(f_obj.rivals_json) if f_obj and f_obj.rivals_json else []
        items.append(
            {
                "id": rv.id,
                "student_id": rv.student_id,
                "student_name": stu.name if stu else rv.student_id,
                "trigger_source": rv.trigger_source,
                "status": rv.status,
                "target_desk": rv.target_desk,
                "case_number": rv.case_number,
                "assigned_owner": rv.assigned_owner,
                "followup_due_at": rv.followup_due_at.isoformat() if rv.followup_due_at else None,
                "dismiss_reason": rv.reason if rv.status == "dismissed" else "",
                "created_at": rv.created_at.isoformat(),
                "reviewed_at": rv.reviewed_at.isoformat() if rv.reviewed_at else None,
                "reviewed_by": rv.reviewed_by,
                "summary_text": f_obj.summary_text if f_obj else "Student requested a support contact.",
                "course_name": course_map.get(f_obj.course_id, "") if f_obj and f_obj.course_id else "",
                "strength_label": f_obj.strength_label if f_obj else "moderate",
                "evidence_ledger": {
                    "support": ledger.get("support", []),
                    "counter_evidence": ledger.get("counter_evidence", []),
                },
                "rivals": rivals,
            }
        )
    record_audit(wb_db, actor=f"{officer.role}:{officer.id}", action="officer_listed_reviews", target=str(len(items)))
    wb_db.commit()
    return {"reviews": items, "desks": load_desks_config()}


def decide_officer_review(
    wb_db: Session,
    academic_db: Session | None,
    officer: WellbeingAccount,
    review_id: str,
    decision: str,
    target_desk: str | None = None,
    assigned_owner: str | None = None,
    followup_due_at: str | None = None,
    reason: str = "",
) -> dict[str, Any]:
    norm_dec = decision.strip().lower()
    if norm_dec not in ("approve", "redirect", "dismiss"):
        raise HTTPException(status_code=400, detail="invalid_officer_decision")
    rv = wb_db.query(OfficerReview).filter(OfficerReview.id == review_id).first()
    if not rv:
        raise HTTPException(status_code=404, detail="officer_review_not_found")
    now = datetime.now(timezone.utc)

    if norm_dec == "dismiss":
        clean_reason = reason.strip()
        if not clean_reason:
            raise HTTPException(status_code=400, detail="dismiss_reason_required")
        rv.status = "dismissed"
        rv.reason = clean_reason
        rv.reviewed_at = now
        rv.reviewed_by = officer.name
        record_audit(wb_db, actor=f"{officer.role}:{officer.id}", action="officer_dismissed_review", target=f"{rv.id}:{clean_reason[:60]}")
        wb_db.commit()
        return {"id": rv.id, "status": rv.status, "dismiss_reason": rv.reason}

    valid_depts = {d["department"]: d for d in load_desks_config()}
    dept_name = (target_desk or "").strip() or "Student Affairs"
    if dept_name not in valid_depts:
        raise HTTPException(status_code=400, detail="unknown_target_desk")

    due_dt = now + timedelta(days=3)
    if followup_due_at and followup_due_at.strip():
        try:
            due_dt = datetime.fromisoformat(followup_due_at.strip().replace("Z", "+00:00"))
            if due_dt.tzinfo is None:
                due_dt = due_dt.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid_followup_date") from exc

    case_num = f"CAS-{secrets.token_hex(3).upper()}"
    owner_name = (assigned_owner or "").strip() or officer.name
    req_id = f"req_{secrets.token_hex(6)}"
    desk_cat = str(valid_depts[dept_name].get("category") or "other")
    req = SupportRequest(
        id=req_id,
        student_id=rv.student_id,
        department=dept_name,
        category=desk_cat,
        status="in_progress",
        assignee=owner_name,
        followup_due_at=due_dt,
        created_at=now,
        first_response_at=now,
        updated_at=now,
        redirected_count=0,
        capsule_id=None,
        capsule_sections_json="[]",
        source="Student Services desk",
    )
    wb_db.add(req)
    detail_txt = f"Support officer routed case {case_num} to {dept_name} (owner: {owner_name})."
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="officer_routed",
            occurred_at=now,
            department=dept_name,
            detail=detail_txt,
            source="Student Services desk",
        )
    )
    rv.status = "approved" if norm_dec == "approve" else "redirected"
    rv.target_desk = dept_name
    rv.case_number = case_num
    rv.assigned_owner = owner_name
    rv.followup_due_at = due_dt
    rv.reviewed_at = now
    rv.reviewed_by = officer.name
    record_audit(wb_db, actor=f"{officer.role}:{officer.id}", action=f"officer_{rv.status}_review", target=f"{rv.id}:{case_num}:{dept_name}")
    wb_db.commit()
    _notify_campus_desk(
        "/desk/api/requests/upsert",
        {
            "id": req.id,
            "student_id": req.student_id,
            "department": dept_name,
            "category": desk_cat,
            "status": req.status,
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "detail": detail_txt,
        },
    )
    broker.publish(rv.student_id, "request_updated", {"student_id": rv.student_id, "request_id": req.id, "status": req.status})
    return {
        "id": rv.id,
        "status": rv.status,
        "target_desk": rv.target_desk,
        "case_number": rv.case_number,
        "assigned_owner": rv.assigned_owner,
        "followup_due_at": rv.followup_due_at.isoformat() if rv.followup_due_at else None,
        "created_request_id": req.id,
    }


def _serialize_oncall_urgent(r: UrgentRequest) -> dict[str, Any]:
    return {
        "id": r.id,
        "contact_ref": r.contact_ref,
        "created_at": r.created_at.isoformat(),
        "status": r.status,
        "acknowledged_by": r.acknowledged_by,
        "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
        "action_note": r.action_note,
    }


def list_oncall_urgent(wb_db: Session, responder: WellbeingAccount) -> dict[str, Any]:
    rows = wb_db.query(UrgentRequest).order_by(UrgentRequest.created_at.desc()).all()
    record_audit(wb_db, actor=f"{responder.role}:{responder.id}", action="oncall_listed_urgent", target=str(len(rows)))
    wb_db.commit()
    return {"urgent_requests": [_serialize_oncall_urgent(r) for r in rows]}


def acknowledge_urgent_request(wb_db: Session, responder: WellbeingAccount, urgent_id: str) -> dict[str, Any]:
    row = wb_db.query(UrgentRequest).filter(UrgentRequest.id == urgent_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="urgent_request_not_found")
    now = datetime.now(timezone.utc)
    if row.acknowledged_at is None:
        row.acknowledged_at = now
        row.acknowledged_by = responder.name
    if row.status == "open":
        row.status = "acknowledged"
    row.updated_at = now
    record_audit(wb_db, actor=f"{responder.role}:{responder.id}", action="oncall_acknowledged_urgent", target=row.id)
    wb_db.commit()
    broker.publish(row.student_id, "request_updated", {"student_id": row.student_id, "urgent_id": row.id, "status": row.status})
    return _serialize_oncall_urgent(row)


def update_urgent_request(
    wb_db: Session,
    responder: WellbeingAccount,
    urgent_id: str,
    status: str,
    action_note: str,
) -> dict[str, Any]:
    if status not in ("acknowledged", "escalated", "closed"):
        raise HTTPException(status_code=400, detail="invalid_urgent_status")
    row = wb_db.query(UrgentRequest).filter(UrgentRequest.id == urgent_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="urgent_request_not_found")
    now = datetime.now(timezone.utc)
    if row.acknowledged_at is None:
        row.acknowledged_at = now
        row.acknowledged_by = responder.name
    row.status = status
    row.action_note = action_note.strip() or row.action_note
    row.updated_at = now
    record_audit(wb_db, actor=f"{responder.role}:{responder.id}", action=f"oncall_{status}_urgent", target=row.id)
    wb_db.commit()
    broker.publish(row.student_id, "request_updated", {"student_id": row.student_id, "urgent_id": row.id, "status": row.status})
    return _serialize_oncall_urgent(row)


def build_admin_overview(wb_db: Session, admin: WellbeingAccount) -> dict[str, Any]:
    logs = wb_db.query(WellbeingAuditLog).order_by(WellbeingAuditLog.at.desc()).limit(100).all()
    ret_logs = [l for l in logs if "retention" in l.action]
    return {
        "retention_days": get_retention_days(),
        "last_retention_run": ret_logs[0].at.isoformat() if ret_logs else None,
        "checkin_count": wb_db.query(CheckIn).count(),
        "request_count": wb_db.query(SupportRequest).count(),
        "urgent_count": wb_db.query(UrgentRequest).count(),
        "audit_entries": [
            {"id": l.id, "actor": l.actor, "action": l.action, "target": l.target, "at": l.at.isoformat()}
            for l in logs
        ],
    }
