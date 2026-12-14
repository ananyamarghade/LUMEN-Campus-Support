import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from apps.campus_lms.app import sign_webhook_payload
from backend.app.db import SessionLocal
from backend.app.engine.pipeline import recompute_student_pipeline
from backend.app.integrations.sync_service import ingest_events
from backend.app.models import ActionItem, CanonicalEvent, Finding, IntegrationSource
from scripts.seed_lumen import seed_through_campus_lms


def _send_signed_webhook(lumen_client, payload: dict, delivery_id: str | None = None, ts: str | None = None):
    dlv = delivery_id or f"dlv_{secrets.token_hex(8)}"
    timestamp = ts or str(int(time.time()))
    body_bytes, signature = sign_webhook_payload(payload, "test-lumen-secret-123", timestamp, dlv)
    return lumen_client.post(
        "/v1/webhooks/lms",
        content=body_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LMS-Signature": signature,
            "X-LMS-Timestamp": timestamp,
            "X-LMS-Delivery-Id": dlv,
        },
    )


def test_seeded_personas_and_live_aanya_trigger(isolated_env):
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    db = SessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus)
    finally:
        db.close()

    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}
    home_before = lumen.get("/v1/home", headers=aanya_h).json()
    assert home_before["important_change"]["state"] == "HEALTHY"
    assert "inside your usual range" in home_before["important_change"]["headline"]

    ev = isolated_env["campus_app"].state.store.record_score("stu_aanya", "CS301-A5", 66.0)
    wh_resp = _send_signed_webhook(lumen, ev)
    assert wh_resp.status_code == 200
    assert wh_resp.json()["accepted"] == 1

    home_after = lumen.get("/v1/home", headers=aanya_h).json()
    assert home_after["important_change"]["state"] == "CLEAR"
    assert home_after["important_change"]["primary_pattern"] == "P1"
    assert home_after["important_change"]["course_id"] == "CS301"
    assert home_after["important_change"]["strength_label"] == "strong"

    fid = home_after["important_change"]["finding_id"]
    runway = lumen.get(f"/v1/findings/{fid}/runway?target=80", headers=aanya_h).json()
    assert runway["baseline_band"]["threshold_pct"] == 77
    assert "77%" in runway["baseline_band"]["threshold_text"]
    assert runway["lands_in_usual_range"] is True
    assert "not a prediction" in runway["calculation_note"].lower()

    rohan_h = {"Authorization": "Bearer tok_stu_rohan"}
    rohan_home = lumen.get("/v1/home", headers=rohan_h).json()
    assert rohan_home["important_change"]["state"] == "COMPOUND"
    assert rohan_home["important_change"]["primary_pattern"] == "P2"
    assert rohan_home["important_change"]["secondary_pattern"] == "P1"

    rohan_plan = lumen.get("/v1/action-plan", headers=rohan_h).json()
    assert len(rohan_plan["p2_plan"]) >= 1
    assert rohan_plan["primary_action"] is not None

    neil_home = lumen.get("/v1/home", headers={"Authorization": "Bearer tok_stu_neil"}).json()
    assert neil_home["important_change"]["state"] == "INSUFFICIENT_EVIDENCE"

    tara_home = lumen.get("/v1/home", headers={"Authorization": "Bearer tok_stu_tara"}).json()
    assert tara_home["important_change"]["state"] == "INCIDENT"

    isha_home = lumen.get("/v1/home", headers={"Authorization": "Bearer tok_stu_isha"}).json()
    assert isha_home["important_change"]["state"] == "HEALTHY"
    assert len(isha_home["pass_mark_notes"]) == 1
    assert isha_home["pass_mark_notes"][0]["course_id"] == "CS302"


