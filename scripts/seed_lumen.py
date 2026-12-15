import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from apps.campus_lms.app import create_campus_lms_app
from backend.app.db import SessionLocal, init_db
from backend.app.wellbeing.db import WellbeingSessionLocal, init_wellbeing_db
from backend.app.wellbeing.seed import seed_wellbeing_data
from backend.app.integrations.sync_service import run_integration_sync
from backend.app.models import (
    ActionItem,
    CanonicalEvent,
    ContextCapsule,
    Course,
    DeadLetterEvent,
    Finding,
    IntegrationSource,
    QuestionResponse,
    SignalObservation,
    Student,
    SyncCursor,
    SyncRun,
    WebhookReceipt,
)

ALL_SCOPES = [
    "courses:read",
    "assessments:read",
    "submissions:read",
    "scores:read",
    "attendance:read",
    "activity:read",
    "support_requests:read",
]


def _clear_lumen_tables(db: Session) -> None:
    for model in (
        QuestionResponse,
        ActionItem,
        ContextCapsule,
        Finding,
        SignalObservation,
        DeadLetterEvent,
        SyncRun,
        SyncCursor,
        CanonicalEvent,
        Course,
        IntegrationSource,
        WebhookReceipt,
        Student,
    ):
        db.query(model).delete()
    db.commit()


def _oauth_connect_and_sync(
    db: Session,
    student: Student,
    client: httpx.Client,
    request_base: str,
    stored_base: str,
) -> None:
    auth_resp = client.post(
        f"{request_base}/oauth/authorize",
        data={
            "redirect_uri": "http://127.0.0.1:5173/integrations",
            "state": student.id,
            "student_id": student.id,
            "decision": "approve",
            "scopes": ALL_SCOPES,
        },
        follow_redirects=False,
    )
    location = auth_resp.headers["location"]
    parsed = urlparse(location)
    code = parse_qs(parsed.query)["code"][0]

    tok_resp = client.post(
        f"{request_base}/oauth/token",
        json={"code": code, "grant_type": "authorization_code"},
    )
    tok_resp.raise_for_status()
    tok_data = tok_resp.json()

    src = IntegrationSource(
        id=f"int_{student.id}_campus",
        student_id=student.id,
        provider="campus_lms",
        display_name="Campus LMS",
        base_url=request_base,
        access_token=tok_data["access_token"],
        scopes_json=json.dumps(tok_data["scopes"]),
        mapping_override_json="{}",
        status="connected",
    )
    db.add(src)
    db.flush()

    run_integration_sync(db, src, trigger_type="seed_sync", http_client=client)
    if stored_base != request_base:
        src.base_url = stored_base

    desk_src = IntegrationSource(
        id=f"int_{student.id}_desk",
        student_id=student.id,
        provider="support_desk",
        display_name="Student Services Desk",
        base_url=request_base,
        access_token=tok_data["access_token"],
        scopes_json=json.dumps(tok_data["scopes"]),
        mapping_override_json="{}",
        status="connected",
    )
    db.add(desk_src)
    desk_resp = client.get(f"{request_base}/api/v1/desk/requests", headers={"Authorization": f"Bearer {tok_data['access_token']}"})
    if desk_resp.status_code == 200 and desk_resp.json().get("items"):
        db.flush()
        run_integration_sync(db, desk_src, trigger_type="seed_sync", http_client=client)
        if stored_base != request_base:
            desk_src.base_url = stored_base
            db.commit()
    else:
        if stored_base != request_base:
            desk_src.base_url = stored_base
        db.commit()


