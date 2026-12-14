import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Form, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from apps.campus_lms.seed_data import DESK_DEPARTMENTS
from apps.campus_lms.store import CampusLmsStore

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

SCOPE_DESCRIPTIONS = {
    "courses:read": "Read enrolled courses and instructor names",
    "assessments:read": "Read assessment schedules, weights, and topic tags",
    "submissions:read": "Read submission timestamps",
    "scores:read": "Read posted assessment scores",
    "attendance:read": "Read session attendance records",
    "activity:read": "Read weekly course activity counts",
    "support_requests:read": "Read Student Services desk request queue and status updates",
}


def get_webhook_secret() -> str:
    return os.environ.get("LUMEN_WEBHOOK_SECRET", "lumen-campus-webhook-secret-2026")


def get_webhook_url() -> str:
    return os.environ.get("LUMEN_WEBHOOK_URL", "http://127.0.0.1:8000/v1/webhooks/lms")


def sign_webhook_payload(payload: dict[str, Any], secret: str, timestamp: str, delivery_id: str) -> tuple[bytes, str]:
    body_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signed_content = f"{timestamp}.{delivery_id}.".encode("utf-8") + body_bytes
    digest = hmac.new(secret.encode("utf-8"), signed_content, hashlib.sha256).hexdigest()
    return body_bytes, f"sha256={digest}"


def emit_webhook(
    store: CampusLmsStore,
    payload: dict[str, Any],
    force: bool = False,
    existing_delivery_id: str | None = None,
) -> dict[str, Any]:
    target_url = get_webhook_url()
    secret = get_webhook_secret()
    delivery_id = existing_delivery_id or f"dlv_{secrets.token_hex(12)}"
    payload_str = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    if store.is_webhook_paused() and not force:
        store.log_webhook_delivery(
            delivery_id,
            payload.get("event_type", "unknown"),
            target_url,
            None,
            "paused",
            payload_json=payload_str,
        )
        return {"delivery_id": delivery_id, "status_code": None, "detail": "paused"}

    timestamp = str(int(time.time()))
    body_bytes, signature = sign_webhook_payload(payload, secret, timestamp, delivery_id)
    headers = {
        "Content-Type": "application/json",
        "X-LMS-Signature": signature,
        "X-LMS-Timestamp": timestamp,
        "X-LMS-Delivery-Id": delivery_id,
    }
    status_code: int | None = None
    detail = "delivered"
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(target_url, content=body_bytes, headers=headers)
            status_code = resp.status_code
            detail = resp.text[:200] if resp.status_code >= 400 else "delivered"
    except Exception as exc:
        detail = str(exc)[:200]
    store.log_webhook_delivery(
        delivery_id,
        payload.get("event_type", "unknown"),
        target_url,
        status_code,
        detail,
        payload_json=payload_str,
    )
    return {"delivery_id": delivery_id, "status_code": status_code, "detail": detail}


class TokenExchangeRequest(BaseModel):
    code: str | None = None
    grant_type: str = "authorization_code"
    student_id: str | None = None
    scopes: list[str] | None = None


class RevokeRequest(BaseModel):
    token: str


class ScorePayload(BaseModel):
    student_id: str
    assessment_id: str
    score: float


class SubmissionPayload(BaseModel):
    student_id: str
    assessment_id: str
    submitted_at: str | None = None


class AttendancePayload(BaseModel):
    student_id: str
    course_id: str
    session_id: str
    status: str


class DeskAssignPayload(BaseModel):
    assignee: str


class DeskStatusPayload(BaseModel):
    status: str
    detail: str = ""


class DeskRedirectPayload(BaseModel):
    department: str
    detail: str = ""


class DeskFollowupPayload(BaseModel):
    detail: str = ""


