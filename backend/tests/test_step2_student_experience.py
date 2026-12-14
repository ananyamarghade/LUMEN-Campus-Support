import re

from backend.app.db import SessionLocal
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.models import OfficerReview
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


def test_step2_ui_config_help_topic_batch_capsule_closure_and_urgent(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    headers = {"Authorization": "Bearer tok_stu_priya"}

    cfg_resp = lumen.get("/v1/config/ui", headers=headers)
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert len(cfg["desks"]) == 8
    assert len(cfg["tour_steps"]) == 3
    assert len(cfg["journey_steps"]) == 5
    assert cfg["closure_options"]["choices"]
    assert any(opt["key"] == "family_or_money" for opt in cfg["help_topic_options"])
    assert any(s["scope"] == "officer_review" for s in cfg["consent_scopes"])

    chk = lumen.post(
        "/v1/wellbeing/checkins",
        headers=headers,
        json={
            "stress": 4,
            "connection": 4,
            "help_topic": "family_or_money",
            "wants_support": True,
            "note": "",
        },
    )
    assert chk.status_code == 200

    wb_home = lumen.get("/v1/wellbeing/home", headers=headers).json()
    assert wb_home["latest_help_topic"] == "family_or_money"
    option_depts = [o["department"] for o in wb_home["your_options"]]
    assert "Academic Flexibility" in option_depts
    assert "Faculty Mentor" in option_depts
    assert "Financial Aid" in option_depts
    assert "Counselling" not in option_depts
    for opt in wb_home["your_options"]:
        assert len(opt["why_seeing_this"]) > 10
    assert any(r["notice"] == "A support officer is reviewing this." for r in wb_home["officer_reviews"])

    batch_resp = lumen.post(
        "/v1/wellbeing/requests/batch",
        headers=headers,
        json={
            "departments": ["Academic Flexibility", "Faculty Mentor"],
            "attach_capsule": True,
            "capsule_sections": ["what_changed_and_when", "upcoming_deadlines"],
            "detail": "Term workload adjustment options",
        },
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["capsule_id"]
    assert len(batch["requests"]) == 2
    assert len({r["capsule_id"] for r in batch["requests"]}) == 1
    for req in batch["requests"]:
        assert [s["label"] for s in req["journey_steps"]] == [
            "Sent",
            "Seen",
            "With a person",
            "Follow-up",
            "Closed",
        ]

    campus = isolated_env["campus_client"]
    first_req_id = batch["requests"][0]["id"]
    reqs_before = campus.get(
        "/api/v1/desk/requests",
        headers={"Authorization": "Bearer tok_stu_priya"},
    )
    assert reqs_before.status_code in (200, 401, 403)

    from backend.app.wellbeing.models import SupportRequest

    wb_db = WellbeingSessionLocal()
    try:
        row = wb_db.query(SupportRequest).filter(SupportRequest.id == first_req_id).first()
        row.status = "resolved"
        wb_db.commit()
    finally:
        wb_db.close()

    reopen = lumen.post(
        f"/v1/wellbeing/requests/{first_req_id}/closure",
        headers=headers,
        json={"answer": "partly"},
    )
    assert reopen.status_code == 200
    assert reopen.json()["status"] == "open"
    assert reopen.json()["closure_answer"] == "partly"

    urg = lumen.post("/v1/wellbeing/urgent", headers=headers)
    assert urg.status_code == 200
    urg_body = urg.json()
    assert urg_body["acknowledgement_label"] == "Pending on-call acknowledgement"
    assert "not monitored in real time" in urg_body["not_monitored_notice"].lower()
    assert len(urg_body["emergency_steps"]) >= 1

    urg_list = lumen.get("/v1/wellbeing/urgent", headers=headers).json()["urgent_requests"]
    assert any(u["id"] == urg_body["id"] for u in urg_list)


def test_step2_student_payloads_have_no_internal_jargon(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    headers = {"Authorization": "Bearer tok_stu_priya"}
    home = lumen.get("/v1/home", headers=headers).json()
    wb = lumen.get("/v1/wellbeing/home", headers=headers).json()
    plan = lumen.get("/v1/action-plan", headers=headers).json()

    texts = [
        home["important_change"]["headline"],
        home["important_change"]["summary"],
        wb["what_we_noticed"]["summary"],
        *wb["what_we_noticed"]["statements"],
        plan["human_route"]["reason"],
    ]
    jargon = re.compile(r"\b(baseline|sigma|cusum|z-score|p1|p2|p3|w1|w2|w3|w4)\b", re.I)
    for txt in texts:
        assert not jargon.search(txt), f"Unexpected jargon in student text: {txt}"
