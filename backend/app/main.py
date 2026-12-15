import asyncio
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.config_loader import list_all_mappings, load_engine_config, load_mapping_config, load_questions_config
from backend.app.db import get_db, init_db
from backend.app.env_config import (
    get_campus_lms_url,
    get_campus_public_url,
    get_cors_origins,
    get_frontend_url,
    get_inprocess_campus_client,
    get_session_ttl_hours,
    is_cookie_secure,
)
from backend.app.engine.capsule import build_capsule_snapshot, create_context_capsule, read_shared_capsule
from backend.app.engine.pipeline import recompute_student_pipeline
from backend.app.engine.recommendations import compute_current_deviation
from backend.app.engine.runway import compute_recovery_runway
from backend.app.engine.signals import rebuild_student_signals
from backend.app.integrations.adapters import CsvAdapter
from backend.app.integrations.sync_service import (
    disconnect_integration,
    ingest_events,
    replay_dead_letters,
    run_integration_sync,
)
from backend.app.integrations.webhook import handle_lms_webhook
from backend.app.models import (
    ActionItem,
    CapsuleAccessLog,
    ContextCapsule,
    DeadLetterEvent,
    Finding,
    IntegrationSource,
    QuestionResponse,
    Student,
    SyncRun,
)
from backend.app.schemas import (
    AnswerQuestionRequest,
    AuthorizeIntegrationRequest,
    CreateCapsuleRequest,
    DemoPersonaRequest,
    PatchActionRequest,
    PreviewCapsuleRequest,
)
from backend.app.serializers import (
    build_academic_health_payload,
    build_action_plan_payload,
    build_home_payload,
    build_progress_payload,
    serialize_finding,
    serialize_integration,
)
from backend.app.sse import broker
from backend.app.wellbeing.config import load_policy_matrix_config
from backend.app.wellbeing.db import WellbeingSessionLocal, get_wellbeing_db, init_wellbeing_db
from backend.app.wellbeing.models import WellbeingAccount
from backend.app.wellbeing.policy import (
    authenticate_account,
    create_auth_session,
    resolve_cookie_session,
    revoke_auth_session,
)
from backend.app.wellbeing.router import wellbeing_router
from backend.app.wellbeing.seed import seed_wellbeing_data


class StudentLoginRequest(BaseModel):
    email: str
    password: str


def _set_student_cookies(response: Response, session_id: str, csrf_token: str) -> None:
    max_age = get_session_ttl_hours() * 3600
    secure = is_cookie_secure()
    cfg = load_policy_matrix_config()
    cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
    response.set_cookie(
        key=cookie_name,
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key="lumen_csrf",
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=secure,
        max_age=max_age,
        path="/",
    )


def _clear_student_cookies(response: Response) -> None:
    cfg = load_policy_matrix_config()
    cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
    response.delete_cookie(key=cookie_name, path="/")
    response.delete_cookie(key="lumen_csrf", path="/")