def create_campus_lms_app(db_path: Path | None = None) -> FastAPI:
    app = FastAPI(title="Campus LMS Demo Server", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    store = CampusLmsStore(db_path=db_path)
    app.state.store = store

    def require_bearer(authorization: str | None, scope: str) -> dict[str, Any]:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="missing_bearer_token")
        token = authorization.split(" ", 1)[1].strip()
        info = store.validate_token(token, required_scope=scope)
        if not info:
            raise HTTPException(status_code=403, detail="invalid_or_insufficient_scope")
        return info

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "current_week": store.get_current_week()}

    @app.get("/oauth/authorize", response_class=HTMLResponse)
    def oauth_authorize_page(
        request: Request,
        redirect_uri: str = Query(default="http://127.0.0.1:5173/integrations"),
        state: str = Query(default=""),
        scope: str = Query(default="courses:read assessments:read submissions:read scores:read attendance:read activity:read"),
        student_id: str = Query(default="stu_aanya"),
    ) -> HTMLResponse:
        requested = [s.strip() for s in scope.split() if s.strip() in SCOPE_DESCRIPTIONS]
        if not requested:
            requested = list(SCOPE_DESCRIPTIONS.keys())
        scopes_list = [{"name": s, "description": SCOPE_DESCRIPTIONS[s]} for s in requested]
        return templates.TemplateResponse(
            request=request,
            name="consent.html",
            context={
                "redirect_uri": redirect_uri,
                "state": state,
                "scopes": scopes_list,
                "students": store.get_students(),
                "selected_student_id": student_id,
            },
        )

    @app.post("/oauth/authorize")
    def oauth_authorize_submit(
        redirect_uri: str = Form(...),
        state: str = Form(default=""),
        student_id: str = Form(...),
        decision: str = Form(default="approve"),
        scopes: list[str] = Form(default=[]),
    ) -> RedirectResponse:
        if decision != "approve":
            sep = "&" if "?" in redirect_uri else "?"
            params = urlencode({"error": "access_denied", "state": state})
            return RedirectResponse(url=f"{redirect_uri}{sep}{params}", status_code=302)
        valid_scopes = [s for s in scopes if s in SCOPE_DESCRIPTIONS]
        code = store.create_auth_code(student_id, valid_scopes, redirect_uri, state)
        sep = "&" if "?" in redirect_uri else "?"
        params = urlencode({"code": code, "state": state, "student_id": student_id})
        return RedirectResponse(url=f"{redirect_uri}{sep}{params}", status_code=302)

    @app.post("/oauth/token")
    def oauth_token(payload: TokenExchangeRequest) -> dict[str, Any]:
        if payload.code:
            token_data = store.exchange_code(payload.code)
            if not token_data:
                raise HTTPException(status_code=400, detail="invalid_authorization_code")
            return token_data
        raise HTTPException(status_code=400, detail="authorization_code_required")

    @app.post("/oauth/revoke")
    def oauth_revoke(payload: RevokeRequest) -> dict[str, Any]:
        revoked = store.revoke_token(payload.token)
        return {"revoked": revoked}

    @app.get("/api/v1/students")
    def list_students() -> dict[str, Any]:
        return {"items": store.get_students()}

    @app.get("/api/v1/courses")
    def list_courses(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        info = require_bearer(authorization, "courses:read")
        return {"items": store.list_student_courses(info["student_id"])}

    @app.get("/api/v1/courses/{course_id}/assignments")
    def list_assignments(course_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        require_bearer(authorization, "assessments:read")
        return {"items": store.list_course_assignments(course_id)}

    @app.get("/api/v1/submissions")
    def list_submissions(
        since: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        info = require_bearer(authorization, "submissions:read")
        res = store.list_submissions(info["student_id"], since=since, page=page, page_size=page_size)
        if "scores:read" not in info["scopes"]:
            for item in res["items"]:
                item["score"] = None
                item["graded_at"] = None
        return res

    @app.get("/api/v1/attendance")
    def list_attendance(
        since: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=200),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        info = require_bearer(authorization, "attendance:read")
        return store.list_attendance(info["student_id"], since=since, page=page, page_size=page_size)

    @app.get("/api/v1/activity/weekly")
    def list_activity(
        since: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        info = require_bearer(authorization, "activity:read")
        return store.list_weekly_activity(info["student_id"], since=since)

    @app.get("/api/v1/desk/requests")
    def list_desk_requests_api(
        since: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        info = require_bearer(authorization, "support_requests:read")
        return store.list_desk_requests(
            student_id=info["student_id"], since=since, page=page, page_size=page_size
        )

    @app.get("/desk", response_class=HTMLResponse)
    def desk_page(
        request: Request,
        role: str = Query(default="counsellor"),
        msg: str = Query(default=""),
    ) -> HTMLResponse:
        reqs = store.list_desk_requests(page=1, page_size=50)["items"]
        return templates.TemplateResponse(
            request=request,
            name="desk.html",
            context={
                "requests": reqs,
                "departments": DESK_DEPARTMENTS,
                "role": role,
                "deliveries": store.list_webhook_deliveries(),
                "webhook_paused": store.is_webhook_paused(),
                "message": msg,
            },
        )

    @app.get("/desk/insights", response_class=HTMLResponse)
    def desk_insights_page(request: Request) -> HTMLResponse:
        insights = store.get_desk_manager_insights(min_cell_size=5)
        return templates.TemplateResponse(
            request=request,
            name="desk_insights.html",
            context={"insights": insights},
        )

    @app.post("/desk/followup")
    def desk_followup_form(request_id: str = Form(...), detail: str = Form(default="Follow-up reviewed")) -> RedirectResponse:
        ev = store.record_desk_followup(request_id, detail)
        dlv = emit_webhook(store, ev)
        msg = f"Handled follow-up for {request_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/assign")
    def desk_assign_form(request_id: str = Form(...), assignee: str = Form(...)) -> RedirectResponse:
        ev = store.assign_desk_request(request_id, assignee)
        dlv = emit_webhook(store, ev)
        msg = f"Assigned {request_id} to {assignee} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/status")
    def desk_status_form(request_id: str = Form(...), status: str = Form(...)) -> RedirectResponse:
        ev = store.update_desk_request_status(request_id, status)
        dlv = emit_webhook(store, ev)
        msg = f"Updated {request_id} to {status} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/redirect")
    def desk_redirect_form(request_id: str = Form(...), department: str = Form(...)) -> RedirectResponse:
        ev = store.redirect_desk_request(request_id, department)
        dlv = emit_webhook(store, ev)
        msg = f"Redirected {request_id} to {department} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/api/requests/{request_id}/assign")
    def desk_api_assign(request_id: str, payload: DeskAssignPayload) -> dict[str, Any]:
        ev = store.assign_desk_request(request_id, payload.assignee)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/status")
    def desk_api_status(request_id: str, payload: DeskStatusPayload) -> dict[str, Any]:
        ev = store.update_desk_request_status(request_id, payload.status, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/redirect")
    def desk_api_redirect(request_id: str, payload: DeskRedirectPayload) -> dict[str, Any]:
        ev = store.redirect_desk_request(request_id, payload.department, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/followup")
    def desk_api_followup(request_id: str, payload: DeskFollowupPayload) -> dict[str, Any]:
        ev = store.record_desk_followup(request_id, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.get("/console", response_class=HTMLResponse)
    def console_page(request: Request, msg: str = Query(default="")) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="console.html",
            context={
                "students": store.get_students(),
                "courses": store.get_courses(),
                "assessments": store.get_all_assessments(),
                "current_week": store.get_current_week(),
                "webhook_paused": store.is_webhook_paused(),
                "deliveries": store.list_webhook_deliveries(),
                "message": msg,
            },
        )

    @app.post("/console/deliveries/pause")
    def console_pause_deliveries() -> RedirectResponse:
        store.set_webhook_paused(True)
        return RedirectResponse(url="/console?msg=Webhook+delivery+paused", status_code=303)

    @app.post("/console/deliveries/resume")
    def console_resume_deliveries() -> RedirectResponse:
        store.set_webhook_paused(False)
        return RedirectResponse(url="/console?msg=Webhook+delivery+resumed", status_code=303)

    @app.post("/console/deliveries/{delivery_id}/retry")
    def console_retry_delivery(delivery_id: str) -> RedirectResponse:
        dlv_row = store.get_webhook_delivery(delivery_id)
        if not dlv_row:
            return RedirectResponse(url="/console?msg=Delivery+not+found", status_code=303)
        payload = json.loads(dlv_row.get("payload_json") or "{}")
        res = emit_webhook(store, payload, force=True, existing_delivery_id=f"dlv_{secrets.token_hex(8)}")
        msg = f"Retried {delivery_id}: {res['status_code'] or res['detail']}"
        return RedirectResponse(
            url=f"/console?{urlencode({'msg': msg})}",
            status_code=303,
        )

    @app.post("/console/score")
    def console_score(
        student_id: str = Form(...),
        assessment_id: str = Form(...),
        score: float = Form(...),
    ) -> RedirectResponse:
        ev = store.record_score(student_id, assessment_id, score)
        dlv = emit_webhook(store, ev)
        msg = f"Posted score {score} for {student_id} on {assessment_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/submission")
    def console_submission(
        student_id: str = Form(...),
        assessment_id: str = Form(...),
        submitted_at: str = Form(default=""),
    ) -> RedirectResponse:
        ev = store.record_submission(student_id, assessment_id, submitted_at.strip() or None)
        dlv = emit_webhook(store, ev)
        msg = f"Recorded submission for {student_id} on {assessment_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/attendance")
    def console_attendance(
        student_id: str = Form(...),
        course_id: str = Form(...),
        session_id: str = Form(...),
        status: str = Form(...),
    ) -> RedirectResponse:
        ev = store.record_attendance(student_id, course_id, session_id, status)
        dlv = emit_webhook(store, ev)
        msg = f"Recorded attendance ({status}) for {student_id} in {course_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/clock")
    def console_clock_advance(request: Request) -> Any:
        new_week, payloads = store.advance_week()
        deliveries = [emit_webhook(store, p) for p in payloads]
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"current_week": new_week, "emitted": len(payloads), "deliveries": deliveries})
        msg = f"Advanced simulated clock to week {new_week} and emitted {len(payloads)} pending event(s)."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/reset")
    def console_reset(request: Request) -> Any:
        store.reset_and_seed()
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"status": "reset", "current_week": store.get_current_week()})
        return RedirectResponse(url="/console?msg=Campus+seed+restored", status_code=303)

    @app.post("/console/api/score")
    def console_api_score(payload: ScorePayload) -> dict[str, Any]:
        ev = store.record_score(payload.student_id, payload.assessment_id, payload.score)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/console/api/submission")
    def console_api_submission(payload: SubmissionPayload) -> dict[str, Any]:
        ev = store.record_submission(payload.student_id, payload.assessment_id, payload.submitted_at)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/console/api/attendance")
    def console_api_attendance(payload: AttendancePayload) -> dict[str, Any]:
        ev = store.record_attendance(payload.student_id, payload.course_id, payload.session_id, payload.status)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    return app


app = create_campus_lms_app()
