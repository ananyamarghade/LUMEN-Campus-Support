import sqlite3

from backend.app.db import SessionLocal
from backend.app.env_config import get_demo_password
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms


def _seed(isolated_env) -> None:
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=isolated_env["campus_client"])
        seed_wellbeing_data(wb_db, academic_db=db)
    finally:
        wb_db.close()
        db.close()


def test_step3_desks_isolation_encrypted_notes_redirect_and_habit_category(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    priya_h = {"Authorization": "Bearer tok_stu_priya"}
    counselling_h = {"Authorization": "Bearer tok_staff_counselling"}
    affairs_h = {"Authorization": "Bearer tok_staff_affairs"}

    cfg = lumen.get("/v1/config/ui", headers=priya_h).json()
    desks = cfg["desks"]
    assert {d["department"] for d in desks} == {
        "Counselling",
        "Student Affairs",
        "Financial Aid",
        "Hostel Welfare",
        "Career Mentor",
        "Communication Lab",
        "Academic Flexibility",
        "Faculty Mentor",
    }
    for d in desks:
        cat_keys = {c["key"] for c in d.get("categories", [])}
        if d["department"] == "Counselling":
            assert "habit_help" in cat_keys
        else:
            assert "habit_help" not in cat_keys

    req_id = "req_priya_counselling"
    att = lumen.post(
        f"/v1/wellbeing/requests/{req_id}/capsule",
        headers=priya_h,
        json={"sections": ["what_changed_and_when"]},
    )
    assert att.status_code == 200

    assert lumen.get(f"/v1/staff/requests/{req_id}", headers=affairs_h).status_code == 403
    assert lumen.post(
        f"/v1/staff/requests/{req_id}/notes",
        headers=affairs_h,
        json={"note": "unauthorized"},
    ).status_code == 403

    secret_note = "Sensitive counselling session follow-up note 771."
    saved_note = lumen.post(
        f"/v1/staff/requests/{req_id}/notes",
        headers=counselling_h,
        json={"note": secret_note},
    )
    assert saved_note.status_code == 200
    assert saved_note.json()["internal_note"] == secret_note

    con = sqlite3.connect(isolated_env["wb_db_path"])
    try:
        raw_rows = con.execute("SELECT internal_note_encrypted FROM support_requests WHERE id = ?", (req_id,)).fetchall()
        assert raw_rows and secret_note not in str(raw_rows)
    finally:
        con.close()

    due_res = lumen.post(
        f"/v1/staff/requests/{req_id}/followup-due",
        headers=counselling_h,
        json={"followup_due_at": "2026-12-20T10:00:00Z"},
    )
    assert due_res.status_code == 200
    assert due_res.json()["followup_due_at"]

    redir = lumen.post(
        f"/v1/staff/requests/{req_id}/redirect",
        headers=counselling_h,
        json={"department": "Student Affairs", "detail": "Transfer to Student Affairs"},
    )
    assert redir.status_code == 200

    assert lumen.get(f"/v1/staff/requests/{req_id}", headers=counselling_h).status_code == 403
    affairs_detail = lumen.get(f"/v1/staff/requests/{req_id}", headers=affairs_h)
    assert affairs_detail.status_code == 200
    assert affairs_detail.json()["internal_note"] == ""

    affairs_cap = lumen.get(f"/v1/staff/requests/{req_id}/capsule", headers=affairs_h)
    assert affairs_cap.status_code == 200
    logs = lumen.get("/v1/wellbeing/requests", headers=priya_h).json()["requests"][0]["capsule_access_log"]
    assert any("Student Affairs" in l["viewer_context"] for l in logs)

    close_res = lumen.post(
        f"/v1/staff/requests/{req_id}/close",
        headers=affairs_h,
        json={"outcome": "Scheduled fee deferral intake"},
    )
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "resolved"
    assert close_res.json()["closure_outcome"] == "Scheduled fee deferral intake"


def test_step3_officer_oncall_manager_admin_and_instructor_roles(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    pw = get_demo_password()

    rohan_h = {"Authorization": "Bearer tok_stu_rohan"}
    officer_h = {"Authorization": "Bearer tok_officer_lumen"}
    oncall_h = {"Authorization": "Bearer tok_oncall_lumen"}
    mgr_h = {"Authorization": "Bearer tok_staff_manager"}
    c_admin_h = {"Authorization": "Bearer tok_campus_admin_lumen"}
    priya_h = {"Authorization": "Bearer tok_stu_priya"}

    rev_before = lumen.get("/v1/officer/reviews", headers=officer_h).json()["reviews"]
    assert not any(r["student_id"] == "stu_rohan" and r["trigger_source"] == "academic_pattern" for r in rev_before)

    grant_res = lumen.post("/v1/wellbeing/consents/officer_review/grant", headers=rohan_h)
    assert grant_res.status_code == 200

    rev_after = lumen.get("/v1/officer/reviews", headers=officer_h)
    assert rev_after.status_code == 200
    assert "substance" not in rev_after.text.lower()
    rohan_rv = next(r for r in rev_after.json()["reviews"] if r["student_id"] == "stu_rohan")
    assert rohan_rv["evidence_ledger"]["support"]
    assert rohan_rv["rivals"]

    bad_dismiss = lumen.post(
        f"/v1/officer/reviews/{rohan_rv['id']}/decision",
        headers=officer_h,
        json={"decision": "dismiss", "reason": "  "},
    )
    assert bad_dismiss.status_code == 400

    approve_res = lumen.post(
        f"/v1/officer/reviews/{rohan_rv['id']}/decision",
        headers=officer_h,
        json={
            "decision": "approve",
            "target_desk": "Academic Flexibility",
            "assigned_owner": "Deepak Malhotra",
            "followup_due_at": "2026-12-22T09:00:00Z",
        },
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["case_number"].startswith("CAS-")
    assert approve_res.json()["target_desk"] == "Academic Flexibility"

    rohan_wb = lumen.get("/v1/wellbeing/home", headers=rohan_h).json()
    assert any(r["notice"] == "A support officer is reviewing this." for r in rohan_wb["officer_reviews"])

    urg_res = lumen.post("/v1/wellbeing/urgent", headers=priya_h).json()
    oncall_list = lumen.get("/v1/oncall/urgent", headers=oncall_h).json()["urgent_requests"]
    item = next(u for u in oncall_list if u["id"] == urg_res["id"])
    assert set(item.keys()) == {
        "id",
        "contact_ref",
        "created_at",
        "status",
        "acknowledged_by",
        "acknowledged_at",
        "action_note",
    }
    ack = lumen.post(f"/v1/oncall/urgent/{urg_res['id']}/acknowledge", headers=oncall_h)
    assert ack.status_code == 200
    assert ack.json()["acknowledged_by"] == "Anjali Deshmukh"

    priya_urg = lumen.get("/v1/wellbeing/urgent", headers=priya_h).json()["urgent_requests"]
    assert any("Acknowledged by Anjali Deshmukh" in u["acknowledgement_label"] for u in priya_urg)

    csv_resp = lumen.get("/v1/staff/manager-insights/export.csv", headers=mgr_h)
    assert csv_resp.status_code == 200
    assert "Not enough requests to show" in csv_resp.text
    assert "Priya" not in csv_resp.text

    assert lumen.get("/v1/staff/requests", headers=c_admin_h).status_code == 403
    assert lumen.get("/v1/staff/requests/req_priya_counselling", headers=c_admin_h).status_code == 403
    admin_ov = lumen.get("/v1/admin/overview", headers=c_admin_h)
    assert admin_ov.status_code == 200
    assert admin_ov.json()["retention_days"] == 180

    campus.post("/login", json={"email": "admin@campus.edu", "password": pw})
    assert campus.get("/desk").status_code == 403
    admin_page = campus.get("/admin")
    assert admin_page.status_code == 200
    assert "Campus Admin Console" in admin_page.text

    campus.post("/login", json={"email": "kavita.rao@campus.edu", "password": pw})
    assert campus.get("/desk").status_code == 403
    assert campus.get("/desk/insights").status_code == 403
    console_page = campus.get("/console")
    assert console_page.status_code == 200
    assert "Gradebook" in console_page.text
