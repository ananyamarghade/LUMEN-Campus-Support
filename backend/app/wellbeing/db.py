import os
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


def get_wellbeing_database_url() -> str:
    env_url = os.environ.get("LUMEN_WELLBEING_DB_URL")
    if env_url:
        return env_url
    db_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "wellbeing.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path.as_posix()}"


class WellbeingBase(DeclarativeBase):
    pass


def build_wellbeing_engine(database_url: str | None = None):
    url = database_url or get_wellbeing_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


_wb_engine = build_wellbeing_engine()
WellbeingSessionLocal = sessionmaker(bind=_wb_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_wellbeing_engine():
    return _wb_engine


def configure_wellbeing_database(database_url: str) -> None:
    global _wb_engine
    if _wb_engine is not None:
        _wb_engine.dispose()
    _wb_engine = build_wellbeing_engine(database_url)
    WellbeingSessionLocal.configure(bind=_wb_engine)
    WellbeingBase.metadata.create_all(bind=_wb_engine)


def init_wellbeing_db() -> None:
    WellbeingBase.metadata.create_all(bind=_wb_engine)


def get_wellbeing_db() -> Generator[Session, None, None]:
    db = WellbeingSessionLocal()
    try:
        yield db
    finally:
        db.close()
