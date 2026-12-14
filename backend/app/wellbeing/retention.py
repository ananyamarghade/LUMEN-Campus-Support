import os
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.app.wellbeing.config import load_wellbeing_engine_config
from backend.app.wellbeing.models import (
    CheckIn,
    FollowUp,
    SupportRequest,
    SupportRequestEvent,
    WellbeingEvidence,
    WellbeingFinding,
)
from backend.app.wellbeing.policy import record_audit


def get_retention_days() -> int:
    env_val = os.environ.get("WELLBEING_RETENTION_DAYS")
    if env_val and env_val.isdigit():
        return int(env_val)
    return int(load_wellbeing_engine_config()["retention_days"])


def run_retention_cleanup(
    db: Session,
    retention_days: int | None = None,
    now: datetime | None = None,
    actor: str = "system:retention_job",
) -> dict[str, int]:
    days = retention_days if retention_days is not None else get_retention_days()
    ref_now = now or datetime.now(timezone.utc)
    cutoff = ref_now - timedelta(days=days)

    deleted_checkins = db.query(CheckIn).filter(CheckIn.submitted_at < cutoff).delete()

    old_reqs = (
        db.query(SupportRequest)
        .filter(SupportRequest.status == "resolved", SupportRequest.updated_at < cutoff)
        .all()
    )
    old_req_ids = [r.id for r in old_reqs]
    deleted_requests = 0
    if old_req_ids:
        db.query(FollowUp).filter(FollowUp.request_id.in_(old_req_ids)).delete(synchronize_session=False)
        db.query(SupportRequestEvent).filter(SupportRequestEvent.request_id.in_(old_req_ids)).delete(
            synchronize_session=False
        )
        deleted_requests = (
            db.query(SupportRequest).filter(SupportRequest.id.in_(old_req_ids)).delete(synchronize_session=False)
        )

    old_findings = (
        db.query(WellbeingFinding)
        .filter(WellbeingFinding.is_resolved == True, WellbeingFinding.updated_at < cutoff)
        .all()
    )
    old_fids = [f.id for f in old_findings]
    deleted_findings = 0
    if old_fids:
        db.query(WellbeingEvidence).filter(WellbeingEvidence.finding_id.in_(old_fids)).delete(
            synchronize_session=False
        )
        deleted_findings = (
            db.query(WellbeingFinding).filter(WellbeingFinding.id.in_(old_fids)).delete(synchronize_session=False)
        )

    record_audit(
        db,
        actor=actor,
        action="retention_cleanup",
        target=f"days={days};checkins={deleted_checkins};requests={deleted_requests};findings={deleted_findings}",
    )
    db.commit()
    return {
        "retention_days": days,
        "deleted_checkins": int(deleted_checkins),
        "deleted_requests": int(deleted_requests),
        "deleted_findings": int(deleted_findings),
    }
