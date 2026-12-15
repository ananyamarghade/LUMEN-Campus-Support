import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.env_config import (
    get_login_lockout_minutes,
    get_login_max_failures,
    get_session_ttl_hours,
    is_ephemeral_vercel_runtime,
    sign_stateless_session_id,
    verify_stateless_session_id,
)
from backend.app.wellbeing.config import load_policy_matrix_config
from backend.app.wellbeing.db import get_wellbeing_db
from backend.app.wellbeing.models import (
    AuthSession,
    LoginAttempt,
    WellbeingAccount,
    WellbeingAuditLog,
)
from backend.app.wellbeing.security import verify_password

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def get_valid_roles() -> set[str]:
    cfg = load_policy_matrix_config()
    return set(cfg.get("roles") or [])


def get_endpoint_policy() -> dict[str, set[str]]:
    cfg = load_policy_matrix_config()
    endpoints = cfg.get("endpoints") or {}
    return {k: set(v.get("roles") or []) for k, v in endpoints.items()}


def get_campus_route_roles(route_key: str) -> set[str]:
    cfg = load_policy_matrix_config()
    routes = cfg.get("campus_routes") or {}
    entry = routes.get(route_key) or {}
    return set(entry.get("roles") or [])


def get_campus_landing(role: str) -> str:
    cfg = load_policy_matrix_config()
    landings = cfg.get("campus_landings") or {}
    return str(landings.get(role, "/login"))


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


def authenticate_account(
    db: Session,
    email: str,
    password: str,
    allowed_roles: set[str] | None = None,
) -> WellbeingAccount:
    norm_email = email.strip().lower()
    now = datetime.now(timezone.utc)
    max_failures = get_login_max_failures()
    lockout_minutes = get_login_lockout_minutes()

    attempt = db.query(LoginAttempt).filter(LoginAttempt.email == norm_email).first()
    if attempt and attempt.locked_until is not None:
        locked_until = _as_utc(attempt.locked_until)
        if locked_until and locked_until > now:
            record_audit(db, actor=f"email:{norm_email}", action="login_locked", target="lumen_auth")
            db.commit()
            raise HTTPException(status_code=429, detail="account_temporarily_locked")
        attempt.failed_count = 0
        attempt.locked_until = None
        attempt.updated_at = now

    acc = db.query(WellbeingAccount).filter(WellbeingAccount.email == norm_email).first()
    if not acc or not verify_password(acc.password_hash, password):
        if attempt is None:
            attempt = LoginAttempt(email=norm_email, failed_count=1, locked_until=None, updated_at=now)
            db.add(attempt)
        else:
            attempt.failed_count += 1
            attempt.updated_at = now
        if attempt.failed_count >= max_failures:
            attempt.locked_until = now + timedelta(minutes=lockout_minutes)
            record_audit(db, actor=f"email:{norm_email}", action="login_locked", target="lumen_auth")
            db.commit()
            raise HTTPException(status_code=429, detail="account_temporarily_locked")
        record_audit(db, actor=f"email:{norm_email}", action="login_failed", target="lumen_auth")
        db.commit()
        raise HTTPException(status_code=401, detail="invalid_credentials")

    if allowed_roles is not None and acc.role not in allowed_roles:
        record_audit(db, actor=f"{acc.role}:{acc.id}", action="login_role_rejected", target="lumen_auth")
        db.commit()
        raise HTTPException(status_code=403, detail="role_not_permitted_for_portal")

    if attempt is not None:
        attempt.failed_count = 0
        attempt.locked_until = None
        attempt.updated_at = now

    record_audit(db, actor=f"{acc.role}:{acc.id}", action="login_success", target="lumen_auth")
    db.commit()
    return acc


def create_auth_session(db: Session, account: WellbeingAccount) -> AuthSession:
    now = datetime.now(timezone.utc)
    ttl_hours = get_session_ttl_hours()
    exp = now + timedelta(hours=ttl_hours)
    csrf_tok = secrets.token_urlsafe(24)
    if is_ephemeral_vercel_runtime():
        sess_id = sign_stateless_session_id(account.id, int(exp.timestamp()), csrf_tok)
    else:
        sess_id = f"sess_{secrets.token_urlsafe(32)}"
    sess = AuthSession(
        id=sess_id,
        account_id=account.id,
        role=account.role,
        csrf_token=csrf_tok,
        created_at=now,
        expires_at=exp,
        revoked_at=None,
    )
    db.add(sess)
    db.commit()
    return sess


