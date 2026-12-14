import secrets
import time
from pathlib import Path

import pytest

from apps.campus_lms.app import sign_webhook_payload
from backend.app.db import SessionLocal
from backend.app.wellbeing.config import load_helplines_config
from backend.app.wellbeing.db import WellbeingSessionLocal
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.check_ui_strings import main as run_ui_string_scan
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


def test_different_primary_actions_for_aanya_rohan_and_priya(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]

    ev = isolated_env["campus_app"].state.store.record_score("stu_aanya", "CS301-A5", 66.0)
    ts = str(int(time.time()))
    dlv = f"dlv_{secrets.token_hex(6)}"
    b, sig = sign_webhook_payload(ev, "test-lumen-secret-123", ts, dlv)
    assert (
        lumen.post(
            "/v1/webhooks/lms",
            content=b,
            headers={"X-LMS-Signature": sig, "X-LMS-Timestamp": ts, "X-LMS-Delivery-Id": dlv},
        ).status_code
        == 200
    )

    aanya_plan = lumen.get("/v1/action-plan", headers={"Authorization": "Bearer tok_stu_aanya"}).json()
    rohan_plan = lumen.get("/v1/action-plan", headers={"Authorization": "Bearer tok_stu_rohan"}).json()
    priya_plan = lumen.get("/v1/action-plan", headers={"Authorization": "Bearer tok_stu_priya"}).json()

    aanya_primary = aanya_plan["primary_action"]
    rohan_primary = rohan_plan["primary_action"]
    priya_primary = priya_plan["primary_action"]

    assert aanya_primary["action_code"] == "ACT_P1_CONCEPT_REVIEW"
    assert rohan_primary["action_code"] == "ACT_P2_DEADLINE_SEQUENCE"
    assert priya_primary["action_code"] == "ACT_W3_FOLLOWUP_DESK"
    assert priya_primary["title"] == "Your request has been open 9 days: follow up with Counselling"
    assert len({aanya_primary["action_code"], rohan_primary["action_code"], priya_primary["action_code"]}) == 3


def test_priya_capsule_only_ticked_sections_and_wellbeing_off_by_default(isolated_env):
    _seed(isolated_env)
    lumen = isolated_env["lumen_client"]
    priya_h = {"Authorization": "Bearer tok_stu_priya"}

    ui_cfg = lumen.get("/v1/config/ui", headers=priya_h).json()
    wb_sec = next(s for s in ui_cfg["capsule_sections"] if s["key"] == "wellbeing_trend")
    assert wb_sec["label"] == "Check-in trend statements only (off by default)"
    assert wb_sec["default_checked"] is False

    cap_default = lumen.post(
        "/v1/capsules",
        headers=priya_h,
        json={"title": "Priya Adviser Note", "sections": ["what_changed_and_when"], "expires_hours": 72},
    ).json()
    pub = lumen.get(f"/capsule/{cap_default['token']}").json()["content"]
    assert "what_changed_and_when" in pub
    assert "wellbeing_trend" not in pub
    assert "evidence_timeline" not in pub
    assert "upcoming_deadlines" not in pub


def test_helplines_loader_fails_loudly_on_empty_file_and_ui_scan_passes(tmp_path: Path):
    empty_file = tmp_path / "empty_helplines.yaml"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="helplines_config_empty"):
        load_helplines_config(path=empty_file)

    no_entries_file = tmp_path / "no_entries.yaml"
    no_entries_file.write_text("notice: test\nhelplines: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="helplines_config_empty"):
        load_helplines_config(path=no_entries_file)

    assert run_ui_string_scan() == 0
