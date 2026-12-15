import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from backend.app import config_loader
from backend.app.wellbeing.security import hash_password
from backend.app.db import SessionLocal
from backend.app.engine.pipeline import recompute_student_pipeline
from backend.app.integrations.sync_service import ingest_events
from backend.app.models import IntegrationSource, Student
from backend.app.wellbeing import config as wb_config
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.models import SupportRequest, WellbeingAccount
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms


def _register_student(lumen, sid: str, name: str, email: str) -> dict[str, str]:
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        db.add(
            Student(
                id=sid,
                name=name,
                email=email,
                active_token=f"tok_{sid}",
            )
        )
        wb_db.add(
            WellbeingAccount(
                id=sid,
                email=email.lower(),
                name=name,
                role="student",
                department=None,
                password_hash=hash_password("second-dataset-pass"),
                active_token=f"tok_{sid}",
            )
        )
        db.commit()
        wb_db.commit()
    finally:
        wb_db.close()
        db.close()
    headers = {"Authorization": f"Bearer tok_{sid}"}
    for scope in ("checkins", "support_request_sharing", "capsule_sharing"):
        lumen.post(f"/v1/wellbeing/consents/{scope}/grant", headers=headers)
    return headers


def test_empty_db_functional_states_and_grievance_cell(isolated_env):
    lumen = isolated_env["lumen_client"]
    headers = _register_student(lumen, "stu_empty", "Riya Sen", "riya.sen@campus.edu")

    for path in (
        "/v1/home",
        "/v1/academic-health",
        "/v1/action-plan",
        "/v1/progress",
        "/v1/wellbeing/home",
        "/v1/integrations",
    ):
        resp = lumen.get(path, headers=headers)
        assert resp.status_code == 200, f"Empty DB failed on {path}: {resp.text}"

    home = lumen.get("/v1/home", headers=headers).json()
    assert home["important_change"]["state"] in ("NO_SOURCE", "INSUFFICIENT_EVIDENCE")
    assert len(home["important_change"]["summary"]) > 10

    helplines = lumen.get("/v1/wellbeing/helplines", headers=headers).json()
    assert any("grievance" in h["name"].lower() for h in helplines["helplines"])
    desks = lumen.get("/v1/config/ui", headers=headers).json()["desks"]
    assert all("grievance" not in d["department"].lower() for d in desks)


def test_config_only_desk_threshold_and_template_changes(isolated_env, monkeypatch, tmp_path):
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seed_through_campus_lms(db, campus_url="http://testserver", campus_client=isolated_env["campus_client"])
        seed_wellbeing_data(wb_db, academic_db=db)
    finally:
        wb_db.close()
        db.close()

    orig_cfg = Path(__file__).resolve().parent.parent / "config"
    alt_cfg = tmp_path / "alt_config"
    shutil.copytree(orig_cfg, alt_cfg)

    desks_data = yaml.safe_load((alt_cfg / "desks.yaml").read_text(encoding="utf-8"))
    desks_data["desks"].append(
        {
            "id": "peer_study_desk",
            "department": "Peer Study Desk",
            "name": "Peer Study Workshop Desk",
            "category": "study_group",
            "location": "Learning Annex 2",
            "hours": "Mon-Fri 09:00-17:00",
            "days": [0, 1, 2, 3, 4],
            "open_time": "09:00",
            "close_time": "17:00",
            "purpose": "Structured study tables and partner review sessions.",
            "categories": [{"key": "study_group", "label": "Study group support"}],
            "help_topics": ["academic_help"],
            "tags": ["study"],
            "counselling_only_if_asked": False,
        }
    )
    (alt_cfg / "desks.yaml").write_text(yaml.safe_dump(desks_data, sort_keys=False), encoding="utf-8")

    eng_data = yaml.safe_load((alt_cfg / "engine.yaml").read_text(encoding="utf-8"))
    eng_data["cusum"]["h"] = 18.0
    (alt_cfg / "engine.yaml").write_text(yaml.safe_dump(eng_data, sort_keys=False), encoding="utf-8")

    tpl_data = yaml.safe_load((alt_cfg / "templates.yaml").read_text(encoding="utf-8"))
    tpl_data["student_messages"]["healthy_recent_submissions"] = "Config swapped steady band message ({recent_n})."
    (alt_cfg / "templates.yaml").write_text(yaml.safe_dump(tpl_data, sort_keys=False), encoding="utf-8")

    monkeypatch.setattr(config_loader, "CONFIG_DIR", alt_cfg)
    monkeypatch.setattr(wb_config, "CONFIG_DIR", alt_cfg)
    config_loader._FILE_CACHE.clear()
    wb_config._WB_FILE_CACHE.clear()

    lumen = isolated_env["lumen_client"]
    headers = {"Authorization": "Bearer tok_stu_arjun"}

    ui_cfg = lumen.get("/v1/config/ui", headers=headers).json()
    assert any(d["department"] == "Peer Study Desk" for d in ui_cfg["desks"])
    directory = lumen.get("/v1/wellbeing/directory", headers=headers).json()
    assert any(d["department"] == "Peer Study Desk" for d in directory["desks"])

    mgr_ins = lumen.get(
        "/v1/staff/manager-insights",
        headers={"Authorization": "Bearer tok_staff_manager"},
    ).json()
    assert any(d["department"] == "Peer Study Desk" for d in mgr_ins["all_desks_status"])

    campus = isolated_env["campus_client"]
    campus.post(
        "/login",
        json={"email": "services.manager@campus.edu", "password": "lumen-demo-pass-2026"},
    )
    desk_html = campus.get("/desk").text
    assert "Peer Study Desk" in desk_html

    db = SessionLocal()
    try:
        recompute_student_pipeline(db, "stu_rohan")
    finally:
        db.close()

    rohan_home = lumen.get("/v1/home", headers={"Authorization": "Bearer tok_stu_rohan"}).json()
    assert rohan_home["important_change"]["state"] == "HEALTHY"
    assert "Config swapped steady band message (6)." in rohan_home["important_change"]["headline"]

    config_loader._FILE_CACHE.clear()
    wb_config._WB_FILE_CACHE.clear()


