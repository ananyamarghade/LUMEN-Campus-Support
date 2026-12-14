import sqlite3
from datetime import datetime, timedelta, timezone

from backend.app.db import SessionLocal
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.engine import compute_wellbeing_series, recompute_wellbeing_for_student
from backend.app.wellbeing.config import load_wellbeing_engine_config
from backend.app.wellbeing.models import CheckIn, ConsentRecord, SupportRequest, WellbeingAccount, WellbeingFinding
from backend.app.wellbeing.retention import run_retention_cleanup
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms


def _seed_both(isolated_env):
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=isolated_env["campus_client"])
        seed_wellbeing_data(wb_db, academic_db=db)
    finally:
        wb_db.close()
        db.close()


def test_wellbeing_personas_priya_rohan_karan_divya_aanya(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]

    priya_h = {"Authorization": "Bearer tok_stu_priya"}
    priya = lumen.get("/v1/wellbeing/home", headers=priya_h).json()
    noticed = priya["what_we_noticed"]
    assert noticed["state"] == "MULTIPLE_PERSISTENT"
    assert set(noticed["patterns"]) == {"W1", "W2", "W3"}
    assert "Your grades and attendance have stayed steady." in noticed["statements"]
    assert noticed["source"] in {"Demo history", "Your check-in"}
    assert priya["clarifying_question"]["prompt"] == "Has something specific changed recently?"

    lumen.patch("/v1/wellbeing/privacy/consents", headers=priya_h, json={"scope": "staff_contact_suggestion", "granted": True})
    ans = lumen.post(
        f"/v1/wellbeing/findings/{noticed['finding_id']}/answers",
        headers=priya_h,
        json={"selected_option": "living_situation"},
    ).json()
    assert ans["routed_suggestion"]["department"] == "Hostel Welfare"
    assert "You told us:" in ans["routed_suggestion"]["label"]

    dir_res = lumen.get("/v1/wellbeing/directory", headers=priya_h).json()
    assert dir_res["desks"][0]["department"] == "Hostel Welfare"

    rohan = lumen.get("/v1/wellbeing/home", headers={"Authorization": "Bearer tok_stu_rohan"}).json()
    assert rohan["what_we_noticed"]["state"] == "EMERGING"
    assert rohan["what_we_noticed"]["patterns"] == ["W1"]
    assert rohan["what_we_noticed"]["context_link"] == "These happened in the same weeks."

    karan = lumen.get("/v1/wellbeing/home", headers={"Authorization": "Bearer tok_stu_karan"}).json()
    assert karan["what_we_noticed"]["state"] == "NO_CHANGE"
    assert karan["what_we_noticed"]["patterns"] == []
    assert len(karan["what_we_noticed"]["watching_notes"]) == 1

    divya = lumen.get("/v1/wellbeing/home", headers={"Authorization": "Bearer tok_stu_divya"}).json()
    assert divya["what_we_noticed"]["state"] == "NO_CHANGE"
    assert divya["what_we_noticed"]["trend_status"] == "RECOVERING"

    aanya = lumen.get("/v1/wellbeing/home", headers={"Authorization": "Bearer tok_stu_aanya"}).json()
    assert aanya["what_we_noticed"]["state"] == "NO_CHANGE"
    assert aanya["what_we_noticed"]["patterns"] == []


def test_single_signal_never_exceeds_watching_note_and_missing_items_ignored(isolated_env):
    _seed_both(isolated_env)
    wb_db = WellbeingSessionLocal()
    try:
        cfg = load_wellbeing_engine_config()
        for i in range(1, 7):
            wb_db.add(
                CheckIn(
                    id=f"chk_kabir_w{i}",
                    student_id="stu_kabir",
                    week_start=f"2026-10-{10 + i:02d}",
                    submitted_at=datetime(2026, 10, 10 + i, tzinfo=timezone.utc),
                    stress=2 if i <= 3 else 5,
                    overwhelm=None if i > 3 else 2,
                    connection=4,
                    routine=None,
                    financial_strain=None,
                    wants_support=False,
                    note_encrypted=None,
                    source="Your check-in",
                )
            )
        wb_db.commit()
        finding = recompute_wellbeing_for_student(wb_db, "stu_kabir")
        assert finding.state == "NO_CHANGE"
        assert "Watching note" in finding.watching_notes_json

        chks = wb_db.query(CheckIn).filter(CheckIn.student_id == "stu_kabir").order_by(CheckIn.week_start.asc()).all()
        routine_series = compute_wellbeing_series(chks, "routine", cfg)
        assert routine_series == []
        overwhelm_series = compute_wellbeing_series(chks, "overwhelm", cfg)
        assert len(overwhelm_series) == 3
    finally:
        wb_db.close()


