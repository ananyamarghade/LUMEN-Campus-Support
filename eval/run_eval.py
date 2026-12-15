import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import os
from apps.campus_lms.app import create_campus_lms_app, sign_webhook_payload
from backend.app.db import SessionLocal, configure_database, get_engine
from backend.app.env_config import get_webhook_secret
from backend.app.main import create_app
from backend.app.wellbeing.db import configure_wellbeing_database, get_wellbeing_engine
from scripts.seed_lumen import seed_through_campus_lms
import time


def run_evaluation() -> int:
    os.environ.setdefault("LUMEN_WEBHOOK_SECRET", get_webhook_secret())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        configure_database(f"sqlite:///{(tmp_path / 'eval_lumen.db').as_posix()}")
        configure_wellbeing_database(f"sqlite:///{(tmp_path / 'eval_wb.db').as_posix()}")
        campus_app = create_campus_lms_app(db_path=tmp_path / "eval_campus.db")
        campus_client = TestClient(campus_app)
        lumen_app = create_app()
        lumen_client = TestClient(lumen_app)

        db = SessionLocal()
        try:
            seed_through_campus_lms(db, campus_url="http://testserver", campus_client=campus_client)
        finally:
            db.close()

        checks: list[dict[str, str]] = []

        def assert_case(name: str, student_id: str, expected_state: str, expected_primary: str | None) -> None:
            resp = lumen_client.get("/v1/home", headers={"Authorization": f"Bearer tok_{student_id}"})
            data = resp.json()["important_change"]
            assert data["state"] == expected_state, f"{name}: got state {data['state']} expected {expected_state}"
            assert data["primary_pattern"] == expected_primary, (
                f"{name}: got primary {data['primary_pattern']} expected {expected_primary}"
            )
            checks.append({"case": name, "state": data["state"], "primary": str(data["primary_pattern"])})

        assert_case("aanya_at_seed", "stu_aanya", "HEALTHY", None)
        assert_case("rohan_at_seed", "stu_rohan", "COMPOUND", "P2")
        assert_case("meera_at_seed", "stu_meera", "AMBIGUOUS", "P1")
        assert_case("tara_at_seed", "stu_tara", "INCIDENT", None)
        assert_case("neil_at_seed", "stu_neil", "INSUFFICIENT_EVIDENCE", None)
        assert_case("isha_at_seed", "stu_isha", "HEALTHY", None)
        assert_case("kabir_at_seed", "stu_kabir", "HEALTHY", None)

        ev = campus_app.state.store.record_score("stu_aanya", "CS301-A5", 66.0)
        ts = str(int(time.time()))
        body_b, sig = sign_webhook_payload(ev, get_webhook_secret(), ts, "dlv_eval_aanya")
        wh = lumen_client.post(
            "/v1/webhooks/lms",
            content=body_b,
            headers={"X-LMS-Signature": sig, "X-LMS-Timestamp": ts, "X-LMS-Delivery-Id": "dlv_eval_aanya"},
        )
        assert wh.status_code == 200
        assert_case("aanya_after_5th_score", "stu_aanya", "CLEAR", "P1")

        meera_home = lumen_client.get("/v1/home", headers={"Authorization": "Bearer tok_stu_meera"}).json()
        q = meera_home["open_question"]
        assert q is not None
        ans = lumen_client.post(
            f"/v1/findings/{q['finding_id']}/answers",
            headers={"Authorization": "Bearer tok_stu_meera"},
            json={"question_id": q["question_id"], "selected_option": "yes"},
        )
        assert ans.status_code == 200
        assert ans.json()["state"] == "CLEAR"
        checks.append({"case": "meera_after_question", "state": ans.json()["state"], "primary": ans.json()["primary_pattern"]})

        from eval.independent_eval import run_all_and_write_report

        independent_summary = run_all_and_write_report()
        print(
            json.dumps(
                {
                    "eval_passed": True,
                    "checks": checks,
                    "academic_independent_accuracy": independent_summary["academic"]["accuracy"],
                    "wellbeing_students": independent_summary["wellbeing"]["total_students"],
                    "steady_false_finding_rate": independent_summary["wellbeing"]["steady_false_finding_rate"],
                    "spike_false_finding_rate": independent_summary["wellbeing"]["spike_false_finding_rate"],
                    "report_path": independent_summary["report_path"],
                },
                indent=2,
            )
        )
        get_wellbeing_engine().dispose()
        get_engine().dispose()
        return 0


if __name__ == "__main__":
    raise SystemExit(run_evaluation())
