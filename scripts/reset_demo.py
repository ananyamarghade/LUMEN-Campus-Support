import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db import Base, SessionLocal, get_engine, init_db
from backend.app.wellbeing.db import (
    WellbeingBase,
    WellbeingSessionLocal,
    get_wellbeing_engine,
    init_wellbeing_db,
)
from backend.app.wellbeing.models import (
    AuthSession,
    CheckIn,
    ConsentRecord,
    FollowUp,
    LoginAttempt,
    OfficerReview,
    SupportRequest,
    SupportRequestEvent,
    UrgentRequest,
    WellbeingAccount,
    WellbeingAuditLog,
    WellbeingEvidence,
    WellbeingFinding,
)
from backend.app.env_config import get_demo_password
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms, write_demo_accounts_doc


def _remove_sqlite_files(data_dir: Path, stem: str) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = data_dir / f"{stem}{suffix}"
        if p.exists():
            try:
                p.unlink()
            except PermissionError:
                pass


def _wipe_wellbeing_tables() -> None:
    init_wellbeing_db()
    wb_db = WellbeingSessionLocal()
    try:
        for model in (
            AuthSession,
            LoginAttempt,
            OfficerReview,
            UrgentRequest,
            WellbeingAuditLog,
            FollowUp,
            SupportRequestEvent,
            SupportRequest,
            WellbeingEvidence,
            WellbeingFinding,
            CheckIn,
            ConsentRecord,
            WellbeingAccount,
        ):
            wb_db.query(model).delete()
        wb_db.commit()
    finally:
        wb_db.close()


def reset_all_demo_data() -> float:
    t0 = time.perf_counter()
    data_dir = ROOT_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    get_engine().dispose()
    get_wellbeing_engine().dispose()

    unlinked_all = True
    for db_name in ("campus_lms.db", "lumen.db", "wellbeing.db"):
        _remove_sqlite_files(data_dir, db_name)
        if (data_dir / db_name).exists():
            unlinked_all = False

    init_db()
    init_wellbeing_db()
    if not unlinked_all:
        _wipe_wellbeing_tables()

    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        from apps.campus_lms.app import create_campus_lms_app
        from fastapi.testclient import TestClient

        lms_app = create_campus_lms_app()
        lms_client = TestClient(lms_app)
        seeded = seed_through_campus_lms(db, campus_client=lms_client, skip_console_reset=True)
        wb_seeded = seed_wellbeing_data(wb_db, academic_db=db)
        staff_rows = [a for a in lms_app.state.store.get_campus_accounts() if a["role"] != "student"]
        write_demo_accounts_doc(seeded, staff_rows, get_demo_password())
    finally:
        wb_db.close()
        db.close()

    elapsed = time.perf_counter() - t0
    print(
        f"Reset and re-seeded {len(seeded)} academic student(s) and {len(wb_seeded)} wellbeing profile(s) in {elapsed:.2f}s."
    )
    return elapsed


if __name__ == "__main__":
    duration = reset_all_demo_data()
    raise SystemExit(0 if duration < 10.0 else 1)