def test_meera_ambiguity_question_and_cooldown(isolated_env):
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    db = SessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus)
    finally:
        db.close()

    meera_h = {"Authorization": "Bearer tok_stu_meera"}
    home = lumen.get("/v1/home", headers=meera_h).json()
    assert home["important_change"]["state"] == "AMBIGUOUS"
    q = home["open_question"]
    assert q is not None
    fid = q["finding_id"]

    pref = lumen.post(
        f"/v1/findings/{fid}/answers",
        headers=meera_h,
        json={"question_id": q["question_id"], "selected_option": "prefer_not_to_say"},
    )
    assert pref.status_code == 200
    assert pref.json()["state"] == "AMBIGUOUS"

    again_blocked = lumen.post(
        f"/v1/findings/{fid}/answers",
        headers=meera_h,
        json={"question_id": q["question_id"], "selected_option": "yes"},
    )
    assert again_blocked.status_code == 429

    db = SessionLocal()
    try:
        from backend.app.models import QuestionResponse

        db.query(QuestionResponse).filter(QuestionResponse.finding_id == fid).delete()
        db.commit()
    finally:
        db.close()

    yes_resp = lumen.post(
        f"/v1/findings/{fid}/answers",
        headers=meera_h,
        json={"question_id": q["question_id"], "selected_option": "yes"},
    )
    assert yes_resp.status_code == 200
    assert yes_resp.json()["state"] == "CLEAR"
    assert yes_resp.json()["primary_pattern"] == "P1"
    assert "You told us:" in yes_resp.json()["evidence_ledger"]["self_report"]


def test_determinism_out_of_order_and_idempotency(isolated_env):
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    db = SessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus)
        src = db.query(IntegrationSource).filter(IntegrationSource.student_id == "stu_aanya").first()
        ev1 = {
            "course_id": "CS301",
            "assessment_id": "CS301-A5",
            "score": 66.0,
            "max_score": 100.0,
            "graded_at": "2026-12-07T10:00:00Z",
        }
        run1 = ingest_events(db, src, [("score_posted", ev1)], trigger_type="test")
        assert run1.accepted_count == 1
        run_dup = ingest_events(db, src, [("score_posted", ev1)], trigger_type="test_dup")
        assert run_dup.duplicate_count == 1
        assert run_dup.accepted_count == 0

        f_ordered = db.query(Finding).filter(Finding.student_id == "stu_aanya").first()
        scores_ordered = f_ordered.scores_json

        existing = (
            db.query(CanonicalEvent)
            .filter(CanonicalEvent.student_id == "stu_aanya")
            .order_by(CanonicalEvent.occurred_at.desc())
            .all()
        )
        reversed_events = [(e.event_type, json.loads(e.payload_json)) for e in existing]
        db.query(CanonicalEvent).filter(CanonicalEvent.student_id == "stu_aanya").delete()
        db.commit()
        ingest_events(db, src, reversed_events, trigger_type="reverse_replay")
        f_replayed = db.query(Finding).filter(Finding.student_id == "stu_aanya").first()
        assert f_replayed.scores_json == scores_ordered
        assert f_replayed.state == "CLEAR"
        assert f_replayed.primary_pattern == "P1"
    finally:
        db.close()


def test_recovery_check_statuses(isolated_env):
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    db = SessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus)
    finally:
        db.close()

    ev = isolated_env["campus_app"].state.store.record_score("stu_aanya", "CS301-A5", 66.0)
    _send_signed_webhook(lumen, ev)

    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}
    plan = lumen.get("/v1/action-plan", headers=aanya_h).json()
    act_id = plan["primary_action"]["id"]

    patch_res = lumen.patch(f"/v1/actions/{act_id}", headers=aanya_h, json={"status": "done"})
    assert patch_res.status_code == 200
    assert patch_res.json()["recovery_status"] == "PENDING"

    db = SessionLocal()
    try:
        act = db.query(ActionItem).filter(ActionItem.id == act_id).first()
        act.completed_at = datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc)
        src = db.query(IntegrationSource).filter(IntegrationSource.student_id == "stu_aanya").first()
        db.commit()

        ingest_events(
            db,
            src,
            [
                (
                    "score_posted",
                    {
                        "course_id": "CS301",
                        "assessment_id": "CS301-A6",
                        "score": 83.0,
                        "max_score": 100.0,
                        "graded_at": "2026-12-13T10:00:00Z",
                    },
                ),
                (
                    "score_posted",
                    {
                        "course_id": "CS301",
                        "assessment_id": "CS301-A7",
                        "score": 84.0,
                        "max_score": 100.0,
                        "graded_at": "2026-12-23T10:00:00Z",
                    },
                ),
            ],
            trigger_type="recovery_scores",
        )
        recompute_student_pipeline(db, "stu_aanya")
    finally:
        db.close()

    prog = lumen.get("/v1/progress", headers=aanya_h).json()
    assert len(prog["completed_actions"]) == 1
    assert prog["completed_actions"][0]["recovery_status"] == "RECOVERING"
    assert "your trend since you did this" in prog["completed_actions"][0]["recovery_label"].lower()