def resolve_cookie_session(
    db: Session,
    session_id: str,
    method: str,
    csrf_header: str | None,
    enforce_csrf: bool = True,
) -> tuple[WellbeingAccount, AuthSession]:
    now = datetime.now(timezone.utc)
    sess = db.query(AuthSession).filter(AuthSession.id == session_id).first()
    if sess is None and is_ephemeral_vercel_runtime():
        verified = verify_stateless_session_id(session_id)
        if verified is None:
            raise HTTPException(status_code=401, detail="invalid_session")
        account_id, exp_epoch, csrf_token = verified
        if exp_epoch <= int(now.timestamp()):
            raise HTTPException(status_code=401, detail="session_expired")
        if enforce_csrf and method.upper() in UNSAFE_METHODS:
            if not csrf_header or not hmac.compare_digest(csrf_header, csrf_token):
                raise HTTPException(status_code=403, detail="csrf_token_invalid")
        acc = db.query(WellbeingAccount).filter(WellbeingAccount.id == account_id).first()
        if not acc:
            raise HTTPException(status_code=401, detail="account_not_found")
        stateless_sess = AuthSession(
            id=session_id,
            account_id=acc.id,
            role=acc.role,
            csrf_token=csrf_token,
            created_at=now,
            expires_at=datetime.fromtimestamp(exp_epoch, tz=timezone.utc),
            revoked_at=None,
        )
        return acc, stateless_sess
    if not sess or sess.revoked_at is not None:
        raise HTTPException(status_code=401, detail="invalid_session")
    exp = _as_utc(sess.expires_at)
    if exp is None or exp <= now:
        raise HTTPException(status_code=401, detail="session_expired")
    if enforce_csrf and method.upper() in UNSAFE_METHODS:
        if not csrf_header or not hmac.compare_digest(csrf_header, sess.csrf_token):
            raise HTTPException(status_code=403, detail="csrf_token_invalid")
    acc = db.query(WellbeingAccount).filter(WellbeingAccount.id == sess.account_id).first()
    if not acc:
        raise HTTPException(status_code=401, detail="account_not_found")
    return acc, sess


def revoke_auth_session(db: Session, session_id: str | None) -> None:
    if not session_id:
        return
    sess = db.query(AuthSession).filter(AuthSession.id == session_id).first()
    if sess and sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        record_audit(db, actor=f"{sess.role}:{sess.account_id}", action="logout", target="lumen_auth")
        db.commit()


def resolve_account_from_request(
    db: Session,
    request: Request | None,
    authorization: str | None,
    query_token: str | None = None,
) -> WellbeingAccount:
    cfg = load_policy_matrix_config()
    cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
    csrf_header_name = str((cfg.get("auth") or {}).get("csrf_header", "X-CSRF-Token"))

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        account = db.query(WellbeingAccount).filter(WellbeingAccount.active_token == token).first()
        if not account:
            raise HTTPException(status_code=401, detail="invalid_bearer_token")
        return account

    if request is not None:
        sess_cookie = request.cookies.get(cookie_name)
        if sess_cookie:
            csrf_val = request.headers.get(csrf_header_name)
            acc, _ = resolve_cookie_session(db, sess_cookie, request.method, csrf_val, enforce_csrf=True)
            return acc

    if query_token:
        account = db.query(WellbeingAccount).filter(WellbeingAccount.active_token == query_token.strip()).first()
        if not account:
            raise HTTPException(status_code=401, detail="invalid_bearer_token")
        return account

    raise HTTPException(status_code=401, detail="missing_authentication")


def authorize_endpoint(
    db: Session,
    authorization: str | None,
    endpoint_key: str,
    request: Request | None = None,
) -> WellbeingAccount:
    account = resolve_account_from_request(db, request, authorization)
    policy = get_endpoint_policy()
    allowed = policy.get(endpoint_key)
    if allowed is None or account.role not in allowed:
        record_audit(db, actor=f"{account.role}:{account.id}", action="access_denied", target=endpoint_key)
        db.commit()
        raise HTTPException(status_code=403, detail=f"role_not_authorized:{account.role}")
    return account


def require_policy(endpoint_key: str):
    def _dependency(
        request: Request,
        authorization: str | None = Header(default=None),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> WellbeingAccount:
        return authorize_endpoint(wb_db, authorization, endpoint_key, request=request)

    return Depends(_dependency)
