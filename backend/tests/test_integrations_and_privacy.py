import json
import secrets
import time

import httpx

from apps.campus_lms.app import sign_webhook_payload
from backend.app.config_loader import load_mapping_config
from backend.app.db import SessionLocal
from backend.app.integrations.adapters import CanvasFormatRestAdapter, MoodleWebServiceAdapter
from backend.app.models import CanonicalEvent, SignalObservation
from scripts.seed_lumen import seed_through_campus_lms


def test_canvas_and_moodle_adapters_with_recorded_fixtures_and_429_retry():
    canvas_attempts = {"courses": 0}

    def canvas_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/courses":
            canvas_attempts["courses"] += 1
            if canvas_attempts["courses"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "rate_limited"})
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 101,
                        "course_code": "CS301",
                        "name": "Database Systems",
                        "teachers": [{"display_name": "Dr. Kavita Rao"}],
                        "created_at": "2026-10-12T09:00:00Z",
                    }
                ],
            )
        if request.url.path == "/api/v1/courses/101/assignments":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 501,
                        "course_id": 101,
                        "name": "ER Modeling Assignment",
                        "assignment_group_weight": 15.0,
                        "points_possible": 100.0,
                        "created_at": "2026-10-12T09:00:00Z",
                        "due_at": "2026-10-17T23:59:00Z",
                        "topic_tags": ["schema"],
                    }
                ],
            )
        if request.url.path == "/api/v1/courses/101/students/submissions":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 901,
                        "course_id": 101,
                        "assignment_id": 501,
                        "submitted_at": "2026-10-17T04:00:00Z",
                        "cached_due_date": "2026-10-17T23:59:00Z",
                        "score": 84.0,
                        "assignment": {"points_possible": 100.0},
                        "graded_at": "2026-10-18T10:00:00Z",
                    }
                ],
            )
        return httpx.Response(404)

    canvas_client = httpx.Client(transport=httpx.MockTransport(canvas_handler))
    canvas_adapter = CanvasFormatRestAdapter("https://canvas.example.edu", "canvas-tok", http_client=canvas_client)
    c_events, _ = canvas_adapter.fetch_events(
        ["courses:read", "assessments:read", "submissions:read", "scores:read"],
        {},
        load_mapping_config("canvas_rest"),
    )
    assert canvas_attempts["courses"] == 2
    assert [e[0] for e in c_events] == [
        "course_enrolled",
        "assessment_published",
        "submission_recorded",
        "score_posted",
    ]
    assert c_events[0][1]["instructor"] == "Dr. Kavita Rao"
    assert c_events[3][1]["score"] == 84.0

    def moodle_handler(request: httpx.Request) -> httpx.Response:
        fn = request.url.params.get("wsfunction")
        if fn == "core_enrol_get_users_courses":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 202,
                        "shortname": "MA204",
                        "fullname": "Probability and Statistics",
                        "contacts": [{"fullname": "Prof. Arvind Kulkarni"}],
                        "startdate": 1791795600,
                    }
                ],
            )
        if fn == "mod_assign_get_assignments":
            return httpx.Response(
                200,
                json={
                    "courses": [
                        {
                            "id": 202,
                            "assignments": [
                                {
                                    "id": 601,
                                    "course": 202,
                                    "name": "Axioms Set",
                                    "weight": 10.0,
                                    "grade": 100.0,
                                    "allowsubmissionsfromdate": 1791795600,
                                    "duedate": 1792281540,
                                }
                            ],
                        }
                    ]
                },
            )
        if fn == "mod_assign_get_submissions":
            return httpx.Response(
                200,
                json={
                    "assignments": [
                        {
                            "assignmentid": 601,
                            "courseid": 202,
                            "submissions": [{"id": 88, "timemodified": 1792210000, "duedate": 1792281540}],
                        }
                    ]
                },
            )
        if fn == "gradereport_user_get_grade_items":
            return httpx.Response(
                200,
                json={
                    "usergrades": [
                        {
                            "courseid": 202,
                            "gradeitems": [
                                {
                                    "id": 77,
                                    "iteminstance": 601,
                                    "graderaw": 78.0,
                                    "grademax": 100.0,
                                    "gradedategraded": 1792360000,
                                }
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    moodle_client = httpx.Client(transport=httpx.MockTransport(moodle_handler))
    moodle_adapter = MoodleWebServiceAdapter("https://moodle.example.edu", "moodle-tok", http_client=moodle_client)
    m_events, _ = moodle_adapter.fetch_events(
        ["courses:read", "assessments:read", "submissions:read", "scores:read"],
        {},
        load_mapping_config("moodle_ws"),
    )
    assert [e[0] for e in m_events] == [
        "course_enrolled",
        "assessment_published",
        "submission_recorded",
        "score_posted",
    ]
    assert m_events[0][1]["course_name"] == "Probability and Statistics"
    assert m_events[3][1]["score"] == 78.0


def test_csv_dead_letters_webhook_security_disconnect_and_capsule(isolated_env):
    lumen = isolated_env["lumen_client"]
    campus = isolated_env["campus_client"]
    db = SessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus)
    finally:
        db.close()

    aanya_h = {"Authorization": "Bearer tok_stu_aanya"}

    bad_sig = lumen.post(
        "/v1/webhooks/lms",
        content=b'{"event_type":"score_posted"}',
        headers={
            "X-LMS-Signature": "sha256=deadbeef",
            "X-LMS-Timestamp": str(int(time.time())),
            "X-LMS-Delivery-Id": "dlv_bad",
        },
    )
    assert bad_sig.status_code == 401

    old_ts = str(int(time.time()) - 900)
    payload = {"event_type": "score_posted", "student_id": "stu_aanya"}
    body_b, sig = sign_webhook_payload(payload, "test-lumen-secret-123", old_ts, "dlv_old")
    expired = lumen.post(
        "/v1/webhooks/lms",
        content=body_b,
        headers={"X-LMS-Signature": sig, "X-LMS-Timestamp": old_ts, "X-LMS-Delivery-Id": "dlv_old"},
    )
    assert expired.status_code == 401

    ev = isolated_env["campus_app"].state.store.record_score("stu_aanya", "CS301-A5", 66.0)
    now_ts = str(int(time.time()))
    dlv_id = f"dlv_{secrets.token_hex(6)}"
    b2, s2 = sign_webhook_payload(ev, "test-lumen-secret-123", now_ts, dlv_id)
    ok_wh = lumen.post(
        "/v1/webhooks/lms",
        content=b2,
        headers={"X-LMS-Signature": s2, "X-LMS-Timestamp": now_ts, "X-LMS-Delivery-Id": dlv_id},
    )
    assert ok_wh.status_code == 200
    replay_wh = lumen.post(
        "/v1/webhooks/lms",
        content=b2,
        headers={"X-LMS-Signature": s2, "X-LMS-Timestamp": now_ts, "X-LMS-Delivery-Id": dlv_id},
    )
    assert replay_wh.status_code == 409

    cap_res = lumen.post(
        "/v1/capsules",
        headers=aanya_h,
        json={
            "title": "Adviser Summary",
            "sections": ["what_changed_and_when", "upcoming_deadlines"],
            "expires_hours": 72,
            "view_limit": 2,
        },
    )
    assert cap_res.status_code == 200
    cap_data = cap_res.json()
    pub1 = lumen.get(f"/capsule/{cap_data['token']}")
    assert pub1.status_code == 200
    content = pub1.json()["content"]
    assert "what_changed_and_when" in content
    assert "upcoming_deadlines" in content
    assert "evidence_timeline" not in content
    assert "actions_and_trend" not in content

    logs = lumen.get(f"/v1/capsules/{cap_data['id']}/access-log", headers=aanya_h).json()
    assert len(logs["access_log"]) == 1

    pub2 = lumen.get(f"/capsule/{cap_data['token']}")
    assert pub2.status_code == 200
    pub3 = lumen.get(f"/capsule/{cap_data['token']}")
    assert pub3.status_code == 410

    del_cap = lumen.delete(f"/v1/capsules/{cap_data['id']}", headers=aanya_h)
    assert del_cap.status_code == 200

    csv_text = "\n".join(
        [
            "event_type,record_id,course_id,assessment_id,score,max_score,graded_at",
            "score_posted,r1,CS301,CS301-A5,999,100,2026-12-08T10:00:00Z",
            "score_posted,r2,CS301,CS301-A5,79,100,2026-12-08T10:05:00Z",
        ]
    )
    csv_res = lumen.post(
        "/v1/integrations/csv_upload/authorize",
        headers=aanya_h,
        json={"csv_text": csv_text, "display_name": "Grades CSV"},
    )
    assert csv_res.status_code == 200
    csv_id = csv_res.json()["integration"]["id"]

    dls = lumen.get(f"/v1/integrations/{csv_id}/dead-letters", headers=aanya_h).json()
    assert len(dls["dead_letters"]) == 1
    assert dls["dead_letters"][0]["failure_reason"] == "invalid_score_range"

    replay_res = lumen.post(f"/v1/integrations/{csv_id}/dead-letters/replay", headers=aanya_h).json()
    assert replay_res["fetched_count"] == 1
    assert replay_res["rejected_count"] == 1

    ints = lumen.get("/v1/integrations", headers=aanya_h).json()["integrations"]
    for item in ints:
        d = lumen.delete(f"/v1/integrations/{item['id']}", headers=aanya_h)
        assert d.status_code == 200

    db = SessionLocal()
    try:
        assert db.query(CanonicalEvent).filter(CanonicalEvent.student_id == "stu_aanya").count() == 0
        assert db.query(SignalObservation).filter(SignalObservation.student_id == "stu_aanya").count() == 0
    finally:
        db.close()
