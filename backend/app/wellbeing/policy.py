from datetime import datetime, timezone
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from backend.app.wellbeing.db import get_wellbeing_db
from backend.app.wellbeing.models import WellbeingAccount, WellbeingAuditLog

VALID_ROLES = {"student", "services_staff", "services_manager", "admin"}

ENDPOINT_POLICY: dict[str, set[str]] = {
    "wellbeing_home": {"student"},
    "wellbeing_checkin_form": {"student"},
    "wellbeing_checkin_submit": {"student"},
    "wellbeing_checkin_history": {"student"},
    "wellbeing_finding_answer": {"student"},
    "wellbeing_requests_list": {"student"},
    "wellbeing_requests_create": {"student"},
    "wellbeing_request_followup": {"student"},
    "wellbeing_request_capsule_attach": {"student"},
    "wellbeing_request_capsule_detach": {"student"},
    "wellbeing_directory": {"student", "services_staff", "services_manager", "admin"},
    "wellbeing_helplines": {"student", "services_staff", "services_manager", "admin"},
    "wellbeing_privacy_view": {"student"},
    "wellbeing_privacy_consents": {"student"},
    "wellbeing_consents_list": {"student"},
    "wellbeing_consent_grant": {"student"},
    "wellbeing_consent_revoke": {"student"},
    "wellbeing_privacy_settings": {"student"},
    "wellbeing_privacy_export": {"student"},
    "wellbeing_privacy_delete": {"student"},
    "staff_requests_list": {"services_staff", "services_manager", "admin"},
    "staff_request_assign": {"services_staff", "services_manager"},
    "staff_request_status": {"services_staff", "services_manager"},
    "staff_request_respond": {"services_staff", "services_manager"},
    "staff_request_redirect": {"services_staff", "services_manager"},
    "staff_request_resolve": {"services_staff", "services_manager"},
    "staff_request_capsule_read": {"services_staff", "services_manager"},
    "staff_desk_metrics": {"services_manager", "admin"},
    "staff_manager_insights": {"services_manager", "admin"},
    "admin_retention_run": {"admin"},
    "admin_audit_log": {"services_manager", "admin"},
}


def record_audit(db: Session, actor: str, action: str, target: str) -> None:
    db.add(
        WellbeingAuditLog(
            actor=actor[:120],
            action=action[:120],
            target=target[:160],
            at=datetime.now(timezone.utc),
        )
    )
    db.flush()


def authorize_endpoint(
    db: Session,
    authorization: str | None,
    endpoint_key: str,
) -> WellbeingAccount:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing_bearer_token")
    token = authorization.split(" ", 1)[1].strip()
    account = db.query(WellbeingAccount).filter(WellbeingAccount.active_token == token).first()
    if not account:
        raise HTTPException(status_code=401, detail="invalid_bearer_token")

    allowed = ENDPOINT_POLICY.get(endpoint_key)
    if allowed is None or account.role not in allowed:
        record_audit(db, actor=f"{account.role}:{account.id}", action="access_denied", target=endpoint_key)
        db.commit()
        raise HTTPException(status_code=403, detail=f"role_not_authorized:{account.role}")
    return account


def require_policy(endpoint_key: str):
    def _dependency(
        authorization: str | None = Header(default=None),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> WellbeingAccount:
        return authorize_endpoint(wb_db, authorization, endpoint_key)

    return Depends(_dependency)
