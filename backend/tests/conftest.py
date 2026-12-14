import os
from pathlib import Path

from cryptography.fernet import Fernet
import pytest
from fastapi.testclient import TestClient

from apps.campus_lms.app import create_campus_lms_app
from backend.app.db import configure_database, get_engine
from backend.app.wellbeing.db import configure_wellbeing_database, get_wellbeing_engine


@pytest.fixture()
def isolated_env(tmp_path: Path):
    lumen_db = tmp_path / "lumen_test.db"
    wb_db = tmp_path / "wellbeing_test.db"
    campus_db = tmp_path / "campus_test.db"
    os.environ["LUMEN_WEBHOOK_SECRET"] = "test-lumen-secret-123"
    os.environ["CAMPUS_LMS_DB_PATH"] = str(campus_db)
    os.environ["LUMEN_WELLBEING_FERNET_KEY"] = Fernet.generate_key().decode("utf-8")
    configure_database(f"sqlite:///{lumen_db.as_posix()}")
    configure_wellbeing_database(f"sqlite:///{wb_db.as_posix()}")

    campus_app = create_campus_lms_app(db_path=campus_db)
    from backend.app.main import create_app

    lumen_app = create_app()
    yield {
        "campus_app": campus_app,
        "lumen_app": lumen_app,
        "campus_client": TestClient(campus_app),
        "lumen_client": TestClient(lumen_app),
        "wb_db_path": wb_db,
    }
    get_wellbeing_engine().dispose()
    get_engine().dispose()
