from urllib.parse import parse_qs, urlparse


def test_oauth_flow_scopes_and_pagination(isolated_env):
    campus = isolated_env["campus_client"]

    consent_page = campus.get("/oauth/authorize?student_id=stu_aanya")
    assert consent_page.status_code == 200
    assert "courses:read" in consent_page.text

    auth_resp = campus.post(
        "/oauth/authorize",
        data={
            "redirect_uri": "http://127.0.0.1:5173/integrations",
            "state": "xyz",
            "student_id": "stu_aanya",
            "decision": "approve",
            "scopes": ["courses:read", "assessments:read", "submissions:read"],
        },
        follow_redirects=False,
    )
    assert auth_resp.status_code == 302
    code = parse_qs(urlparse(auth_resp.headers["location"]).query)["code"][0]

    tok_resp = campus.post("/oauth/token", json={"code": code, "grant_type": "authorization_code"})
    assert tok_resp.status_code == 200
    token = tok_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    courses = campus.get("/api/v1/courses", headers=headers)
    assert courses.status_code == 200
    assert len(courses.json()["items"]) == 4

    subs_p1 = campus.get("/api/v1/submissions?page=1&page_size=5", headers=headers)
    assert subs_p1.status_code == 200
    body = subs_p1.json()
    assert len(body["items"]) == 5
    assert body["next_page"] == 2
    assert all(item["score"] is None for item in body["items"])

    att_denied = campus.get("/api/v1/attendance", headers=headers)
    assert att_denied.status_code == 403

    rev = campus.post("/oauth/revoke", json={"token": token})
    assert rev.status_code == 200
    assert rev.json()["revoked"] is True

    after_revoke = campus.get("/api/v1/courses", headers=headers)
    assert after_revoke.status_code == 403


def test_console_renders_and_clock_advances(isolated_env):
    campus = isolated_env["campus_client"]
    login_r = campus.post(
        "/login",
        json={"email": "kavita.rao@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    assert login_r.status_code == 200
    csrf_h = {"X-CSRF-Token": login_r.json()["csrf_token"]}

    res = campus.get("/console")
    assert res.status_code == 200
    assert "Campus LMS Instructor Console" in res.text

    clk = campus.post("/console/clock", headers={"Accept": "application/json", **csrf_h})
    assert clk.status_code == 200
    assert clk.json()["current_week"] == 9
    assert clk.json()["emitted"] >= 3


def test_webhook_pause_retry_resume_and_desk_insights(isolated_env):
    campus = isolated_env["campus_client"]
    login_inst = campus.post(
        "/login",
        json={"email": "kavita.rao@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    assert login_inst.status_code == 200
    inst_csrf = {"X-CSRF-Token": login_inst.json()["csrf_token"]}

    pause_resp = campus.post("/console/deliveries/pause", headers=inst_csrf, follow_redirects=False)
    assert pause_resp.status_code == 303
    assert "paused" in pause_resp.headers["location"].lower()

    console_paused = campus.get("/console")
    assert console_paused.status_code == 200
    assert "Paused" in console_paused.text

    score_resp = campus.post(
        "/console/api/score",
        headers=inst_csrf,
        json={"student_id": "stu_aanya", "assessment_id": "CS301-A5", "score": 66.0},
    )
    assert score_resp.status_code == 200
    dlv = score_resp.json()["webhook"]
    assert dlv["status_code"] is None
    assert dlv["detail"] == "paused"
    delivery_id = dlv["delivery_id"]

    resume_resp = campus.post("/console/deliveries/resume", headers=inst_csrf, follow_redirects=False)
    assert resume_resp.status_code == 303
    assert "resumed" in resume_resp.headers["location"].lower()

    retry_resp = campus.post(f"/console/deliveries/{delivery_id}/retry", headers=inst_csrf, follow_redirects=False)
    assert retry_resp.status_code == 303
    assert "Retried" in retry_resp.headers["location"]

    console_after = campus.get("/console")
    assert console_after.status_code == 200
    assert "Active" in console_after.text

    login_mgr = campus.post(
        "/login",
        json={"email": "services.manager@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    assert login_mgr.status_code == 200

    desk_manager = campus.get("/desk?role=manager")
    assert desk_manager.status_code == 200
    assert "manager" in desk_manager.text.lower()

    insights = campus.get("/desk/insights")
    assert insights.status_code == 200
    assert "Student Services Manager Insights" in insights.text
    assert "Departments suppressed below cell threshold" in insights.text
