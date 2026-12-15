import json
import secrets
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from backend.app.config_loader import load_mapping_config
from backend.app.env_config import get_inprocess_campus_client
from backend.app.integrations.adapters import get_adapter
from backend.app.integrations.mapper import build_idempotency_key, validate_canonical_event
from backend.app.models import (
    Assessment,
    CanonicalEvent,
    Course,
    DeadLetterEvent,
    IntegrationSource,
    SyncCursor,
    SyncRun,
)
from backend.app.sse import broker


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def event_occurred_at(event_type: str, payload: dict[str, Any]) -> str:
    for key in (
        "graded_at",
        "submitted_at",
        "session_at",
        "week_start",
        "published_at",
        "enrolled_at",
        "due_at",
        "updated_at",
        "created_at",
    ):
        val = payload.get(key)
        if val:
            return str(val)
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _sync_support_request_to_wellbeing(
    db: Session,
    student_id: str,
    provider: str,
    payload: dict[str, Any],
) -> None:
    from backend.app.engine.signals import parse_iso
    from backend.app.wellbeing.db import WellbeingSessionLocal
    from backend.app.wellbeing.engine import recompute_wellbeing_for_student
    from backend.app.wellbeing.models import SupportRequest, SupportRequestEvent

    source_tag = "Imported file" if provider == "csv_upload" else "Student Services desk"
    req_id = str(payload["request_id"])
    now = utc_now()
    created_dt = parse_iso(str(payload["created_at"])) if payload.get("created_at") else now
    updated_dt = parse_iso(str(payload["updated_at"])) if payload.get("updated_at") else now
    first_resp_dt = parse_iso(str(payload["first_response_at"])) if payload.get("first_response_at") else None
    redir_count = int(payload.get("redirected_count") or 0)
    dept = str(payload["department"])
    cat = str(payload.get("category") or "other")
    status = str(payload["status"])

    wb_db = WellbeingSessionLocal()
    try:
        req = wb_db.query(SupportRequest).filter(SupportRequest.id == req_id).first()
        if req:
            req.department = dept
            req.category = cat
            req.status = status
            req.first_response_at = first_resp_dt
            req.updated_at = updated_dt
            req.redirected_count = redir_count
            req.source = source_tag
        else:
            req = SupportRequest(
                id=req_id,
                student_id=student_id,
                department=dept,
                category=cat,
                status=status,
                created_at=created_dt,
                first_response_at=first_resp_dt,
                updated_at=updated_dt,
                redirected_count=redir_count,
                capsule_id=None,
                capsule_sections_json="[]",
                source=source_tag,
            )
            wb_db.add(req)
        wb_db.flush()
        detail = str(payload.get("detail") or f"Synced status '{status}' for {dept}.")
        wb_db.add(
            SupportRequestEvent(
                request_id=req_id,
                event_type="support_request_changed",
                occurred_at=updated_dt,
                department=dept,
                detail=detail,
                source=source_tag,
            )
        )
        wb_db.commit()
        recompute_wellbeing_for_student(wb_db, student_id, academic_db=db)
        wb_db.commit()
        broker.publish(
            student_id,
            "request_updated",
            {"student_id": student_id, "request_id": req_id, "status": status, "department": dept},
        )
    finally:
        wb_db.close()


def upsert_projection(
    db: Session, student_id: str, integration_id: str, event_type: str, payload: dict[str, Any]
) -> None:
    if event_type == "course_enrolled":
        cid = str(payload["course_id"])
        existing = db.query(Course).filter(Course.student_id == student_id, Course.course_id == cid).first()
        if existing:
            existing.code = str(payload.get("course_code") or cid)
            existing.name = str(payload["course_name"])
            existing.instructor = str(payload.get("instructor") or "Course Instructor")
            existing.enrolled_at = str(payload.get("enrolled_at") or "")
        else:
            db.add(
                Course(
                    student_id=student_id,
                    integration_id=integration_id,
                    course_id=cid,
                    code=str(payload.get("course_code") or cid),
                    name=str(payload["course_name"]),
                    instructor=str(payload.get("instructor") or "Course Instructor"),
                    enrolled_at=str(payload.get("enrolled_at") or ""),
                )
            )
    elif event_type == "assessment_published":
        aid = str(payload["assessment_id"])
        existing = db.query(Assessment).filter(Assessment.student_id == student_id, Assessment.assessment_id == aid).first()
        tags = payload.get("topic_tags") or []
        if existing:
            existing.course_id = str(payload["course_id"])
            existing.title = str(payload["title"])
            existing.weight_pct = float(payload["weight_pct"])
            existing.max_score = float(payload["max_score"])
            existing.published_at = str(payload.get("published_at") or "")
            existing.due_at = str(payload["due_at"])
            existing.topic_tags_json = json.dumps(tags)
        else:
            db.add(
                Assessment(
                    student_id=student_id,
                    integration_id=integration_id,
                    assessment_id=aid,
                    course_id=str(payload["course_id"]),
                    title=str(payload["title"]),
                    weight_pct=float(payload["weight_pct"]),
                    max_score=float(payload["max_score"]),
                    published_at=str(payload.get("published_at") or ""),
                    due_at=str(payload["due_at"]),
                    topic_tags_json=json.dumps(tags),
                )
            )


