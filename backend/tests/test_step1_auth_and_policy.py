from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.app.db import SessionLocal
from backend.app.env_config import get_demo_password
from backend.app.wellbeing.config import load_policy_matrix_config
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.models import AuthSession, WellbeingAuditLog
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms

POLICY_CFG = load_policy_matrix_config()
ALL_ROLES = list(POLICY_CFG["roles"])
ALL_ENDPOINTS = [
    (k, v["method"], v["path"], set(v["roles"]))
    for k, v in POLICY_CFG["endpoints"].items()
]


def _seed_step1(isolated_env) -> None:
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=isolated_env["campus_client"])
        seed_wellbeing_data(wb_db, academic_db=db)
    finally:
        wb_db.close()
        db.close()


def test_student_cookie_session_csrf_expiry_lockout_and_audit(isolated_env):
    _seed_step1(isolated_env)
    lumen = isolated_env["lumen_client"]
    pw = get_demo_password()

    staff_reject = lumen.post(
        "/v1/auth/login",
        json={"email": "counselling.desk@campus.edu", "password": pw},
    )
    assert staff_reject.status_code == 403

    for _ in range(4):
        bad = lumen.post(
            "/v1/auth/login",
            json={"email": "aanya.sharma@campus.edu", "password": "wrong-password"},
        )
        assert bad.status_code == 401
    fifth = lumen.post(
        "/v1/auth/login",
        json={"email": "aanya.sharma@campus.edu", "password": "wrong-password"},
    )
    assert fifth.status_code == 429

    locked_even_right = lumen.post(
        "/v1/auth/login",
        json={"email": "aanya.sharma@campus.edu", "password": pw},
    )
    assert locked_even_right.status_code == 429

    ok = lumen.post(
        "/v1/auth/login",
        json={"email": "priya.menon@campus.edu", "password": pw},
    )
    assert ok.status_code == 200
    assert ok.json()["role"] == "student"
    csrf_tok = ok.json()["csrf_token"]
    assert csrf_tok
    set_cookie_hdr = ",".join(ok.headers.get_list("set-cookie"))
    assert "httponly" in set_cookie_hdr.lower()
    assert "samesite=lax" in set_cookie_hdr.lower()
    assert "max-age=28800" in set_cookie_hdr.lower()

    no_csrf = lumen.post(
        "/v1/wellbeing/requests",
        json={"category": "counselling", "attach_capsule": False, "capsule_sections": [], "detail": "Test"},
    )
    assert no_csrf.status_code == 403
    assert "csrf_token_invalid" in no_csrf.text

    with_csrf = lumen.post(
        "/v1/wellbeing/requests",
        headers={"X-CSRF-Token": csrf_tok},
        json={"category": "counselling", "attach_capsule": False, "capsule_sections": [], "detail": "Session test"},
    )
    assert with_csrf.status_code == 200

    wb_db = WellbeingSessionLocal()
    try:
        sess = wb_db.query(AuthSession).order_by(AuthSession.created_at.desc()).first()
        assert sess is not None
        sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        wb_db.commit()
    finally:
        wb_db.close()

    expired = lumen.get("/v1/home")
    assert expired.status_code == 401

    ok2 = lumen.post(
        "/v1/auth/login",
        json={"email": "priya.menon@campus.edu", "password": pw},
    )
    assert ok2.status_code == 200
    csrf2 = ok2.json()["csrf_token"]
    out = lumen.post("/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
    assert out.status_code == 200
    after_out = lumen.get("/v1/home")
    assert after_out.status_code == 401

    wb_db = WellbeingSessionLocal()
    try:
        actions = {
            r.action
            for r in wb_db.query(WellbeingAuditLog).all()
        }
        assert {"login_failed", "login_locked", "login_role_rejected", "login_success", "logout"}.issubset(actions)
    finally:
        wb_db.close()


def test_campus_login_role_redirects_lockout_and_zero_credentials_on_pages(isolated_env):
    campus = isolated_env["campus_client"]
    pw = get_demo_password()

    login_html = campus.get("/login")
    assert login_html.status_code == 200
    assert pw not in login_html.text

    stu_login_ts = Path(__file__).resolve().parent.parent.parent / "frontend" / "src" / "components" / "StudentLogin.tsx"
    assert pw not in stu_login_ts.read_text(encoding="utf-8")

    stu_reject = campus.post(
        "/login",
        json={"email": "aanya.sharma@campus.edu", "password": pw},
    )
    assert stu_reject.status_code == 403

    role_landings = [
        ("kavita.rao@campus.edu", "instructor", "/console"),
        ("counselling.desk@campus.edu", "desk_staff", "/desk"),
        ("support.officer@campus.edu", "support_officer", "/officer"),
        ("oncall.duty@campus.edu", "on_call_responder", "/oncall"),
        ("services.manager@campus.edu", "services_manager", "/desk/insights"),
        ("admin@campus.edu", "campus_admin", "/admin"),
    ]
    for email, expected_role, expected_landing in role_landings:
        res = campus.post("/login", json={"email": email, "password": pw})
        assert res.status_code == 200
        assert res.json()["role"] == expected_role
        assert res.json()["landing"] == expected_landing
        landing_resp = campus.get(expected_landing)
        assert landing_resp.status_code == 200
        csrf_c = res.json()["csrf_token"]
        out_resp = campus.post("/logout", headers={"Accept": "application/json", "X-CSRF-Token": csrf_c})
        assert out_resp.status_code == 200

    for _ in range(5):
        bad = campus.post("/login", json={"email": "kavita.rao@campus.edu", "password": "wrong"})
    assert bad.status_code == 429

    audit_rows = isolated_env["campus_app"].state.store.list_campus_audit_log()
    audit_actions = {r["action"] for r in audit_rows}
    assert {"login_success", "login_failed", "login_locked", "login_role_rejected", "logout"}.issubset(audit_actions)


def test_policy_matrix_every_endpoint_and_role(isolated_env):
    _seed_step1(isolated_env)
    lumen = isolated_env["lumen_client"]

    role_tokens = {
        "student": "tok_stu_priya",
        "instructor": "tok_inst_kavita",
        "desk_staff": "tok_staff_counselling",
        "services_staff": "tok_staff_counselling",
        "support_officer": "tok_officer_lumen",
        "on_call_responder": "tok_oncall_lumen",
        "services_manager": "tok_staff_manager",
        "campus_admin": "tok_campus_admin_lumen",
        "admin": "tok_admin_lumen",
    }

    for endpoint_key, method, path_template, allowed_roles in ALL_ENDPOINTS:
        tok_stu = "tok_stu_kabir" if endpoint_key in ("wellbeing_privacy_delete", "wellbeing_consent_revoke") else "tok_stu_priya"
        role_tokens["student"] = tok_stu
        path = (
            path_template.replace("{finding_id}", "wbf_stu_priya")
            .replace("{action_id}", "act_missing")
            .replace("{provider}", "campus_lms")
            .replace("{integration_id}", "int_missing")
            .replace("{capsule_id}", "cap_missing")
            .replace("{request_id}", "req_priya_counselling")
            .replace("{review_id}", "rev_missing")
            .replace("{urgent_id}", "urg_missing")
            .replace("{scope}", "staff_contact_suggestion")
        )
        unauth = lumen.request(method, path, json={})
        assert unauth.status_code == 401, f"Missing 401 unauth on {endpoint_key} ({method} {path})"

        for role in ALL_ROLES:
            resp = lumen.request(method, path, headers={"Authorization": f"Bearer {role_tokens[role]}"}, json={})
            if role in allowed_roles:
                assert resp.status_code != 401 and resp.status_code != 403, (
                    f"Allowed role {role} got {resp.status_code} on {endpoint_key} ({method} {path}): {resp.text}"
                )
            else:
                assert resp.status_code == 403, (
                    f"Disallowed role {role} got {resp.status_code} instead of 403 on {endpoint_key} ({method} {path})"
                )
