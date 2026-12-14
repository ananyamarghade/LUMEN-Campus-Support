import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.integrations.mapper import normalize_timestamp
from backend.app.integrations.sync_service import ingest_events
from backend.app.models import IntegrationSource, WebhookReceipt

EVENT_SCOPE_REQUIREMENT = {
    "course_enrolled": "courses:read",
    "assessment_published": "assessments:read",
    "submission_recorded": "submissions:read",
    "score_posted": "scores:read",
    "attendance_recorded": "attendance:read",
    "activity_recorded": "activity:read",
    "request_status_changed": "support_requests:read",
    "request_followup": "support_requests:read",
    "support_request_changed": "support_requests:read",
}


def get_webhook_secret() -> str:
    return os.environ.get("LUMEN_WEBHOOK_SECRET", "lumen-campus-webhook-secret-2026")


def verify_webhook_signature(
    body_bytes: bytes,
    signature_header: str | None,
    timestamp_header: str | None,
    delivery_id: str | None,
    tolerance_seconds: int = 300,
) -> None:
    if not signature_header or not timestamp_header or not delivery_id:
        raise HTTPException(status_code=401, detail="missing_webhook_signature_headers")
    try:
        ts = int(timestamp_header)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="invalid_webhook_timestamp") from exc

    now = int(time.time())
    if abs(now - ts) > tolerance_seconds:
        raise HTTPException(status_code=401, detail="webhook_timestamp_expired")

    secret = get_webhook_secret().encode("utf-8")
    signed_content = f"{timestamp_header}.{delivery_id}.".encode("utf-8") + body_bytes
    expected = "sha256=" + hmac.new(secret, signed_content, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header.strip()):
        raise HTTPException(status_code=401, detail="invalid_webhook_signature")


def handle_lms_webhook(
    db: Session,
    body_bytes: bytes,
    signature_header: str | None,
    timestamp_header: str | None,
    delivery_id: str | None,
) -> dict[str, Any]:
    verify_webhook_signature(body_bytes, signature_header, timestamp_header, delivery_id)
    assert delivery_id is not None

    existing_receipt = db.query(WebhookReceipt).filter(WebhookReceipt.delivery_id == delivery_id).first()
    if existing_receipt:
        raise HTTPException(status_code=409, detail="duplicate_webhook_delivery")

    try:
        raw_payload = json.loads(body_bytes.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="invalid_json_payload") from exc

    db.add(WebhookReceipt(delivery_id=delivery_id))
    db.flush()

    event_type = str(raw_payload.get("event_type") or "")
    student_id = str(raw_payload.get("student_id") or "")
    if not student_id or not event_type:
        db.commit()
        raise HTTPException(status_code=400, detail="missing_student_or_event_type")

    integration = (
        db.query(IntegrationSource)
        .filter(
            IntegrationSource.student_id == student_id,
            IntegrationSource.provider.in_(["campus_lms", "support_desk"]),
            IntegrationSource.status == "connected",
        )
        .order_by(IntegrationSource.created_at.desc())
        .first()
    )
    if not integration:
        db.commit()
        return {"status": "ignored", "reason": "no_connected_campus_lms_source"}

    scopes = json.loads(integration.scopes_json)
    needed_scope = EVENT_SCOPE_REQUIREMENT.get(event_type)
    if needed_scope and needed_scope not in scopes:
        all_sources = (
            db.query(IntegrationSource)
            .filter(
                IntegrationSource.student_id == student_id,
                IntegrationSource.provider.in_(["campus_lms", "support_desk"]),
                IntegrationSource.status == "connected",
            )
            .all()
        )
        matching = next((s for s in all_sources if needed_scope in json.loads(s.scopes_json)), None)
        if not matching:
            db.commit()
            return {"status": "ignored", "reason": f"scope_not_consented:{needed_scope}"}
        integration = matching
        scopes = json.loads(integration.scopes_json)

    canonical = dict(raw_payload)
    for ts_key in (
        "enrolled_at",
        "published_at",
        "due_at",
        "submitted_at",
        "graded_at",
        "session_at",
        "week_start",
        "created_at",
        "first_response_at",
        "updated_at",
    ):
        if ts_key in canonical and canonical[ts_key] is not None:
            canonical[ts_key] = normalize_timestamp(canonical[ts_key])

    if event_type in ("submission_recorded", "score_posted") and "id" in canonical:
        canonical["submission_id"] = canonical["id"]
    if event_type in ("request_status_changed", "request_followup"):
        canonical["request_id"] = canonical.get("request_id") or canonical.get("id")
        event_type = "support_request_changed"

    run = ingest_events(db, integration, [(event_type, canonical)], trigger_type="webhook")
    return {
        "status": "processed",
        "delivery_id": delivery_id,
        "run_id": run.id,
        "accepted": run.accepted_count,
        "duplicates": run.duplicate_count,
        "rejected": run.rejected_count,
    }
