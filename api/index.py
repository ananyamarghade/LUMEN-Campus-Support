import os
import sys
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("COOKIE_SECURE", "true" if os.environ.get("VERCEL") else "false")

from fastapi.testclient import TestClient

from apps.campus_lms.app import create_campus_lms_app, set_inprocess_lumen_client
from backend.app.db import SessionLocal, init_db
from backend.app.env_config import set_inprocess_campus_client
from backend.app.main import app as _lumen_app
from backend.app.models import Student
from backend.app.wellbeing.db import WellbeingSessionLocal, init_wellbeing_db
from backend.app.wellbeing.models import WellbeingAccount
from backend.app.wellbeing.seed import seed_wellbeing_data
from scripts.seed_lumen import seed_through_campus_lms

_campus_app = create_campus_lms_app()
_campus_client = TestClient(_campus_app)
_lumen_client = TestClient(_lumen_app)
_campus_app.state.lumen_client = _lumen_client
set_inprocess_lumen_client(_lumen_client)
set_inprocess_campus_client(_campus_client)

_SEED_LOCK = threading.Lock()


def _ensure_serverless_seed() -> None:
    with _SEED_LOCK:
        init_db()
        init_wellbeing_db()
        db = SessionLocal()
        wb_db = WellbeingSessionLocal()
        try:
            needs_academic = db.query(Student.id).first() is None
            needs_wellbeing = wb_db.query(WellbeingAccount.id).first() is None
            if needs_academic:
                seeded = seed_through_campus_lms(
                    db,
                    campus_client=_campus_client,
                    skip_console_reset=True,
                )
                if seeded:
                    seed_wellbeing_data(wb_db, academic_db=db)
            elif needs_wellbeing:
                seed_wellbeing_data(wb_db, academic_db=db)
        finally:
            wb_db.close()
            db.close()


@_lumen_app.middleware("http")
async def _ensure_seed_on_request(request, call_next):
    wb_db = WellbeingSessionLocal()
    try:
        has_wb = wb_db.query(WellbeingAccount.id).first() is not None
    finally:
        wb_db.close()
    if not has_wb:
        _ensure_serverless_seed()
    return await call_next(request)


_ensure_serverless_seed()
_lumen_app.mount("/", _campus_app)
app = _lumen_app