def ingest_events(
    db: Session,
    integration: IntegrationSource,
    events: list[tuple[str, dict[str, Any]]],
    trigger_type: str,
) -> SyncRun:
    run = SyncRun(
        id=f"run_{secrets.token_hex(8)}",
        integration_id=integration.id,
        student_id=integration.student_id,
        trigger_type=trigger_type,
        status="running",
        fetched_count=len(events),
        accepted_count=0,
        duplicate_count=0,
        rejected_count=0,
        started_at=utc_now(),
    )
    db.add(run)
    db.flush()

    broker.publish(
        integration.student_id,
        "sync_progress",
        {
            "integration_id": integration.id,
            "run_id": run.id,
            "status": "running",
            "fetched": len(events),
            "accepted": 0,
            "duplicates": 0,
            "rejected": 0,
        },
    )

    existing_keys = {
        k
        for (k,) in db.query(CanonicalEvent.idempotency_key)
        .filter(CanonicalEvent.student_id == integration.student_id)
        .all()
    }
    course_cache = {
        c.course_id: c
        for c in db.query(Course).filter(Course.student_id == integration.student_id).all()
    }
    assess_cache = {
        a.assessment_id: a
        for a in db.query(Assessment).filter(Assessment.student_id == integration.student_id).all()
    }

    for event_type, payload in events:
        ok, reason = validate_canonical_event(event_type, payload)
        if not ok:
            run.rejected_count += 1
            db.add(
                DeadLetterEvent(
                    id=f"dl_{secrets.token_hex(8)}",
                    integration_id=integration.id,
                    student_id=integration.student_id,
                    event_type=event_type,
                    payload_json=json.dumps(payload),
                    failure_reason=reason or "validation_error",
                    replayed=False,
                )
            )
            continue

        idem_key = build_idempotency_key(integration.provider, integration.student_id, event_type, payload)
        if idem_key in existing_keys:
            run.duplicate_count += 1
            continue
        existing_keys.add(idem_key)

        occurred = event_occurred_at(event_type, payload)
        db.add(
            CanonicalEvent(
                id=f"ev_{secrets.token_hex(10)}",
                idempotency_key=idem_key,
                student_id=integration.student_id,
                integration_id=integration.id,
                event_type=event_type,
                course_id=str(payload["course_id"]) if payload.get("course_id") else None,
                occurred_at=occurred,
                payload_json=json.dumps(payload),
            )
        )
        if event_type == "course_enrolled":
            cid = str(payload["course_id"])
            existing = course_cache.get(cid)
            if existing:
                existing.code = str(payload.get("course_code") or cid)
                existing.name = str(payload["course_name"])
                existing.instructor = str(payload.get("instructor") or "Course Instructor")
                existing.enrolled_at = str(payload.get("enrolled_at") or "")
            else:
                obj = Course(
                    student_id=integration.student_id,
                    integration_id=integration.id,
                    course_id=cid,
                    code=str(payload.get("course_code") or cid),
                    name=str(payload["course_name"]),
                    instructor=str(payload.get("instructor") or "Course Instructor"),
                    enrolled_at=str(payload.get("enrolled_at") or ""),
                )
                db.add(obj)
                course_cache[cid] = obj
        elif event_type == "assessment_published":
            aid = str(payload["assessment_id"])
            existing = assess_cache.get(aid)
            tags = payload.get("topic_tags") or []
            if existing:
                existing.course_id = str(payload["course_id"])
                existing.title = str(payload["title"])
                existing.weight_pct = float(payload["weight_pct"])
                existing.max_score = float(payload["max_score"])
                existing.published_at = str(payload.get("published_at") or "")
                existing.due_at = str(payload["due_at"])
                existing.topic_tags_json = json.dumps(tags)
            else:
                obj = Assessment(
                    student_id=integration.student_id,
                    integration_id=integration.id,
                    assessment_id=aid,
                    course_id=str(payload["course_id"]),
                    title=str(payload["title"]),
                    weight_pct=float(payload["weight_pct"]),
                    max_score=float(payload["max_score"]),
                    published_at=str(payload.get("published_at") or ""),
                    due_at=str(payload["due_at"]),
                    topic_tags_json=json.dumps(tags),
                )
                db.add(obj)
                assess_cache[aid] = obj
        if event_type == "support_request_changed":
            _sync_support_request_to_wellbeing(db, integration.student_id, integration.provider, payload)
        run.accepted_count += 1

    run.status = "completed"
    run.finished_at = utc_now()
    integration.last_synced_at = run.finished_at

    if run.accepted_count > 0:
        from backend.app.engine.pipeline import recompute_student_pipeline

        db.flush()
        recompute_student_pipeline(db, integration.student_id)
        broker.publish(
            integration.student_id,
            "finding_updated",
            {"student_id": integration.student_id, "reason": trigger_type},
        )
        broker.publish(
            integration.student_id,
            "action_updated",
            {"student_id": integration.student_id, "reason": trigger_type},
        )
    else:
        db.commit()

    broker.publish(
        integration.student_id,
        "sync_progress",
        {
            "integration_id": integration.id,
            "run_id": run.id,
            "status": "completed",
            "fetched": run.fetched_count,
            "accepted": run.accepted_count,
            "duplicates": run.duplicate_count,
            "rejected": run.rejected_count,
        },
    )
    return run


