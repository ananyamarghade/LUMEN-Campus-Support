from backend.app.db import SessionLocal
from backend.app.wellbeing.config import load_desks_config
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


def test_step4_sneha_arjun_rahul_and_full_staff_roster(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    campus_store = isolated_env["campus_app"].state.store

    sneha_h = {"Authorization": "Bearer tok_stu_sneha"}
    sneha_wb = lumen.get("/v1/wellbeing/home", headers=sneha_h).json()
    noticed = sneha_wb["what_we_noticed"]
    assert noticed["patterns"] == ["W1"]
    assert "You still feel connected to people on campus." in noticed["counter_evidence"]
    assert lumen.get("/v1/wellbeing/requests", headers=sneha_h).json()["requests"] == []

    chk = lumen.post(
        "/v1/wellbeing/checkins",
        headers=sneha_h,
        json={"stress": 4, "connection": 4, "help_topic": "family_or_money", "wants_support": False, "note": ""},
    )
    assert chk.status_code == 200
    sneha_after = lumen.get("/v1/wellbeing/home", headers=sneha_h).json()
    opt_depts = [o["department"] for o in sneha_after["your_options"]]
    assert set(["Academic Flexibility", "Faculty Mentor", "Financial Aid"]).issubset(set(opt_depts))
    assert "Counselling" not in opt_depts

    arjun_h = {"Authorization": "Bearer tok_stu_arjun"}
    arjun_home = lumen.get("/v1/home", headers=arjun_h).json()
    assert arjun_home["important_change"]["state"] == "HEALTHY"
    arjun_wb = lumen.get("/v1/wellbeing/home", headers=arjun_h).json()
    assert arjun_wb["latest_help_topic"] == "communication_practice"
    arjun_reqs = lumen.get("/v1/wellbeing/requests", headers=arjun_h).json()["requests"]
    comm_req = next(r for r in arjun_reqs if r["department"] == "Communication Lab")
    assert comm_req["status"] == "resolved"
    assert comm_req["closure_pending"] is True

    reopen = lumen.post(
        f"/v1/wellbeing/requests/{comm_req['id']}/closure",
        headers=arjun_h,
        json={"answer": "no"},
    )
    assert reopen.status_code == 200
    assert reopen.json()["status"] == "open"

    rahul_h = {"Authorization": "Bearer tok_stu_rahul"}
    rahul_acad = lumen.get("/v1/academic-health", headers=rahul_h).json()
    assert rahul_acad["finding"]["state"] in ("CLEAR", "COMPOUND", "AMBIGUOUS")

    officer_h = {"Authorization": "Bearer tok_officer_lumen"}
    reviews = lumen.get("/v1/officer/reviews", headers=officer_h).json()["reviews"]
    rahul_rv = next(r for r in reviews if r["student_id"] == "stu_rahul" and r["trigger_source"] == "academic_pattern")
    assert rahul_rv["evidence_ledger"]["support"]
    assert rahul_rv["rivals"]
    assert "checkins" not in str(rahul_rv).lower()

    accounts = campus_store.get_campus_accounts()
    staff_depts = {a["department"] for a in accounts if a["role"] in ("desk_staff", "services_staff")}
    configured_depts = {d["department"] for d in load_desks_config()}
    assert configured_depts.issubset(staff_depts)
    assert sum(1 for a in accounts if a["role"] == "instructor") >= 2
    assert any(a["role"] == "support_officer" for a in accounts)
    assert any(a["role"] == "on_call_responder" for a in accounts)
    assert any(a["role"] == "services_manager" for a in accounts)
    assert any(a["role"] in ("campus_admin", "admin") for a in accounts)
