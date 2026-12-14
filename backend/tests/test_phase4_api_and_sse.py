import asyncio
import secrets
import time

from apps.campus_lms.app import sign_webhook_payload
from backend.app.db import SessionLocal
from backend.app.sse import broker
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.models import WellbeingEvidence, WellbeingFinding
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms


def _seed(isolated_env):
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=isolated_env["campus_client"])
        seed_wellbeing_data(wb_db, academic_db=db)
    finally:
        wb_db.close()
        db.close()


def test_student_isolation_across_academic_and_wellbeing_endpoints(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]

    rohan_h = {"Authorization": "Bearer tok_stu_rohan"}
    priya_h = {"Authorization": "Bearer tok_stu_priya"}
    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}

    rohan_home = lumen.get("/v1/home", headers=rohan_h).json()
    rohan_fid = rohan_home["important_change"]["finding_id"]
    rohan_plan = lumen.get("/v1/action-plan", headers=rohan_h).json()
    rohan_act_id = rohan_plan["primary_action"]["id"]
    rohan_ints = lumen.get("/v1/integrations", headers=rohan_h).json()["integrations"]
    rohan_int_id = rohan_ints[0]["id"]

    assert lumen.get(f"/v1/findings/{rohan_fid}", headers=aanya_h).status_code == 404
    assert lumen.patch(f"/v1/actions/{rohan_act_id}", headers=aanya_h, json={"status": "done"}).status_code == 404
    assert lumen.get(f"/v1/integrations/{rohan_int_id}/runs", headers=aanya_h).status_code == 404

    cap = lumen.post(
        "/v1/capsules",
        headers=rohan_h,
        json={"title": "Private", "sections": ["what_changed_and_when"], "expires_hours": 24},
    ).json()
    assert lumen.get(f"/v1/capsules/{cap['id']}/access-log", headers=aanya_h).status_code == 404

    priya_reqs = lumen.get("/v1/wellbeing/requests", headers=priya_h).json()["requests"]
    priya_req_id = priya_reqs[0]["id"]
    assert lumen.post(f"/v1/wellbeing/requests/{priya_req_id}/followup", headers=aanya_h).status_code == 404
    assert (
        lumen.post(
            "/v1/wellbeing/findings/wbf_stu_priya/answers",
            headers=aanya_h,
            json={"selected_option": "money"},
        ).status_code
        == 404
    )


def test_checkin_history_consents_grant_revoke_and_delete_removes_findings(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    priya_h = {"Authorization": "Bearer tok_stu_priya"}

    hist = lumen.get("/v1/wellbeing/checkins", headers=priya_h)
    assert hist.status_code == 200
    assert len(hist.json()["checkins"]) == 10
    assert all(c["source"] == "Demo history" for c in hist.json()["checkins"])

    consents = lumen.get("/v1/wellbeing/consents", headers=priya_h)
    assert consents.status_code == 200
    assert len(consents.json()["consents"]) == 5

    g = lumen.post("/v1/wellbeing/consents/staff_contact_suggestion/grant", headers=priya_h)
    assert g.status_code == 200
    assert g.json()["active"] is True

    r = lumen.post("/v1/wellbeing/consents/staff_contact_suggestion/revoke", headers=priya_h)
    assert r.status_code == 200
    assert r.json()["active"] is False

    del_res = lumen.delete("/v1/wellbeing/privacy/data", headers=priya_h)
    assert del_res.status_code == 200

    wb_db = WellbeingSessionLocal()
    try:
        assert wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == "stu_priya").count() == 0
        assert wb_db.query(WellbeingEvidence).filter(WellbeingEvidence.student_id == "stu_priya").count() == 0
    finally:
        wb_db.close()


def test_manager_insights_k_anonymity_and_no_pii_or_answers(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    mgr_h = {"Authorization": "Bearer tok_staff_manager"}
    staff_h = {"Authorization": "Bearer tok_staff_counselling"}
    priya_h = {"Authorization": "Bearer tok_stu_priya"}

    ins_small = lumen.get("/v1/staff/manager-insights", headers=mgr_h)
    assert ins_small.status_code == 200
    body_small = ins_small.json()
    assert body_small["min_cell_size"] == 5
    assert body_small["total_requests"] is None
    assert body_small["suppressed_small_cells"] is True
    assert body_small["department_breakdown"] == []
    assert "stu_priya" not in str(body_small)
    assert "stress" not in str(body_small)

    for idx in range(4):
        cr = lumen.post(
            "/v1/wellbeing/requests",
            headers=priya_h,
            json={"category": "counselling", "detail": f"Request {idx}"},
        )
        assert cr.status_code == 200

    ins_large = lumen.get("/v1/staff/manager-insights", headers=mgr_h).json()
    assert ins_large["total_requests"] >= 6
    assert len(ins_large["department_breakdown"]) == 1
    cell = ins_large["department_breakdown"][0]
    assert cell["department"] == "Counselling"
    assert cell["request_count"] >= 5
    assert "stu_priya" not in str(ins_large)
    assert "Priya" not in str(ins_large)

    reqs = lumen.get("/v1/wellbeing/requests", headers=priya_h).json()["requests"]
    target_id = reqs[0]["id"]
    assign_res = lumen.post(
        f"/v1/staff/requests/{target_id}/assign",
        headers=staff_h,
        json={"assignee": "Meenakshi Iyer"},
    )
    assert assign_res.status_code == 200
    status_res = lumen.post(
        f"/v1/staff/requests/{target_id}/status",
        headers=staff_h,
        json={"status": "in_progress", "detail": "Assigned and in review"},
    )
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "in_progress"


def test_desk_status_change_emits_request_updated_sse_within_3_seconds(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]

    queue = broker.subscribe("stu_priya")
    try:
        start = time.monotonic()
        desk_ev = isolated_env["campus_app"].state.store.update_desk_request_status(
            "req_priya_counselling", "in_progress", "Initial reply scheduled"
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

        async def _read_event():
            while True:
                msg = await asyncio.wait_for(queue.get(), timeout=3.0)
                if "event: request_updated" in msg:
                    return msg

        event_msg = asyncio.run(_read_event())
        elapsed = time.monotonic() - start
        assert elapsed < 3.0
        assert "req_priya_counselling" in event_msg
        assert "in_progress" in event_msg
    finally:
        broker.unsubscribe("stu_priya", queue)