def require_student(
    request: Request,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
    wb_db: Session = Depends(get_wellbeing_db),
) -> Student:
    cfg = load_policy_matrix_config()
    cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
    csrf_header_name = str((cfg.get("auth") or {}).get("csrf_header", "X-CSRF-Token"))

    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        acc = wb_db.query(WellbeingAccount).filter(WellbeingAccount.active_token == raw_token).first()
        if acc and acc.role != "student":
            raise HTTPException(status_code=403, detail=f"role_not_authorized:{acc.role}")
        student = db.query(Student).filter(Student.active_token == raw_token).first()
        if not student:
            raise HTTPException(status_code=401, detail="invalid_student_token")
        return student

    sess_cookie = request.cookies.get(cookie_name)
    if sess_cookie:
        csrf_val = request.headers.get(csrf_header_name)
        acc, _ = resolve_cookie_session(wb_db, sess_cookie, request.method, csrf_val, enforce_csrf=True)
        if acc.role != "student":
            raise HTTPException(status_code=403, detail=f"role_not_authorized:{acc.role}")
        student = db.query(Student).filter(Student.id == acc.id).first()
        if not student:
            raise HTTPException(status_code=401, detail="student_record_missing")
        return student

    if token:
        raw_token = token.strip()
        acc = wb_db.query(WellbeingAccount).filter(WellbeingAccount.active_token == raw_token).first()
        if acc and acc.role != "student":
            raise HTTPException(status_code=403, detail=f"role_not_authorized:{acc.role}")
        student = db.query(Student).filter(Student.active_token == raw_token).first()
        if not student:
            raise HTTPException(status_code=401, detail="invalid_student_token")
        return student

    raise HTTPException(status_code=401, detail="missing_student_authentication")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        init_wellbeing_db()
        yield

    app = FastAPI(title="LUMEN Student Academic Support API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(wellbeing_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/auth/login")
    def student_login(
        payload: StudentLoginRequest,
        response: Response,
        db: Session = Depends(get_db),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> dict[str, Any]:
        acc = authenticate_account(wb_db, payload.email, payload.password, allowed_roles={"student"})
        sess = create_auth_session(wb_db, acc)
        _set_student_cookies(response, sess.id, sess.csrf_token)
        student = db.query(Student).filter(Student.id == acc.id).first()
        return {
            "authenticated": True,
            "role": acc.role,
            "student": {
                "id": acc.id,
                "name": student.name if student else acc.name,
                "email": acc.email,
            },
            "csrf_token": sess.csrf_token,
            "expires_at": sess.expires_at.isoformat(),
        }

    @app.post("/v1/auth/logout")
    def student_logout(
        request: Request,
        response: Response,
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> dict[str, bool]:
        cfg = load_policy_matrix_config()
        cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
        sess_cookie = request.cookies.get(cookie_name)
        if sess_cookie:
            csrf_val = request.headers.get(str((cfg.get("auth") or {}).get("csrf_header", "X-CSRF-Token")))
            resolve_cookie_session(wb_db, sess_cookie, request.method, csrf_val, enforce_csrf=True)
            revoke_auth_session(wb_db, sess_cookie)
        _clear_student_cookies(response)
        return {"logged_out": True}

    @app.get("/v1/auth/session")
    def student_session_status(
        request: Request,
        response: Response,
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> dict[str, Any]:
        cfg = load_policy_matrix_config()
        cookie_name = str((cfg.get("auth") or {}).get("cookie_name_lumen", "lumen_session"))
        sess_cookie = request.cookies.get(cookie_name)
        if sess_cookie:
            try:
                acc, sess = resolve_cookie_session(wb_db, sess_cookie, "GET", None, enforce_csrf=False)
            except HTTPException as exc:
                if exc.status_code == 401:
                    _clear_student_cookies(response)
                    return {
                        "authenticated": False,
                        "role": None,
                        "student": None,
                        "csrf_token": "",
                        "expires_at": None,
                    }
                raise
            if acc.role != "student":
                raise HTTPException(status_code=403, detail="role_not_permitted_for_portal")
            student = db.query(Student).filter(Student.id == acc.id).first()
            return {
                "authenticated": True,
                "role": acc.role,
                "student": {"id": acc.id, "name": student.name if student else acc.name, "email": acc.email},
                "csrf_token": sess.csrf_token,
                "expires_at": sess.expires_at.isoformat(),
            }
        if authorization and authorization.lower().startswith("bearer "):
            raw_token = authorization.split(" ", 1)[1].strip()
            acc = wb_db.query(WellbeingAccount).filter(WellbeingAccount.active_token == raw_token).first()
            if acc and acc.role != "student":
                raise HTTPException(status_code=403, detail="role_not_permitted_for_portal")
            student = db.query(Student).filter(Student.active_token == raw_token).first()
            if not student:
                raise HTTPException(status_code=401, detail="invalid_student_token")
            return {
                "authenticated": True,
                "role": "student",
                "student": {"id": student.id, "name": student.name, "email": student.email},
                "csrf_token": "",
                "expires_at": None,
            }
        return {
            "authenticated": False,
            "role": None,
            "student": None,
            "csrf_token": "",
            "expires_at": None,
        }

    @app.get("/v1/home")
    def get_home(student: Student = Depends(require_student), db: Session = Depends(get_db)) -> dict[str, Any]:
        return build_home_payload(db, student)

    @app.get("/v1/academic-health")
    def get_academic_health(
        student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        return build_academic_health_payload(db, student)

    @app.get("/v1/action-plan")
    def get_action_plan(student: Student = Depends(require_student), db: Session = Depends(get_db)) -> dict[str, Any]:
        return build_action_plan_payload(db, student)

    @app.get("/v1/progress")
    def get_progress(
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> dict[str, Any]:
        from backend.app.wellbeing.service import build_checkin_calendar

        payload = build_progress_payload(db, student)
        payload["checkin_calendar"] = build_checkin_calendar(wb_db, student.id)
        return payload

    @app.get("/v1/findings/{finding_id}")
    def get_finding(
        finding_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        finding = (
            db.query(Finding)
            .filter(Finding.id == finding_id, Finding.student_id == student.id)
            .first()
        )
        if not finding:
            raise HTTPException(status_code=404, detail="finding_not_found")
        return serialize_finding(db, student.id, finding) or {}

    @app.post("/v1/findings/{finding_id}/answers")
    def post_finding_answer(
        finding_id: str,
        payload: AnswerQuestionRequest,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        finding = (
            db.query(Finding)
            .filter(Finding.id == finding_id, Finding.student_id == student.id)
            .first()
        )
        if not finding:
            raise HTTPException(status_code=404, detail="finding_not_found")

        cfg = load_engine_config()
        cooldown_days = int(cfg["investigation"]["cooldown_days"])
        cutoff = datetime.now(timezone.utc) - timedelta(days=cooldown_days)
        recent = (
            db.query(QuestionResponse)
            .filter(QuestionResponse.finding_id == finding.id)
            .order_by(QuestionResponse.answered_at.desc())
            .first()
        )
        if recent:
            ans_dt = recent.answered_at
            if ans_dt.tzinfo is None:
                ans_dt = ans_dt.replace(tzinfo=timezone.utc)
            if ans_dt >= cutoff:
                raise HTTPException(status_code=429, detail="question_cooldown_active")

        questions = load_questions_config()
        q_obj = next((q for q in questions if q["id"] == payload.question_id), None)
        if not q_obj or payload.selected_option not in q_obj["options"]:
            raise HTTPException(status_code=400, detail="invalid_question_or_option")

        adjustments = q_obj["options"][payload.selected_option].get("adjustments", {})
        db.add(
            QuestionResponse(
                id=f"qr_{secrets.token_hex(6)}",
                finding_id=finding.id,
                student_id=student.id,
                question_id=payload.question_id,
                selected_option=payload.selected_option,
                adjustments_json=json.dumps(adjustments),
                answered_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

        result = recompute_student_pipeline(db, student.id)
        broker.publish(student.id, "finding_updated", {"student_id": student.id, "finding_id": finding.id})
        broker.publish(student.id, "action_updated", {"student_id": student.id})
        return serialize_finding(db, student.id, result["finding"]) or {}

    @app.get("/v1/findings/{finding_id}/runway")
    def get_runway(
        finding_id: str,
        target: float | None = Query(default=None),
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        finding = (
            db.query(Finding)
            .filter(Finding.id == finding_id, Finding.student_id == student.id)
            .first()
        )
        if not finding:
            raise HTTPException(status_code=404, detail="finding_not_found")
        return compute_recovery_runway(db, student.id, finding, target_pct=target)

    @app.patch("/v1/actions/{action_id}")
    def patch_action(
        action_id: str,
        payload: PatchActionRequest,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        action = (
            db.query(ActionItem)
            .filter(ActionItem.id == action_id, ActionItem.student_id == student.id)
            .first()
        )
        if not action:
            raise HTTPException(status_code=404, detail="action_not_found")
        if payload.status not in ("done", "dismissed"):
            raise HTTPException(status_code=400, detail="invalid_action_status")

        now = datetime.now(timezone.utc)
        cfg = load_engine_config()
        if payload.status == "done":
            series_map = rebuild_student_signals(db, student.id)
            targets = json.loads(action.target_signals_json or "[]")
            action.baseline_dev = compute_current_deviation(series_map, action.course_id, targets)
            action.status = "done"
            action.completed_at = now
            action.recovery_status = "PENDING"
            action.recovery_label = "Waiting for 2 more observation(s) since you completed this."
        else:
            suppress_days = int(cfg["recommendation"]["dismiss_suppress_days"])
            action.status = "dismissed"
            action.dismissed_until = now + timedelta(days=suppress_days)

        action.updated_at = now
        db.commit()
        recompute_student_pipeline(db, student.id)
        broker.publish(student.id, "action_updated", {"student_id": student.id, "action_id": action.id})
        return {"id": action.id, "status": action.status, "recovery_status": action.recovery_status}

    @app.get("/v1/integrations")
    def list_integrations(student: Student = Depends(require_student), db: Session = Depends(get_db)) -> dict[str, Any]:
        sources = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.student_id == student.id)
            .order_by(IntegrationSource.created_at.desc())
            .all()
        )
        return {
            "integrations": [serialize_integration(db, s) for s in sources],
            "mappings": list_all_mappings(),
            "campus_lms_url": get_campus_public_url(),
        }

    @app.post("/v1/integrations/{provider}/authorize")
    def authorize_integration(
        provider: str,
        payload: AuthorizeIntegrationRequest,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        mapping_cfg = load_mapping_config(provider)
        if provider in ("campus_lms", "support_desk"):
            default_scopes = ["support_requests:read"] if provider == "support_desk" else payload.scopes
            if not payload.code and not payload.access_token:
                redirect_uri = payload.base_url or f"{get_frontend_url()}/integrations"
                params = urlencode(
                    {
                        "redirect_uri": redirect_uri,
                        "state": student.id,
                        "scope": " ".join(default_scopes),
                        "student_id": student.id,
                    }
                )
                return {
                    "step": "redirect_required",
                    "authorize_url": f"{get_campus_public_url()}/oauth/authorize?{params}",
                    "mapping_preview": mapping_cfg,
                }
            token_val = payload.access_token
            granted_scopes = default_scopes
            if payload.code:
                inproc = get_inprocess_campus_client()
                if inproc is not None:
                    resp = inproc.post("/oauth/token", json={"code": payload.code, "grant_type": "authorization_code"})
                else:
                    with httpx.Client(timeout=10.0) as client:
                        resp = client.post(
                            f"{get_campus_lms_url()}/oauth/token",
                            json={"code": payload.code, "grant_type": "authorization_code"},
                        )
                if resp.status_code >= 400:
                    raise HTTPException(status_code=400, detail="oauth_code_exchange_rejected")
                tok_data = resp.json()
                token_val = tok_data["access_token"]
                granted_scopes = tok_data.get("scopes", default_scopes)
            src = IntegrationSource(
                id=f"int_{secrets.token_hex(6)}",
                student_id=student.id,
                provider=provider,
                display_name=payload.display_name or mapping_cfg["display_name"],
                base_url=get_campus_lms_url(),
                access_token=token_val or "",
                scopes_json=json.dumps(granted_scopes),
                mapping_override_json=json.dumps(payload.mapping_override or {}),
                status="connected",
            )
            db.add(src)
            db.commit()
            return {"step": "connected", "integration": serialize_integration(db, src), "mapping_preview": mapping_cfg}

        if provider in ("canvas_rest", "moodle_ws"):
            if not payload.base_url or not payload.access_token:
                raise HTTPException(status_code=400, detail="base_url_and_token_required")
            src = IntegrationSource(
                id=f"int_{secrets.token_hex(6)}",
                student_id=student.id,
                provider=provider,
                display_name=payload.display_name or mapping_cfg["display_name"],
                base_url=payload.base_url.rstrip("/"),
                access_token=payload.access_token,
                scopes_json=json.dumps(payload.scopes),
                mapping_override_json=json.dumps(payload.mapping_override or {}),
                status="connected",
            )
            db.add(src)
            db.commit()
            return {"step": "connected", "integration": serialize_integration(db, src), "mapping_preview": mapping_cfg}

        if provider == "csv_upload":
            src = IntegrationSource(
                id=f"int_{secrets.token_hex(6)}",
                student_id=student.id,
                provider="csv_upload",
                display_name=payload.display_name or "CSV Export Import",
                base_url="local://csv",
                access_token="csv",
                scopes_json=json.dumps(payload.scopes),
                mapping_override_json=json.dumps(payload.mapping_override or {}),
                status="connected",
            )
            db.add(src)
            db.commit()
            if payload.csv_text:
                adapter = CsvAdapter(csv_text=payload.csv_text)
                events, _ = adapter.fetch_events(payload.scopes, {}, mapping_cfg, payload.mapping_override)
                run = ingest_events(db, src, events, trigger_type="csv_upload")
                return {
                    "step": "synced",
                    "integration": serialize_integration(db, src),
                    "run_id": run.id,
                    "mapping_preview": mapping_cfg,
                }
            return {"step": "connected", "integration": serialize_integration(db, src), "mapping_preview": mapping_cfg}

        raise HTTPException(status_code=400, detail="unsupported_provider")

    @app.post("/v1/integrations/{integration_id}/sync")
    def trigger_sync(
        integration_id: str,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        src = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.id == integration_id, IntegrationSource.student_id == student.id)
            .first()
        )
        if not src:
            raise HTTPException(status_code=404, detail="integration_not_found")
        run = run_integration_sync(db, src, trigger_type="manual")
        return {
            "run_id": run.id,
            "status": run.status,
            "fetched_count": run.fetched_count,
            "accepted_count": run.accepted_count,
            "duplicate_count": run.duplicate_count,
            "rejected_count": run.rejected_count,
            "error_detail": run.error_detail,
        }

    @app.get("/v1/integrations/{integration_id}/runs")
    def get_runs(
        integration_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        src = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.id == integration_id, IntegrationSource.student_id == student.id)
            .first()
        )
        if not src:
            raise HTTPException(status_code=404, detail="integration_not_found")
        runs = (
            db.query(SyncRun)
            .filter(SyncRun.integration_id == src.id)
            .order_by(SyncRun.started_at.desc())
            .all()
        )
        return {
            "runs": [
                {
                    "id": r.id,
                    "trigger_type": r.trigger_type,
                    "status": r.status,
                    "fetched_count": r.fetched_count,
                    "accepted_count": r.accepted_count,
                    "duplicate_count": r.duplicate_count,
                    "rejected_count": r.rejected_count,
                    "error_detail": r.error_detail,
                    "started_at": r.started_at.isoformat(),
                    "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                }
                for r in runs
            ]
        }

    @app.get("/v1/integrations/{integration_id}/dead-letters")
    def get_dead_letters(
        integration_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        src = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.id == integration_id, IntegrationSource.student_id == student.id)
            .first()
        )
        if not src:
            raise HTTPException(status_code=404, detail="integration_not_found")
        items = (
            db.query(DeadLetterEvent)
            .filter(DeadLetterEvent.integration_id == src.id)
            .order_by(DeadLetterEvent.created_at.desc())
            .all()
        )
        return {
            "dead_letters": [
                {
                    "id": d.id,
                    "event_type": d.event_type,
                    "failure_reason": d.failure_reason,
                    "replayed": d.replayed,
                    "created_at": d.created_at.isoformat(),
                    "payload": json.loads(d.payload_json),
                }
                for d in items
            ]
        }

    @app.post("/v1/integrations/{integration_id}/dead-letters/replay")
    def post_replay_dead_letters(
        integration_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        src = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.id == integration_id, IntegrationSource.student_id == student.id)
            .first()
        )
        if not src:
            raise HTTPException(status_code=404, detail="integration_not_found")
        run = replay_dead_letters(db, src)
        return {
            "run_id": run.id,
            "fetched_count": run.fetched_count,
            "accepted_count": run.accepted_count,
            "duplicate_count": run.duplicate_count,
            "rejected_count": run.rejected_count,
        }

    @app.delete("/v1/integrations/{integration_id}")
    def delete_integration(
        integration_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        src = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.id == integration_id, IntegrationSource.student_id == student.id)
            .first()
        )
        if not src:
            raise HTTPException(status_code=404, detail="integration_not_found")
        disconnect_integration(db, src)
        return {"deleted": True, "integration_id": integration_id}

    @app.post("/v1/webhooks/lms")
    async def receive_lms_webhook(
        request: Request,
        x_lms_signature: str | None = Header(default=None),
        x_lms_timestamp: str | None = Header(default=None),
        x_lms_delivery_id: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        body_bytes = await request.body()
        return handle_lms_webhook(db, body_bytes, x_lms_signature, x_lms_timestamp, x_lms_delivery_id)

    @app.post("/v1/capsules/preview")
    def preview_capsule(
        payload: PreviewCapsuleRequest,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        return build_capsule_snapshot(db, student.id, payload.sections)

    @app.post("/v1/capsules")
    def post_capsule(
        payload: CreateCapsuleRequest,
        student: Student = Depends(require_student),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            cap = create_context_capsule(
                db,
                student_id=student.id,
                title=payload.title,
                sections=payload.sections,
                expires_hours=payload.expires_hours,
                view_limit=payload.view_limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "id": cap.id,
            "token": cap.token,
            "title": cap.title,
            "sections": json.loads(cap.sections_json),
            "expires_at": cap.expires_at.isoformat(),
            "view_limit": cap.view_limit,
            "share_path": f"/capsule/{cap.token}",
        }

    @app.get("/v1/capsules")
    def get_capsules(student: Student = Depends(require_student), db: Session = Depends(get_db)) -> dict[str, Any]:
        caps = (
            db.query(ContextCapsule)
            .filter(ContextCapsule.student_id == student.id)
            .order_by(ContextCapsule.created_at.desc())
            .all()
        )
        return {
            "capsules": [
                {
                    "id": c.id,
                    "token": c.token,
                    "title": c.title,
                    "sections": json.loads(c.sections_json),
                    "expires_at": c.expires_at.isoformat(),
                    "view_limit": c.view_limit,
                    "view_count": c.view_count,
                    "revoked": c.revoked,
                    "created_at": c.created_at.isoformat(),
                }
                for c in caps
            ]
        }

    @app.delete("/v1/capsules/{capsule_id}")
    def revoke_capsule(
        capsule_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        cap = (
            db.query(ContextCapsule)
            .filter(ContextCapsule.id == capsule_id, ContextCapsule.student_id == student.id)
            .first()
        )
        if not cap:
            raise HTTPException(status_code=404, detail="capsule_not_found")
        cap.revoked = True
        db.commit()
        return {"revoked": True, "id": cap.id}

    @app.get("/v1/capsules/{capsule_id}/access-log")
    def get_capsule_access_log(
        capsule_id: str, student: Student = Depends(require_student), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        cap = (
            db.query(ContextCapsule)
            .filter(ContextCapsule.id == capsule_id, ContextCapsule.student_id == student.id)
            .first()
        )
        if not cap:
            raise HTTPException(status_code=404, detail="capsule_not_found")
        logs = (
            db.query(CapsuleAccessLog)
            .filter(CapsuleAccessLog.capsule_id == cap.id)
            .order_by(CapsuleAccessLog.accessed_at.desc())
            .all()
        )
        return {
            "access_log": [
                {
                    "id": lg.id,
                    "accessed_at": lg.accessed_at.isoformat(),
                    "viewer_context": lg.viewer_context,
                    "sections_shared": json.loads(lg.sections_shared_json),
                }
                for lg in logs
            ]
        }

    @app.get("/capsule/{token}")
    def read_public_capsule(token: str, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
        ua = request.headers.get("user-agent", "browser")[:80]
        client_host = request.client.host if request.client else "unknown"
        viewer_context = f"public-link:{client_host}:{ua}"
        cap, err = read_shared_capsule(db, token, viewer_context)
        if err or not cap:
            code = 404 if err == "capsule_not_found" else 410
            raise HTTPException(status_code=code, detail=err or "unavailable")
        return {
            "title": cap.title,
            "expires_at": cap.expires_at.isoformat(),
            "view_count": cap.view_count,
            "view_limit": cap.view_limit,
            "content": json.loads(cap.snapshot_json),
        }

    @app.get("/v1/stream")
    async def stream_events(request: Request, student: Student = Depends(require_student)) -> StreamingResponse:
        queue = broker.subscribe(student.id)

        async def event_generator():
            try:
                yield f"event: connected\ndata: {json.dumps({'student_id': student.id})}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield msg
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                broker.unsubscribe(student.id, queue)

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    @app.get("/v1/demo/personas")
    def list_demo_personas(db: Session = Depends(get_db)) -> dict[str, Any]:
        students = db.query(Student).order_by(Student.id.asc()).all()
        findings = {
            f.student_id: f
            for f in db.query(Finding).filter(Finding.finding_key == "PRIMARY").all()
        }
        items = []
        for s in students:
            f = findings.get(s.id)
            items.append(
                {
                    "id": s.id,
                    "name": s.name,
                    "email": s.email,
                    "token": s.active_token,
                    "state": f.state if f else "NO_SOURCE",
                    "primary_pattern": f.primary_pattern if f else None,
                }
            )
        current_week: int | None = None
        try:
            inproc = get_inprocess_campus_client()
            if inproc is not None:
                h = inproc.get("/health")
            else:
                with httpx.Client(timeout=1.0) as client:
                    h = client.get(f"{get_campus_lms_url()}/health")
            if h.status_code == 200:
                current_week = h.json().get("current_week")
        except Exception:
            current_week = None
        return {
            "personas": items,
            "campus_lms_console": f"{get_campus_public_url()}/console",
            "current_week": current_week,
        }

    @app.post("/v1/demo/persona")
    def switch_demo_persona(
        payload: DemoPersonaRequest,
        response: Response,
        db: Session = Depends(get_db),
        wb_db: Session = Depends(get_wellbeing_db),
    ) -> dict[str, Any]:
        student = db.query(Student).filter(Student.id == payload.student_id).first()
        if not student:
            raise HTTPException(status_code=404, detail="persona_not_found")
        csrf_token = ""
        acc = wb_db.query(WellbeingAccount).filter(WellbeingAccount.id == student.id).first()
        if acc:
            sess = create_auth_session(wb_db, acc)
            _set_student_cookies(response, sess.id, sess.csrf_token)
            csrf_token = sess.csrf_token
        return {
            "student": {"id": student.id, "name": student.name, "email": student.email},
            "token": student.active_token,
            "csrf_token": csrf_token,
        }

    @app.post("/v1/demo/advance")
    def advance_demo_clock(db: Session = Depends(get_db)) -> dict[str, Any]:
        clock_data: dict[str, Any] = {}
        in_process_client = get_inprocess_campus_client()
        if in_process_client is not None:
            resp = in_process_client.post(
                "/console/clock",
                headers={"Accept": "application/json", "Authorization": "Bearer tok_admin_lumen"},
            )
            resp.raise_for_status()
            clock_data = resp.json()
        else:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    f"{get_campus_lms_url()}/console/clock",
                    headers={"Accept": "application/json", "Authorization": "Bearer tok_admin_lumen"},
                )
                resp.raise_for_status()
                clock_data = resp.json()
        sources = (
            db.query(IntegrationSource)
            .filter(IntegrationSource.provider == "campus_lms", IntegrationSource.status == "connected")
            .all()
        )
        for src in sources:
            run_integration_sync(db, src, trigger_type="clock_advance", http_client=in_process_client)
        return {"current_week": clock_data.get("current_week"), "emitted": clock_data.get("emitted")}

    @app.post("/v1/demo/reset")
    def reset_demo_environment(db: Session = Depends(get_db)) -> dict[str, Any]:
        from scripts.seed_lumen import seed_through_campus_lms

        inproc = get_inprocess_campus_client()
        if inproc is not None:
            resp = inproc.post(
                "/console/reset",
                headers={"Accept": "application/json", "Authorization": "Bearer tok_admin_lumen"},
            )
            resp.raise_for_status()
            seeded = seed_through_campus_lms(db, campus_client=inproc, skip_console_reset=True)
        else:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    f"{get_campus_lms_url()}/console/reset",
                    headers={"Accept": "application/json", "Authorization": "Bearer tok_admin_lumen"},
                )
                resp.raise_for_status()
            seeded = seed_through_campus_lms(db, campus_url=get_campus_lms_url())
        wb_db = WellbeingSessionLocal()
        try:
            seed_wellbeing_data(wb_db, academic_db=db)
        finally:
            wb_db.close()
        return {"status": "reset", "students_seeded": len(seeded)}

    return app


app = create_app()
