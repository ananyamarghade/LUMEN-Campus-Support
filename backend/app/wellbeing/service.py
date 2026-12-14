import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.engine.capsule import ALLOWED_SECTIONS, create_context_capsule
from backend.app.models import CapsuleAccessLog, ContextCapsule
from backend.app.sse import broker
from backend.app.wellbeing.config import (
    load_campus_directory_config,
    load_helplines_config,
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
    SupportRequest,
    SupportRequestEvent,
    WellbeingAccount,
    WellbeingEvidence,
    WellbeingFinding,
)
from backend.app.wellbeing.policy import record_audit
from backend.app.wellbeing.retention import get_retention_days
from backend.app.wellbeing.security import decrypt_note, encrypt_note

VALID_SOURCES = {"Demo history", "Your check-in", "Student Services desk", "Imported file"}
CONSENT_SCOPES = ("checkins", "support_request_sharing", "capsule_sharing", "staff_contact_suggestion")

CATEGORY_DEPARTMENT_MAP = {
    "counselling": "Counselling",
    "financial_aid": "Financial Aid",
    "adjustment_difficulty": "Academic Adviser",
    "living_situation": "Hostel Welfare",
    "other": "Student Services",
}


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
    descriptions = {
        "checkins": "Store your weekly self-reported check-in ratings and encrypted optional notes.",
        "support_request_sharing": "Track status and response timelines for your Campus Services support requests.",
        "capsule_sharing": "Allow attaching a Context Capsule with trend statements to a support request.",
        "staff_contact_suggestion": "Show suggested campus support desks matched to your context (off by default).",
    }
    result = []
    for scope in CONSENT_SCOPES:
        r = rows.get(scope)
        active = bool(r and r.granted_at is not None and r.revoked_at is None)
        result.append(
            {
                "scope": scope,
                "active": active,
                "description": descriptions[scope],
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
    if scope not in CONSENT_SCOPES:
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
    wants_support: bool,
    note: str | None,
    source: str = "Your check-in",
    submitted_at: datetime | None = None,
) -> dict[str, Any]:
    if not has_consent(wb_db, account.id, "checkins"):
        raise HTTPException(status_code=403, detail="checkins_consent_required")
    if source not in VALID_SOURCES:
        raise HTTPException(status_code=400, detail="invalid_source_tag")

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
            wants_support=wants_support,
            note_encrypted=enc_note,
            source=source,
        )
        wb_db.add(row)

    record_audit(wb_db, actor=f"student:{account.id}", action="checkin_recorded", target=wk)
    wb_db.commit()
    finding = recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
    wb_db.commit()
    return {"id": row.id, "week_start": row.week_start, "source": row.source, "finding_state": finding.state}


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


