import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
_ENV_LOADED = False
_EPHEMERAL_WEBHOOK_SECRET = secrets.token_urlsafe(32)
_EPHEMERAL_SESSION_SECRET = secrets.token_urlsafe(32)
_INPROCESS_CAMPUS_CLIENT: Any = None


def set_inprocess_campus_client(client: Any) -> None:
    global _INPROCESS_CAMPUS_CLIENT
    _INPROCESS_CAMPUS_CLIENT = client


def get_inprocess_campus_client() -> Any:
    return _INPROCESS_CAMPUS_CLIENT


def load_dotenv_once() -> None:
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def get_campus_lms_url() -> str:
    load_dotenv_once()
    return os.environ.get("CAMPUS_LMS_URL", "http://127.0.0.1:8002").rstrip("/")


def get_campus_public_url() -> str:
    load_dotenv_once()
    explicit = os.environ.get("CAMPUS_LMS_PUBLIC_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    if os.environ.get("VERCEL"):
        return ""
    return get_campus_lms_url()


def get_lumen_api_url() -> str:
    load_dotenv_once()
    explicit = os.environ.get("LUMEN_API_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    wh = os.environ.get("LUMEN_WEBHOOK_URL", "").strip()
    if "/v1/" in wh:
        return wh.split("/v1/", 1)[0].rstrip("/")
    return "http://127.0.0.1:8000"


def get_frontend_url() -> str:
    load_dotenv_once()
    return os.environ.get("FRONTEND_URL", "http://127.0.0.1:5173").rstrip("/")


def get_webhook_url() -> str:
    load_dotenv_once()
    return os.environ.get("LUMEN_WEBHOOK_URL", f"{get_lumen_api_url()}/v1/webhooks/lms")


def get_runtime_data_dir() -> Path:
    if os.environ.get("VERCEL"):
        target = Path("/tmp/lumen_data")
    else:
        target = ROOT_DIR / "data"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _vercel_derived_secret(purpose: str) -> str:
    seed_material = ":".join(
        [
            os.environ.get("VERCEL_PROJECT_ID", ""),
            os.environ.get("VERCEL_GIT_REPO_ID", ""),
            get_demo_password(),
            purpose,
        ]
    )
    return hashlib.sha256(seed_material.encode("utf-8")).hexdigest()


def get_webhook_secret() -> str:
    load_dotenv_once()
    val = os.environ.get("LUMEN_WEBHOOK_SECRET", "").strip()
    if val:
        return val
    if os.environ.get("VERCEL"):
        return _vercel_derived_secret("webhook")
    secret_file = get_runtime_data_dir() / ".webhook_secret"
    if secret_file.exists():
        return secret_file.read_text(encoding="utf-8").strip()
    secret_file.write_text(_EPHEMERAL_WEBHOOK_SECRET, encoding="utf-8")
    return _EPHEMERAL_WEBHOOK_SECRET


def get_session_secret() -> str:
    load_dotenv_once()
    val = os.environ.get("LUMEN_SESSION_SECRET", "").strip()
    if val:
        return val
    if os.environ.get("VERCEL"):
        return _vercel_derived_secret("session")
    secret_file = get_runtime_data_dir() / ".session_secret"
    if secret_file.exists():
        return secret_file.read_text(encoding="utf-8").strip()
    secret_file.write_text(_EPHEMERAL_SESSION_SECRET, encoding="utf-8")
    return _EPHEMERAL_SESSION_SECRET


def is_ephemeral_vercel_runtime() -> bool:
    return bool(os.environ.get("VERCEL")) and not os.environ.get("LUMEN_WELLBEING_DB_URL")


def sign_stateless_session_id(account_id: str, exp_epoch: int, csrf_token: str) -> str:
    payload = f"sv1.{account_id}.{exp_epoch}.{csrf_token}"
    sig = hmac.new(get_session_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_stateless_session_id(session_id: str) -> tuple[str, int, str] | None:
    parts = session_id.split(".")
    if len(parts) != 5 or parts[0] != "sv1":
        return None
    _, account_id, raw_exp, csrf_token, sig = parts
    try:
        exp_epoch = int(raw_exp)
    except ValueError:
        return None
    payload = f"sv1.{account_id}.{raw_exp}.{csrf_token}"
    expected = hmac.new(get_session_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return account_id, exp_epoch, csrf_token


def get_session_ttl_hours() -> int:
    load_dotenv_once()
    return int(os.environ.get("SESSION_TTL_HOURS", "8"))


def get_login_max_failures() -> int:
    load_dotenv_once()
    return int(os.environ.get("LOGIN_MAX_FAILURES", "5"))


def get_login_lockout_minutes() -> int:
    load_dotenv_once()
    return int(os.environ.get("LOGIN_LOCKOUT_MINUTES", "15"))


def is_cookie_secure() -> bool:
    load_dotenv_once()
    return os.environ.get("COOKIE_SECURE", "false").strip().lower() == "true"


def get_cors_origins() -> list[str]:
    load_dotenv_once()
    raw = os.environ.get(
        "CORS_ALLOW_ORIGINS",
        "http://127.0.0.1:5173,http://127.0.0.1:5175,http://localhost:5173,http://localhost:5175",
    )
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    fe = get_frontend_url()
    if fe and fe not in origins:
        origins.append(fe)
    return origins


def get_demo_password() -> str:
    load_dotenv_once()
    val = os.environ.get("LUMEN_DEMO_PASSWORD", "").strip()
    if val:
        return val
    return "lumen-demo-pass-2026"