def test_adaptive_checkin_conditions(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]
    diya_h = {"Authorization": "Bearer tok_stu_diya"}

    for wk, s_val, c_val in [("2026-10-12", 2, 4), ("2026-10-19", 2, 4), ("2026-10-26", 2, 4)]:
        r = lumen.post(
            "/v1/wellbeing/checkins",
            headers=diya_h,
            json={"week_start": wk, "stress": s_val, "connection": c_val, "wants_support": False},
        )
        assert r.status_code == 200

    form_w4 = lumen.get("/v1/wellbeing/checkins/form", headers=diya_h).json()
    assert form_w4["extra_items_shown"] is True
    assert "every fourth" in form_w4["reason"]

    lumen.post(
        "/v1/wellbeing/checkins",
        headers=diya_h,
        json={"week_start": "2026-11-02", "stress": 2, "connection": 4, "wants_support": False},
    )
    form_w5 = lumen.get("/v1/wellbeing/checkins/form", headers=diya_h).json()
    assert form_w5["extra_items_shown"] is False
    assert form_w5["shown_items"] == ["stress", "connection"]

    lumen.post(
        "/v1/wellbeing/checkins",
        headers=diya_h,
        json={"week_start": "2026-11-09", "stress": 4, "connection": 4, "wants_support": False},
    )
    form_w6 = lumen.get("/v1/wellbeing/checkins/form", headers=diya_h).json()
    assert form_w6["extra_items_shown"] is True
    assert "overwhelm" in form_w6["shown_items"]
    assert "routine" in form_w6["shown_items"]
    assert "financial_strain" not in form_w6["shown_items"]


def test_no_plaintext_notes_and_consent_revocation_and_retention(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]
    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}
    secret_phrase = "unique-private-hostel-remark-98765"

    res = lumen.post(
        "/v1/wellbeing/checkins",
        headers=aanya_h,
        json={"week_start": "2026-12-07", "stress": 2, "connection": 4, "wants_support": False, "note": secret_phrase},
    )
    assert res.status_code == 200

    raw_conn = sqlite3.connect(str(isolated_env["wb_db_path"]))
    try:
        rows = raw_conn.execute("SELECT note_encrypted FROM checkins WHERE student_id = 'stu_aanya'").fetchall()
        joined = " ".join(str(r[0]) for r in rows if r[0])
        assert secret_phrase not in joined
        assert "gAAAAA" in joined
    finally:
        raw_conn.close()

    exported = lumen.get("/v1/wellbeing/privacy/export", headers=aanya_h).json()
    assert any(c["note"] == secret_phrase for c in exported["checkins"])

    rev = lumen.patch(
        "/v1/wellbeing/privacy/consents",
        headers=aanya_h,
        json={"scope": "checkins", "granted": False},
    )
    assert rev.status_code == 200
    assert rev.json()["deleted"]["checkins"] >= 1

    wb_db = WellbeingSessionLocal()
    try:
        assert wb_db.query(CheckIn).filter(CheckIn.student_id == "stu_aanya").count() == 0
        old_dt = datetime.now(timezone.utc) - timedelta(days=200)
        wb_db.add(
            CheckIn(
                id="chk_expired_test",
                student_id="stu_meera",
                week_start="2026-01-01",
                submitted_at=old_dt,
                stress=2,
                connection=4,
                wants_support=False,
                source="Imported file",
            )
        )
        wb_db.commit()
        cleanup = run_retention_cleanup(wb_db, retention_days=180)
        assert cleanup["deleted_checkins"] >= 1
        assert wb_db.query(CheckIn).filter(CheckIn.id == "chk_expired_test").first() is None
    finally:
        wb_db.close()