def run_integration_sync(
    db: Session,
    integration: IntegrationSource,
    trigger_type: str = "manual",
    http_client: httpx.Client | None = None,
) -> SyncRun:
    mapping_config = load_mapping_config(integration.provider)
    override = json.loads(integration.mapping_override_json or "{}")
    scopes = json.loads(integration.scopes_json)
    cursor_rows = db.query(SyncCursor).filter(SyncCursor.integration_id == integration.id).all()
    cursors = {c.resource_name: c.cursor_value for c in cursor_rows}

    adapter = get_adapter(
        integration.provider,
        integration.base_url,
        integration.access_token,
        http_client=http_client or get_inprocess_campus_client(),
    )
    try:
        events, new_cursors = adapter.fetch_events(scopes, cursors, mapping_config, override)
    except Exception as exc:
        err_run = SyncRun(
            id=f"run_{secrets.token_hex(8)}",
            integration_id=integration.id,
            student_id=integration.student_id,
            trigger_type=trigger_type,
            status="error",
            error_detail=str(exc)[:300],
            started_at=utc_now(),
            finished_at=utc_now(),
        )
        db.add(err_run)
        db.commit()
        broker.publish(
            integration.student_id,
            "sync_progress",
            {
                "integration_id": integration.id,
                "run_id": err_run.id,
                "status": "error",
                "error_detail": err_run.error_detail,
            },
        )
        return err_run

    for res_name, cur_val in new_cursors.items():
        row = (
            db.query(SyncCursor)
            .filter(SyncCursor.integration_id == integration.id, SyncCursor.resource_name == res_name)
            .first()
        )
        if row:
            row.cursor_value = cur_val
            row.updated_at = utc_now()
        else:
            db.add(
                SyncCursor(
                    integration_id=integration.id,
                    resource_name=res_name,
                    cursor_value=cur_val,
                    updated_at=utc_now(),
                )
            )
    db.flush()
    return ingest_events(db, integration, events, trigger_type=trigger_type)


def replay_dead_letters(db: Session, integration: IntegrationSource) -> SyncRun:
    pending = (
        db.query(DeadLetterEvent)
        .filter(DeadLetterEvent.integration_id == integration.id, DeadLetterEvent.replayed == False)
        .order_by(DeadLetterEvent.created_at.asc())
        .all()
    )
    events: list[tuple[str, dict[str, Any]]] = []
    for item in pending:
        payload = json.loads(item.payload_json)
        events.append((item.event_type, payload))
        item.replayed = True
        item.replayed_at = utc_now()
    db.flush()
    return ingest_events(db, integration, events, trigger_type="dead_letter_replay")


def disconnect_integration(db: Session, integration: IntegrationSource) -> None:
    student_id = integration.student_id
    if integration.provider == "campus_lms" and integration.base_url.startswith("http"):
        try:
            inproc = get_inprocess_campus_client()
            if inproc is not None:
                inproc.post("/oauth/revoke", json={"token": integration.access_token})
            else:
                with httpx.Client(timeout=2.0) as client:
                    client.post(f"{integration.base_url.rstrip('/')}/oauth/revoke", json={"token": integration.access_token})
        except Exception:
            pass

    db.query(Course).filter(Course.integration_id == integration.id).delete()
    db.query(Assessment).filter(Assessment.integration_id == integration.id).delete()
    db.query(CanonicalEvent).filter(CanonicalEvent.integration_id == integration.id).delete()
    db.query(DeadLetterEvent).filter(DeadLetterEvent.integration_id == integration.id).delete()
    db.query(SyncRun).filter(SyncRun.integration_id == integration.id).delete()
    db.query(SyncCursor).filter(SyncCursor.integration_id == integration.id).delete()
    db.delete(integration)
    db.commit()

    from backend.app.engine.pipeline import recompute_student_pipeline

    recompute_student_pipeline(db, student_id)
    broker.publish(student_id, "finding_updated", {"student_id": student_id, "reason": "integration_disconnected"})
    broker.publish(student_id, "action_updated", {"student_id": student_id, "reason": "integration_disconnected"})