def test_second_dataset_fresh_campus_no_seed_leakage(isolated_env):
    lumen = isolated_env["lumen_client"]
    zoya_h = _register_student(lumen, "stu_zoya", "Zoya Bedi", "zoya.bedi@campus.edu")

    start_dt = datetime(2025, 3, 3, 9, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        src = IntegrationSource(
            id="src_zoya_csv",
            student_id="stu_zoya",
            provider="campus_lms",
            display_name="Spring Campus Feed",
            base_url="http://spring-campus",
            access_token="tok_src_zoya",
            scopes_json="[]",
            mapping_override_json="{}",
            status="connected",
        )
        db.add(src)
        db.commit()

        events = [
            (
                "course_enrolled",
                {
                    "student_id": "stu_zoya",
                    "course_id": "BIO105",
                    "course_code": "BIO105",
                    "course_name": "Cell Biology",
                    "instructor": "Prof. Harish Kulkarni",
                    "enrolled_at": "2025-02-20T09:00:00Z",
                },
            )
        ]
        scores = [88.0, 86.0, 87.0, 62.0, 59.0]
        for idx, sc in enumerate(scores):
            wk_dt = start_dt + timedelta(days=idx * 7)
            due_dt = wk_dt + timedelta(days=2)
            aid = f"BIO105-T{idx + 1}"
            events.append(
                (
                    "assessment_published",
                    {
                        "assessment_id": aid,
                        "course_id": "BIO105",
                        "title": f"Lab Module {idx + 1}",
                        "weight_pct": 15.0,
                        "max_score": 100.0,
                        "published_at": wk_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "due_at": due_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "topic_tags": [f"bio_unit_{idx + 1}"],
                    },
                )
            )
            events.append(
                (
                    "submission_recorded",
                    {
                        "submission_id": f"sub_{aid}",
                        "student_id": "stu_zoya",
                        "course_id": "BIO105",
                        "assessment_id": aid,
                        "submitted_at": (due_dt - timedelta(hours=16)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )
            )
            events.append(
                (
                    "score_posted",
                    {
                        "submission_id": f"sub_{aid}",
                        "student_id": "stu_zoya",
                        "course_id": "BIO105",
                        "assessment_id": aid,
                        "score": sc,
                        "max_score": 100.0,
                        "graded_at": (due_dt + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )
            )
            events.append(
                (
                    "activity_recorded",
                    {
                        "student_id": "stu_zoya",
                        "course_id": "BIO105",
                        "week_index": idx + 1,
                        "week_start": wk_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "event_count": 18,
                    },
                )
            )
            events.append(
                (
                    "attendance_recorded",
                    {
                        "student_id": "stu_zoya",
                        "course_id": "BIO105",
                        "session_id": f"ses_z_{idx + 1}",
                        "session_at": (wk_dt + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "status": "present",
                    },
                )
            )
        ingest_events(db, src, events, trigger_type="second_dataset")
        recompute_student_pipeline(db, "stu_zoya")
    finally:
        db.close()

    for wk, stress, conn in ((0, 2, 4), (7, 2, 4), (14, 3, 4), (21, 5, 2), (28, 5, 1)):
        if wk == 14:
            continue
        r = lumen.post(
            "/v1/wellbeing/checkins",
            headers=zoya_h,
            json={
                "week_start": (start_dt + timedelta(days=wk)).date().isoformat(),
                "stress": stress,
                "connection": conn,
                "help_topic": "career_help",
                "wants_support": False,
                "note": "",
            },
        )
        assert r.status_code == 200

    req_res = lumen.post(
        "/v1/wellbeing/requests/batch",
        headers=zoya_h,
        json={
            "departments": ["Career Mentor"],
            "attach_capsule": False,
            "capsule_sections": [],
            "detail": "Internship portfolio check",
        },
    )
    assert req_res.status_code == 200

    forbidden_seed_names = ("Aanya", "Rohan", "Meera", "Priya", "Sneha", "Arjun", "Rahul", "Karan", "Divya", "CS301")
    for path in ("/v1/home", "/v1/academic-health", "/v1/action-plan", "/v1/progress", "/v1/wellbeing/home"):
        payload = lumen.get(path, headers=zoya_h).json()
        blob = json.dumps(payload)
        for seed_name in forbidden_seed_names:
            assert seed_name not in blob, f"Seed leakage '{seed_name}' found in {path}"

    home = lumen.get("/v1/home", headers=zoya_h).json()
    assert home["student"]["name"] == "Zoya Bedi"
    ah = lumen.get("/v1/academic-health", headers=zoya_h).json()
    assert ah["courses"][0]["name"] == "Cell Biology"
    assert ah["finding"] is not None
    assert ah["finding"]["primary_pattern"] == "P1"

    wb_home = lumen.get("/v1/wellbeing/home", headers=zoya_h).json()
    stress_chart = next(c for c in wb_home["glance_charts"] if c["metric"] == "stress")
    assert any(pt["value"] is None for pt in stress_chart["points"])


def test_demo_clock_month_ahead_and_missing_week_gap(isolated_env):
    lumen = isolated_env["lumen_client"]
    h = _register_student(lumen, "stu_clock", "Maya Seth", "maya.seth@campus.edu")

    base_monday = datetime(2025, 4, 7, 9, 0, tzinfo=timezone.utc)
    for offset in (0, 7, 21):
        resp = lumen.post(
            "/v1/wellbeing/checkins",
            headers=h,
            json={
                "week_start": (base_monday + timedelta(days=offset)).date().isoformat(),
                "stress": 2,
                "connection": 4,
                "note": "",
            },
        )
        assert resp.status_code == 200

    wb = lumen.get("/v1/wellbeing/home", headers=h).json()
    stress_pts = next(c for c in wb["glance_charts"] if c["metric"] == "stress")["points"]
    assert len(stress_pts) == 4
    assert stress_pts[2]["value"] is None

    req = lumen.post(
        "/v1/wellbeing/requests",
        headers=h,
        json={"department": "Financial Aid", "category": "financial_aid", "detail": "Fee deadline option"},
    ).json()

    wb_db = WellbeingSessionLocal()
    try:
        row = wb_db.query(SupportRequest).filter(SupportRequest.id == req["id"]).first()
        row.created_at = datetime.now(timezone.utc) - timedelta(days=31)
        row.updated_at = row.created_at
        wb_db.commit()
    finally:
        wb_db.close()

    reqs_after = lumen.get("/v1/wellbeing/requests", headers=h).json()["requests"]
    updated_req = next(r for r in reqs_after if r["id"] == req["id"])
    assert updated_req["days_open"] >= 30
    lumen.post(
        "/v1/wellbeing/checkins",
        headers=h,
        json={
            "week_start": (base_monday + timedelta(days=28)).date().isoformat(),
            "stress": 2,
            "connection": 4,
            "note": "",
        },
    )
    wb_after = lumen.get("/v1/wellbeing/home", headers=h).json()
    assert wb_after["what_we_noticed"] is not None
    assert "W3" in wb_after["what_we_noticed"]["patterns"]