def serialize_support_request(
    wb_db: Session,
    academic_db: Session | None,
    req: SupportRequest,
    typical_map: dict[str, float | None],
    now: datetime | None = None,
) -> dict[str, Any]:
    ref_now = now or datetime.now(timezone.utc)
    c_at = req.created_at.replace(tzinfo=timezone.utc) if req.created_at.tzinfo is None else req.created_at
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
        f_dt = (
            latest_followup.created_at.replace(tzinfo=timezone.utc)
            if latest_followup.created_at.tzinfo is None
            else latest_followup.created_at
        )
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

    return {
        "id": req.id,
        "student_id": req.student_id,
        "department": req.department,
        "category": req.category,
        "status": req.status,
        "created_at": req.created_at.isoformat(),
        "first_response_at": req.first_response_at.isoformat() if req.first_response_at else None,
        "reply_status": "Replied" if req.first_response_at else "No reply yet",
        "days_open": days_open,
        "redirected_count": req.redirected_count,
        "typical_first_response_days": typical_map.get(req.department),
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

    dept = department or CATEGORY_DEPARTMENT_MAP.get(category, "Student Services")
    now = datetime.now(timezone.utc)
    cap_id: str | None = None
    confirmed_sections: list[str] = []

    if attach_capsule:
        if not has_consent(wb_db, account.id, "capsule_sharing"):
            raise HTTPException(status_code=403, detail="capsule_sharing_consent_required")
        if academic_db is None:
            raise HTTPException(status_code=500, detail="academic_db_unavailable")
        confirmed_sections = [s for s in capsule_sections if s in ALLOWED_SECTIONS]
        if not confirmed_sections:
            raise HTTPException(status_code=400, detail="at_least_one_capsule_section_required")
        cap = create_context_capsule(
            academic_db,
            student_id=account.id,
            title=f"Support Context for {dept}",
            sections=confirmed_sections,
            expires_hours=168,
            view_limit=20,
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
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="request_created",
            occurred_at=now,
            department=dept,
            detail=detail.strip() or f"Support request submitted to {dept}.",
            source="Student Services desk",
        )
    )
    record_audit(wb_db, actor=f"student:{account.id}", action="support_request_created", target=f"{req.id}:{dept}")
    wb_db.commit()
    if has_consent(wb_db, account.id, "checkins"):
        recompute_wellbeing_for_student(wb_db, account.id, academic_db=academic_db, ref_now=now)
        wb_db.commit()
    broker.publish(account.id, "request_updated", {"student_id": account.id, "request_id": req.id, "status": req.status})
    return serialize_support_request(wb_db, academic_db, req, _desk_typical_response_days(wb_db), now=now)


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
    now = datetime.now(timezone.utc)
    req.updated_at = now
    wb_db.add(
        SupportRequestEvent(
            request_id=req.id,
            event_type="assigned",
            occurred_at=now,
            department=req.department,
            detail=f"Assigned to {assignee.strip() or staff.name}.",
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
    all_reqs = wb_db.query(SupportRequest).all()
    total_count = len(all_reqs)
    responded_days: list[float] = []
    by_dept: dict[str, list[SupportRequest]] = {}

    for r in all_reqs:
        by_dept.setdefault(r.department, []).append(r)
        if r.first_response_at is not None:
            c_at = r.created_at.replace(tzinfo=timezone.utc) if r.created_at.tzinfo is None else r.created_at
            f_at = r.first_response_at.replace(tzinfo=timezone.utc) if r.first_response_at.tzinfo is None else r.first_response_at
            responded_days.append(max(0.1, (f_at - c_at).total_seconds() / 86400.0))

    department_breakdown: list[dict[str, Any]] = []
    suppressed_departments = 0
    for dept, reqs in sorted(by_dept.items()):
        if len(reqs) < min_cell_size:
            suppressed_departments += 1
            continue
        dept_days: list[float] = []
        for r in reqs:
            if r.first_response_at is not None:
                c_at = r.created_at.replace(tzinfo=timezone.utc) if r.created_at.tzinfo is None else r.created_at
                f_at = r.first_response_at.replace(tzinfo=timezone.utc) if r.first_response_at.tzinfo is None else r.first_response_at
                dept_days.append(max(0.1, (f_at - c_at).total_seconds() / 86400.0))
        department_breakdown.append(
            {
                "department": dept,
                "request_count": len(reqs),
                "open_count": sum(1 for r in reqs if r.status != "resolved"),
                "median_first_response_days": round(float(np.median(dept_days)), 1) if len(dept_days) >= min_cell_size else None,
            }
        )

    record_audit(wb_db, actor=f"{actor.role}:{actor.id}", action="viewed_manager_insights", target="aggregate")
    wb_db.commit()

    return {
        "min_cell_size": min_cell_size,
        "total_requests": total_count if total_count >= min_cell_size else None,
        "suppressed_small_cells": total_count < min_cell_size,
        "suppressed_department_count": suppressed_departments,
        "overall_median_first_response_days": round(float(np.median(responded_days)), 1) if len(responded_days) >= min_cell_size else None,
        "department_breakdown": department_breakdown,
    }


def staff_read_attached_capsule(
    wb_db: Session,
    academic_db: Session | None,
    staff: WellbeingAccount,
    request_id: str,
) -> dict[str, Any]:
    req = wb_db.query(SupportRequest).filter(SupportRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="support_request_not_found")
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
        what_we_noticed = {
            "finding_id": finding.id,
            "state": finding.state,
            "primary_pattern": finding.primary_pattern,
            "patterns": json.loads(finding.patterns_json or "[]"),
            "strength_label": finding.strength_label,
            "onset_at": finding.onset_at,
            "summary": finding.summary_text,
            "statements": json.loads(finding.statements_json or "[]"),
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
            "wants_support": c.wants_support,
            "has_note": bool(c.note_encrypted),
            "source": c.source,
        }
        for c in reversed(checkins[-8:])
    ]

    return {
        "adaptive_form": form,
        "what_we_noticed": what_we_noticed,
        "clarifying_question": clarifying_question,
        "routed_suggestion": routed_suggestion,
        "series": series,
        "recent_checkins": checkin_history,
        "helpline_notice": load_helplines_config()["notice"],
    }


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
                "access": "Support requests assigned to a desk and only the Context Capsule sections you explicitly attach. Never individual check-in answers or notes.",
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