def seed_through_campus_lms(
    db: Session,
    campus_url: str | None = None,
    campus_client: httpx.Client | None = None,
    skip_console_reset: bool = False,
) -> list[dict[str, Any]]:
    if db.query(Student).first() is not None:
        _clear_lumen_tables(db)
    base_url = (campus_url or os.environ.get("CAMPUS_LMS_URL", "http://127.0.0.1:8002")).rstrip("/")

    own_client = False
    client = campus_client
    effective_base = base_url

    if client is None:
        try:
            probe = httpx.get(f"{base_url}/health", timeout=0.6)
            if probe.status_code == 200:
                client = httpx.Client(timeout=10.0)
                own_client = True
        except Exception:
            client = None

    if client is None:
        lms_app = create_campus_lms_app()
        client = TestClient(lms_app)
        effective_base = "http://testserver"
        own_client = True
    elif not skip_console_reset:
        client.post(
            f"{effective_base}/console/reset",
            headers={"Accept": "application/json", "Authorization": "Bearer tok_admin_lumen"},
        )

    seeded: list[dict[str, Any]] = []
    try:
        students_resp = client.get(f"{effective_base}/api/v1/students")
        students_resp.raise_for_status()
        for item in students_resp.json()["items"]:
            sid = item["id"]
            token = f"tok_{sid}"
            student = Student(
                id=sid,
                name=item["name"],
                email=item["email"],
                active_token=token,
            )
            db.add(student)
            db.flush()
            _oauth_connect_and_sync(db, student, client, request_base=effective_base, stored_base=base_url)
            seeded.append({"id": sid, "name": item["name"], "email": item["email"], "token": token})
    finally:
        if own_client and client is not None:
            client.close()

    return seeded


def write_demo_accounts_doc(
    students: list[dict[str, Any]],
    staff_rows: list[dict[str, Any]],
    demo_password: str,
) -> Path:
    doc_path = ROOT_DIR / "DEMO_ACCOUNTS.md"
    lines = [
        "# LUMEN & Campus Portal Demo Accounts",
        "",
        "This file is generated by `make seed` and `make reset`, and is gitignored.",
        "",
        f"Shared demo password for all accounts: `{demo_password}`",
        "",
        "## Student Accounts (LUMEN Student App Only)",
        "",
        "| Name | Email | Student ID |",
        "| --- | --- | --- |",
    ]
    for s in students:
        lines.append(f"| {s['name']} | `{s['email']}` | `{s['id']}` |")
    lines.extend(
        [
            "",
            "## Campus Staff & Faculty Accounts (Campus Portal Only)",
            "",
            "| Name | Email | Role | Department |",
            "| --- | --- | --- | --- |",
        ]
    )
    for st in staff_rows:
        lines.append(
            f"| {st['name']} | `{st['email']}` | `{st['role']}` | {st.get('department') or '-'} |"
        )
    doc_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return doc_path


def main() -> int:
    from apps.campus_lms.store import CampusLmsStore
    from backend.app.env_config import get_demo_password

    init_db()
    init_wellbeing_db()
    db = SessionLocal()
    wb_db = WellbeingSessionLocal()
    try:
        seeded = seed_through_campus_lms(db)
        wb_results = seed_wellbeing_data(wb_db, academic_db=db)
        campus_store = CampusLmsStore()
        staff_rows = [a for a in campus_store.get_campus_accounts() if a["role"] != "student"]
        doc_path = write_demo_accounts_doc(seeded, staff_rows, get_demo_password())
        print(f"Seeded {len(seeded)} student(s) through Campus LMS OAuth and REST sync.")
        for s in seeded:
            f = db.query(Finding).filter(Finding.student_id == s["id"], Finding.finding_key == "PRIMARY").first()
            state = f.state if f else "NONE"
            pat = f.primary_pattern if f else None
            print(f"  - {s['id']} ({s['name']}): state={state}, primary={pat}")
        print(f"Seeded {len(wb_results)} wellbeing profile(s) into wellbeing.db.")
        for w in wb_results:
            print(
                f"  - {w['student_id']}: state={w['state']}, patterns={w['patterns']}, trend={w['trend_status']}, context_link={w['context_link']}"
            )
        print(f"Wrote demo account reference to {doc_path.name}.")
    finally:
        wb_db.close()
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