def test_capsule_follows_redirect_desk_logs_and_48h_followup_limit(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]
    priya_h = {"Authorization": "Bearer tok_stu_priya"}
    staff_h = {"Authorization": "Bearer tok_staff_counselling"}
    hostel_h = {"Authorization": "Bearer tok_staff_hostel"}

    reqs = lumen.get("/v1/wellbeing/requests", headers=priya_h).json()["requests"]
    req_id = reqs[0]["id"]
    assert reqs[0]["reply_status"] == "No reply yet"
    assert reqs[0]["typical_first_response_days"] == 2.0

    att = lumen.post(
        f"/v1/wellbeing/requests/{req_id}/capsule",
        headers=priya_h,
        json={"sections": ["what_changed_and_when", "wellbeing_trend"]},
    )
    assert att.status_code == 200
    assert att.json()["capsule_id"] is not None

    f1 = lumen.post(f"/v1/wellbeing/requests/{req_id}/followup", headers=priya_h)
    assert f1.status_code == 200
    f2 = lumen.post(f"/v1/wellbeing/requests/{req_id}/followup", headers=priya_h)
    assert f2.status_code == 429

    read1 = lumen.get(f"/v1/staff/requests/{req_id}/capsule", headers=staff_h)
    assert read1.status_code == 200
    assert read1.json()["department"] == "Counselling"
    assert "wellbeing_trend" in read1.json()["content"]
    assert "stress" not in str(read1.json()["content"].get("checkins", ""))

    redir = lumen.post(
        f"/v1/staff/requests/{req_id}/redirect",
        headers=staff_h,
        json={"department": "Hostel Welfare", "detail": "Transferring to Hostel Welfare"},
    )
    assert redir.status_code == 200
    assert redir.json()["redirected_count"] == 1
    assert redir.json()["capsule_id"] is not None

    read2 = lumen.get(f"/v1/staff/requests/{req_id}/capsule", headers=hostel_h)
    assert read2.status_code == 200
    assert read2.json()["department"] == "Hostel Welfare"

    reqs_after = lumen.get("/v1/wellbeing/requests", headers=priya_h).json()["requests"]
    viewers = [lg["viewer_context"] for lg in reqs_after[0]["capsule_access_log"]]
    assert any("Counselling" in v for v in viewers)
    assert any("Hostel Welfare" in v for v in viewers)

    det = lumen.delete(f"/v1/wellbeing/requests/{req_id}/capsule", headers=priya_h)
    assert det.status_code == 200
    assert det.json()["capsule_id"] is None


def test_rbac_every_endpoint_and_no_staff_checkin_leak_and_argon2_login(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]

    login_bad = lumen.post(
        "/v1/wellbeing/auth/login",
        json={"email": "counselling.desk@campus.edu", "password": "wrong-password"},
    )
    assert login_bad.status_code == 401
    login_ok = lumen.post(
        "/v1/wellbeing/auth/login",
        json={"email": "counselling.desk@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["role"] == "services_staff"

    stu_h = {"Authorization": "Bearer tok_stu_priya"}
    staff_h = {"Authorization": "Bearer tok_staff_counselling"}
    mgr_h = {"Authorization": "Bearer tok_staff_manager"}
    admin_h = {"Authorization": "Bearer tok_admin_lumen"}

    staff_reqs = lumen.get("/v1/staff/requests", headers=staff_h)
    assert staff_reqs.status_code == 200
    for item in staff_reqs.json()["requests"]:
        assert "stress" not in item
        assert "overwhelm" not in item
        assert "note_encrypted" not in item

    role_matrix = [
        ("GET", "/v1/wellbeing/home", stu_h, staff_h),
        ("GET", "/v1/wellbeing/checkins/form", stu_h, staff_h),
        ("POST", "/v1/wellbeing/checkins", stu_h, staff_h),
        ("GET", "/v1/wellbeing/checkins", stu_h, staff_h),
        ("POST", "/v1/wellbeing/findings/wbf_stu_priya/answers", stu_h, staff_h),
        ("GET", "/v1/wellbeing/requests", stu_h, staff_h),
        ("POST", "/v1/wellbeing/requests", stu_h, staff_h),
        ("POST", "/v1/wellbeing/requests/req_priya_counselling/followup", stu_h, staff_h),
        ("POST", "/v1/wellbeing/requests/req_priya_counselling/capsule", stu_h, staff_h),
        ("DELETE", "/v1/wellbeing/requests/req_priya_counselling/capsule", stu_h, staff_h),
        ("GET", "/v1/wellbeing/directory", stu_h, None),
        ("GET", "/v1/wellbeing/helplines", staff_h, None),
        ("GET", "/v1/wellbeing/privacy", stu_h, staff_h),
        ("PATCH", "/v1/wellbeing/privacy/consents", stu_h, staff_h),
        ("GET", "/v1/wellbeing/consents", stu_h, staff_h),
        ("POST", "/v1/wellbeing/consents/staff_contact_suggestion/grant", stu_h, staff_h),
        ("POST", "/v1/wellbeing/consents/staff_contact_suggestion/revoke", stu_h, staff_h),
        ("PATCH", "/v1/wellbeing/privacy/settings", stu_h, staff_h),
        ("GET", "/v1/wellbeing/privacy/export", stu_h, staff_h),
        ("DELETE", "/v1/wellbeing/privacy/data", stu_h, staff_h),
        ("GET", "/v1/staff/requests", staff_h, stu_h),
        ("POST", "/v1/staff/requests/req_priya_counselling/assign", staff_h, stu_h),
        ("POST", "/v1/staff/requests/req_priya_counselling/status", staff_h, stu_h),
        ("POST", "/v1/staff/requests/req_priya_counselling/respond", staff_h, stu_h),
        ("POST", "/v1/staff/requests/req_priya_counselling/redirect", staff_h, stu_h),
        ("POST", "/v1/staff/requests/req_priya_counselling/resolve", staff_h, stu_h),
        ("GET", "/v1/staff/requests/req_priya_counselling/capsule", staff_h, stu_h),
        ("GET", "/v1/staff/desk-metrics", mgr_h, staff_h),
        ("GET", "/v1/staff/manager-insights", mgr_h, staff_h),
        ("POST", "/v1/admin/retention/run", admin_h, mgr_h),
        ("GET", "/v1/admin/audit-log", admin_h, staff_h),
    ]

    for method, path, allowed_h, denied_h in role_matrix:
        if denied_h is not None:
            r_den = lumen.request(method, path, headers=denied_h, json={})
            assert r_den.status_code == 403, f"Expected 403 for {method} {path}, got {r_den.status_code}"
        r_unauth = lumen.request(method, path, json={})
        assert r_unauth.status_code == 401, f"Expected 401 without token on {method} {path}"
        r_ok = lumen.request(method, path, headers=allowed_h, json={})
        assert r_ok.status_code != 403 and r_ok.status_code != 401, (
            f"Allowed role rejected on {method} {path}: {r_ok.status_code}"
        )


def test_campus_desk_sync_webhook_canonical_event_and_csv_import(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]

    login_desk = campus.post(
        "/login",
        json={"email": "counselling.desk@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    assert login_desk.status_code == 200
    desk_page = campus.get("/desk")
    assert desk_page.status_code == 200
    assert "Student Services Desk Queue" in desk_page.text

    import time
    import secrets
    from apps.campus_lms.app import sign_webhook_payload
    from backend.app.models import CanonicalEvent

    desk_ev = isolated_env["campus_app"].state.store.redirect_desk_request(
        "req_priya_counselling", "Student Affairs", "Routed to Student Affairs"
    )
    ts = str(int(time.time()))
    dlv = f"dlv_{secrets.token_hex(6)}"
    body_b, sig = sign_webhook_payload(desk_ev, "test-lumen-secret-123", ts, dlv)
    wh = lumen.post(
        "/v1/webhooks/lms",
        content=body_b,
        headers={"X-LMS-Signature": sig, "X-LMS-Timestamp": ts, "X-LMS-Delivery-Id": dlv},
    )
    assert wh.status_code == 200
    assert wh.json()["accepted"] == 1

    priya_reqs = lumen.get("/v1/wellbeing/requests", headers={"Authorization": "Bearer tok_stu_priya"}).json()["requests"]
    assert priya_reqs[0]["department"] == "Student Affairs"
    assert priya_reqs[0]["redirected_count"] == 1
    assert priya_reqs[0]["source"] == "Student Services desk"

    db = SessionLocal()
    try:
        ce = (
            db.query(CanonicalEvent)
            .filter(CanonicalEvent.student_id == "stu_priya", CanonicalEvent.event_type == "support_request_changed")
            .first()
        )
        assert ce is not None
    finally:
        db.close()

    csv_text = "\n".join(
        [
            "event_type,request_id,department,category,status,created_at,updated_at,redirected_count,detail",
            "support_request_changed,req_csv_aanya_1,Financial Aid,financial_aid,open,2026-12-01T10:00:00Z,2026-12-10T10:00:00Z,0,Imported bursary inquiry",
        ]
    )
    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}
    csv_res = lumen.post(
        "/v1/integrations/csv_upload/authorize",
        headers=aanya_h,
        json={"csv_text": csv_text, "display_name": "Imported Requests CSV"},
    )
    assert csv_res.status_code == 200
    aanya_reqs = lumen.get("/v1/wellbeing/requests", headers=aanya_h).json()["requests"]
    assert len(aanya_reqs) == 1
    assert aanya_reqs[0]["id"] == "req_csv_aanya_1"
    assert aanya_reqs[0]["source"] == "Imported file"


def test_sub_sigma_noise_never_creates_finding_and_shuffled_wellbeing_determinism(isolated_env):
    _seed_both(isolated_env)
    lumen = isolated_env["lumen_client"]
    wb_db = WellbeingSessionLocal()
    db = SessionLocal()
    try:
        from backend.app.integrations.sync_service import ingest_events
        from backend.app.models import Finding as AcademicFinding
        from backend.app.models import IntegrationSource

        src = db.query(IntegrationSource).filter(IntegrationSource.student_id == "stu_kabir").first()
        noise_events = [
            (
                "score_posted",
                {
                    "course_id": "CS301",
                    "assessment_id": f"CS301-NOISE-{idx}",
                    "score": score_val,
                    "max_score": 100.0,
                    "graded_at": f"2026-12-{10 + idx:02d}T10:00:00Z",
                },
            )
            for idx, score_val in enumerate([85.0, 87.0, 84.5, 86.0, 85.5], start=1)
        ]
        ingest_events(db, src, noise_events, trigger_type="sub_sigma_noise")
        ac_f = db.query(AcademicFinding).filter(AcademicFinding.student_id == "stu_kabir").first()
        assert ac_f.state == "HEALTHY"

        for wk_idx, val_s, val_c in [(1, 2, 4), (2, 2, 4), (3, 3, 4), (4, 2, 3), (5, 2, 4), (6, 2, 4)]:
            wb_db.add(
                CheckIn(
                    id=f"chk_diya_noise_{wk_idx}",
                    student_id="stu_diya",
                    week_start=f"2026-10-{10 + wk_idx:02d}",
                    submitted_at=datetime(2026, 10, 10 + wk_idx, tzinfo=timezone.utc),
                    stress=val_s,
                    overwhelm=2,
                    connection=val_c,
                    routine=4,
                    wants_support=False,
                    source="Your check-in",
                )
            )
        wb_db.commit()
        wb_noise_f = recompute_wellbeing_for_student(wb_db, "stu_diya", academic_db=db)
        assert wb_noise_f.state == "NO_CHANGE"

        priya_orig = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == "stu_priya").first()
        orig_scores = priya_orig.scores_json
        orig_state = priya_orig.state
        orig_patterns = priya_orig.patterns_json

        priya_chks = wb_db.query(CheckIn).filter(CheckIn.student_id == "stu_priya").all()
        reversed_copy = [
            {
                "id": c.id,
                "week_start": c.week_start,
                "submitted_at": c.submitted_at,
                "stress": c.stress,
                "overwhelm": c.overwhelm,
                "connection": c.connection,
                "routine": c.routine,
                "wants_support": c.wants_support,
                "note_encrypted": c.note_encrypted,
                "source": c.source,
            }
            for c in reversed(priya_chks)
        ]
        wb_db.query(CheckIn).filter(CheckIn.student_id == "stu_priya").delete()
        wb_db.commit()
        for row in reversed_copy:
            wb_db.add(CheckIn(student_id="stu_priya", **row))
        wb_db.commit()

        priya_replayed = recompute_wellbeing_for_student(wb_db, "stu_priya", academic_db=db)
        assert priya_replayed.state == orig_state
        assert priya_replayed.patterns_json == orig_patterns
        assert priya_replayed.scores_json == orig_scores
    finally:
        wb_db.close()
        db.close()

    res_dup = lumen.post(
        "/v1/wellbeing/checkins",
        headers={"Authorization": "Bearer tok_stu_aanya"},
        json={"week_start": "2026-10-12", "stress": 2, "connection": 4, "wants_support": False},
    )
    assert res_dup.status_code == 200
    assert res_dup.json()["finding_state"] == "NO_CHANGE"
