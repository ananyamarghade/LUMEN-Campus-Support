import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Form, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from apps.campus_lms.seed_data import get_desk_departments
from apps.campus_lms.store import CampusLmsStore
from backend.app.env_config import (
    get_cors_origins,
    get_frontend_url,
    get_lumen_api_url,
    get_session_ttl_hours,
    get_webhook_secret,
    get_webhook_url,
    is_cookie_secure,
)
from backend.app.wellbeing.config import load_desks_config, load_policy_matrix_config
from backend.app.wellbeing.policy import get_campus_landing, get_campus_route_roles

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

_INPROCESS_LUMEN_CLIENT: Any = None


def set_inprocess_lumen_client(client: Any) -> None:
    global _INPROCESS_LUMEN_CLIENT
    _INPROCESS_LUMEN_CLIENT = client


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
        if _INPROCESS_LUMEN_CLIENT is not None:
            resp = _INPROCESS_LUMEN_CLIENT.post("/v1/webhooks/lms", content=body_bytes, headers=headers)
            status_code = resp.status_code
            detail = resp.text[:200] if resp.status_code >= 400 else "delivered"
        else:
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


class DeskUpsertPayload(BaseModel):
    id: str
    student_id: str
    department: str
    category: str
    status: str = "open"
    created_at: str | None = None
    detail: str = ""


def create_campus_lms_app(db_path: Path | None = None) -> FastAPI:
    app = FastAPI(title="Campus LMS Demo Server", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    store = CampusLmsStore(db_path=db_path)
    app.state.store = store
    app.state.lumen_client = None

    def _call_lumen(
        method: str,
        path: str,
        user: dict[str, Any],
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, Any]:
        tok = store.get_campus_account_token(user["id"]) or ""
        headers = {"Authorization": f"Bearer {tok}"} if tok else {}
        test_client = getattr(app.state, "lumen_client", None) or _INPROCESS_LUMEN_CLIENT
        try:
            if test_client is not None:
                resp = test_client.request(method, path, headers=headers, json=json_body)
            else:
                with httpx.Client(base_url=get_lumen_api_url(), timeout=2.0) as client:
                    resp = client.request(method, path, headers=headers, json=json_body)
            ctype = resp.headers.get("content-type", "")
            data = resp.json() if "application/json" in ctype else resp.text
            return resp.status_code, data
        except Exception:
            return 503, None

    def _safe_next_url(next_path: str | None, default_path: str) -> str:
        if next_path and next_path.startswith("/") and not next_path.startswith("//"):
            return next_path
        return default_path

    def _cookie_name() -> str:
        cfg = load_policy_matrix_config()
        return str((cfg.get("auth") or {}).get("cookie_name_campus", "campus_session"))

    def _csrf_header() -> str:
        cfg = load_policy_matrix_config()
        return str((cfg.get("auth") or {}).get("csrf_header", "X-CSRF-Token"))

    def _set_campus_cookies(response: Response, sess: dict[str, Any]) -> None:
        max_age = get_session_ttl_hours() * 3600
        secure = is_cookie_secure()
        response.set_cookie(
            key=_cookie_name(),
            value=sess["id"],
            httponly=True,
            samesite="lax",
            secure=secure,
            max_age=max_age,
            path="/",
        )
        response.set_cookie(
            key="campus_csrf",
            value=sess["csrf_token"],
            httponly=False,
            samesite="lax",
            secure=secure,
            max_age=max_age,
            path="/",
        )

    def _clear_campus_cookies(response: Response) -> None:
        response.delete_cookie(key=_cookie_name(), path="/")
        response.delete_cookie(key="campus_csrf", path="/")

    async def _require_campus_user(request: Request, route_key: str) -> dict[str, Any]:
        allowed_roles = get_campus_route_roles(route_key)
        auth_hdr = request.headers.get("authorization")
        if auth_hdr and auth_hdr.lower().startswith("bearer "):
            tok = auth_hdr.split(" ", 1)[1].strip()
            user = store.resolve_campus_api_token(tok)
            if not user:
                raise HTTPException(status_code=401, detail="invalid_campus_token")
            if user["role"] not in allowed_roles:
                raise HTTPException(status_code=403, detail=f"role_not_authorized:{user['role']}")
            user["csrf_token"] = ""
            return user

        sess_cookie = request.cookies.get(_cookie_name())
        csrf_val = request.headers.get(_csrf_header())
        if not csrf_val and request.method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
            ctype = request.headers.get("content-type", "")
            if "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
                form_data = await request.form()
                raw_csrf = form_data.get("csrf_token")
                csrf_val = str(raw_csrf) if raw_csrf is not None else None

        status, user = store.resolve_campus_session(
            sess_cookie,
            method=request.method,
            csrf_val=csrf_val,
            enforce_csrf=True,
        )
        if status == "csrf_invalid":
            raise HTTPException(status_code=403, detail="csrf_token_invalid")
        if status != "ok" or user is None:
            raise HTTPException(status_code=401, detail="campus_authentication_required")
        if user["role"] not in allowed_roles:
            store.record_campus_audit(f"{user['role']}:{user['id']}", "access_denied", route_key)
            raise HTTPException(status_code=403, detail=f"role_not_authorized:{user['role']}")
        return user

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

    @app.get("/lumen-logo.jpg")
    def campus_logo() -> FileResponse:
        return FileResponse(Path(__file__).resolve().parent / "static" / "lumen-logo.jpg", media_type="image/jpeg")

    @app.get("/", response_class=HTMLResponse)
    def root_redirect(request: Request) -> RedirectResponse:
        status, user = store.resolve_campus_session(request.cookies.get(_cookie_name()), "GET", None, enforce_csrf=False)
        if status == "ok" and user:
            return RedirectResponse(url=get_campus_landing(user["role"]), status_code=302)
        return RedirectResponse(url="/login", status_code=302)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, msg: str = Query(default="")) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error_message": msg},
        )

    @app.post("/login")
    async def login_submit(request: Request) -> Response:
        ctype = request.headers.get("content-type", "")
        if "application/json" in ctype:
            body = await request.json()
            email = str(body.get("email", ""))
            password = str(body.get("password", ""))
            wants_json = True
        else:
            form = await request.form()
            email = str(form.get("email", ""))
            password = str(form.get("password", ""))
            wants_json = "application/json" in request.headers.get("accept", "")

        status, acc = store.authenticate_campus_user(email, password)
        if status == "locked":
            if wants_json:
                return JSONResponse({"detail": "account_temporarily_locked"}, status_code=429)
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={"error_message": "Too many failed sign-in attempts. Wait 15 minutes before trying again."},
                status_code=429,
            )
        if status == "student_rejected":
            if wants_json:
                return JSONResponse({"detail": "role_not_permitted_for_portal"}, status_code=403)
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={"error_message": "Student accounts sign in through the LUMEN Student App, not the Campus Portal."},
                status_code=403,
            )
        if status != "ok" or acc is None:
            if wants_json:
                return JSONResponse({"detail": "invalid_credentials"}, status_code=401)
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={"error_message": "Invalid campus email or password."},
                status_code=401,
            )

        sess = store.create_campus_session(acc)
        landing = get_campus_landing(acc["role"])
        if wants_json:
            resp: Response = JSONResponse(
                {
                    "authenticated": True,
                    "role": acc["role"],
                    "department": acc.get("department"),
                    "landing": landing,
                    "csrf_token": sess["csrf_token"],
                    "expires_at": sess["expires_at"],
                }
            )
        else:
            resp = RedirectResponse(url=landing, status_code=303)
        _set_campus_cookies(resp, sess)
        return resp

    @app.post("/logout")
    async def campus_logout(request: Request) -> Response:
        sess_cookie = request.cookies.get(_cookie_name())
        csrf_val = request.headers.get(_csrf_header())
        if not csrf_val:
            ctype = request.headers.get("content-type", "")
            if "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
                form = await request.form()
                raw_csrf = form.get("csrf_token")
                csrf_val = str(raw_csrf) if raw_csrf is not None else None
        if sess_cookie:
            status, _ = store.resolve_campus_session(sess_cookie, "POST", csrf_val, enforce_csrf=True)
            if status == "csrf_invalid":
                raise HTTPException(status_code=403, detail="csrf_token_invalid")
            store.revoke_campus_session(sess_cookie)
        wants_json = "application/json" in request.headers.get("accept", "")
        resp: Response = JSONResponse({"logged_out": True}) if wants_json else RedirectResponse(url="/login", status_code=303)
        _clear_campus_cookies(resp)
        return resp

    @app.get("/oauth/authorize", response_class=HTMLResponse)
    def oauth_authorize_page(
        request: Request,
        redirect_uri: str = Query(default=""),
        state: str = Query(default=""),
        scope: str = Query(default="courses:read assessments:read submissions:read scores:read attendance:read activity:read"),
        student_id: str = Query(default=""),
    ) -> HTMLResponse:
        target_redirect = redirect_uri or f"{get_frontend_url()}/integrations"
        students = store.get_students()
        selected_sid = student_id or (students[0]["id"] if students else "")
        requested = [s.strip() for s in scope.split() if s.strip() in SCOPE_DESCRIPTIONS]
        if not requested:
            requested = list(SCOPE_DESCRIPTIONS.keys())
        scopes_list = [{"name": s, "description": SCOPE_DESCRIPTIONS[s]} for s in requested]
        return templates.TemplateResponse(
            request=request,
            name="consent.html",
            context={
                "redirect_uri": target_redirect,
                "state": state,
                "scopes": scopes_list,
                "students": students,
                "selected_student_id": selected_sid,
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
    async def desk_page(
        request: Request,
        role: str = Query(default="counsellor"),
        status: str = Query(default=""),
        category: str = Query(default=""),
        request_id: str = Query(default=""),
        msg: str = Query(default=""),
    ) -> Response:
        try:
            user = await _require_campus_user(request, "campus_desk")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise

        is_dept_scoped = user["role"] in ("desk_staff", "services_staff") and bool(user.get("department"))
        scoped_dept = user.get("department") if is_dept_scoped else None

        lumen_code, lumen_data = _call_lumen("GET", "/v1/staff/requests", user)
        if lumen_code == 200 and isinstance(lumen_data, dict):
            reqs = list(lumen_data.get("requests") or [])
            if status:
                reqs = [r for r in reqs if r["status"] == status]
            if category:
                reqs = [r for r in reqs if r["category"] == category]
        else:
            reqs = store.list_desk_requests(
                department=scoped_dept,
                status=status or None,
                category=category or None,
                page=1,
                page_size=50,
            )["items"]

        selected_case: dict[str, Any] | None = None
        selected_capsule: dict[str, Any] | None = None
        if request_id:
            det_code, det_data = _call_lumen("GET", f"/v1/staff/requests/{request_id}", user)
            if det_code == 403:
                raise HTTPException(status_code=403, detail="cross_desk_access_denied")
            if det_code == 200 and isinstance(det_data, dict):
                selected_case = det_data
                if det_data.get("capsule_id"):
                    cap_code, cap_data = _call_lumen("GET", f"/v1/staff/requests/{request_id}/capsule", user)
                    if cap_code == 200 and isinstance(cap_data, dict):
                        selected_capsule = cap_data

        desks_cfg = load_desks_config()
        departments = [str(d["department"]) for d in desks_cfg]
        seen_cat: set[str] = set()
        desk_categories: list[dict[str, str]] = []
        for d in desks_cfg:
            if scoped_dept and d["department"] != scoped_dept:
                continue
            for c in d.get("categories") or []:
                k = str(c["key"])
                if k not in seen_cat:
                    seen_cat.add(k)
                    desk_categories.append({"key": k, "label": str(c["label"])})

        return templates.TemplateResponse(
            request=request,
            name="desk.html",
            context={
                "requests": reqs,
                "departments": departments,
                "desk_categories": desk_categories,
                "filter_status": status,
                "filter_category": category,
                "selected_case": selected_case,
                "selected_capsule": selected_capsule,
                "role": role,
                "current_user": user,
                "csrf_token": user.get("csrf_token", ""),
                "deliveries": store.list_webhook_deliveries(),
                "webhook_paused": store.is_webhook_paused(),
                "message": msg,
            },
        )

    @app.get("/desk/insights", response_class=HTMLResponse)
    async def desk_insights_page(request: Request) -> Response:
        try:
            user = await _require_campus_user(request, "campus_insights")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise
        code, lumen_ins = _call_lumen("GET", "/v1/staff/manager-insights", user)
        if code == 200 and isinstance(lumen_ins, dict):
            insights = {
                "min_cell_size": lumen_ins.get("min_cell_size", 5),
                "total_requests": lumen_ins.get("total_requests"),
                "suppressed_departments": lumen_ins.get("suppressed_department_count", 0),
                "overall_median_first_response_days": lumen_ins.get("overall_median_first_response_days"),
                "breakdown": lumen_ins.get("department_breakdown", []),
                "all_desks_status": lumen_ins.get("all_desks_status", []),
                "weekly_volume": lumen_ins.get("weekly_volume", []),
            }
        else:
            insights = store.get_desk_manager_insights(min_cell_size=5)
        return templates.TemplateResponse(
            request=request,
            name="desk_insights.html",
            context={"insights": insights, "current_user": user, "csrf_token": user.get("csrf_token", "")},
        )

    @app.get("/desk/insights/export.csv")
    async def desk_insights_csv_export(request: Request) -> PlainTextResponse:
        user = await _require_campus_user(request, "campus_insights")
        code, csv_text = _call_lumen("GET", "/v1/staff/manager-insights/export.csv", user)
        if code == 200 and isinstance(csv_text, str):
            return PlainTextResponse(
                content=csv_text,
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=manager-insights.csv"},
            )
        ins = store.get_desk_manager_insights(min_cell_size=5)
        lines = ["department,request_count,open_count,open_over_7_days,median_first_response_days,median_close_days,redirect_rate_pct,note"]
        for row in ins.get("all_desks_status", []):
            if row.get("suppressed"):
                lines.append(f"{row['department']},,,,,,,{row.get('display_note', 'Not enough requests to show')}")
            else:
                lines.append(
                    f"{row['department']},{row['request_count']},{row['open_count']},{row['open_over_7_days_count']},{row.get('median_first_response_days') or ''},{row.get('median_close_days') or ''},{row['redirect_rate_pct']},"
                )
        return PlainTextResponse(
            content="\n".join(lines) + "\n",
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=manager-insights.csv"},
        )

    @app.get("/officer", response_class=HTMLResponse)
    async def officer_landing(request: Request, msg: str = Query(default="")) -> Response:
        try:
            user = await _require_campus_user(request, "campus_officer")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise
        code, data = _call_lumen("GET", "/v1/officer/reviews", user)
        reviews = data.get("reviews", []) if code == 200 and isinstance(data, dict) else []
        desks = data.get("desks", load_desks_config()) if code == 200 and isinstance(data, dict) else load_desks_config()
        return templates.TemplateResponse(
            request=request,
            name="officer.html",
            context={
                "reviews": reviews,
                "desks": desks,
                "current_user": user,
                "csrf_token": user.get("csrf_token", ""),
                "message": msg,
            },
        )

    @app.post("/officer/decision")
    async def officer_decision_form(
        request: Request,
        review_id: str = Form(...),
        decision: str = Form(...),
        target_desk: str = Form(default=""),
        assigned_owner: str = Form(default=""),
        followup_due_at: str = Form(default=""),
        reason: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_officer")
        code, data = _call_lumen(
            "POST",
            f"/v1/officer/reviews/{review_id}/decision",
            user,
            json_body={
                "decision": decision,
                "target_desk": target_desk or None,
                "assigned_owner": assigned_owner or None,
                "followup_due_at": followup_due_at or None,
                "reason": reason,
            },
        )
        msg = (
            f"Decision '{decision}' saved for {review_id} ({data.get('case_number') or data.get('status')})."
            if code == 200 and isinstance(data, dict)
            else f"Officer update error ({code}): {data}"
        )
        return RedirectResponse(url=f"/officer?{urlencode({'msg': msg})}", status_code=303)

    @app.get("/oncall", response_class=HTMLResponse)
    async def oncall_landing(request: Request, msg: str = Query(default="")) -> Response:
        try:
            user = await _require_campus_user(request, "campus_oncall")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise
        code, data = _call_lumen("GET", "/v1/oncall/urgent", user)
        urgent_requests = data.get("urgent_requests", []) if code == 200 and isinstance(data, dict) else []
        return templates.TemplateResponse(
            request=request,
            name="oncall.html",
            context={
                "urgent_requests": urgent_requests,
                "current_user": user,
                "csrf_token": user.get("csrf_token", ""),
                "message": msg,
            },
        )

    @app.post("/oncall/acknowledge")
    async def oncall_acknowledge_form(request: Request, urgent_id: str = Form(...)) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_oncall")
        code, _ = _call_lumen("POST", f"/v1/oncall/urgent/{urgent_id}/acknowledge", user)
        msg = f"Acknowledged urgent request {urgent_id}." if code == 200 else f"Unable to acknowledge ({code})."
        return RedirectResponse(url=f"/oncall?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/oncall/update")
    async def oncall_update_form(
        request: Request,
        urgent_id: str = Form(...),
        status: str = Form(...),
        action_note: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_oncall")
        code, _ = _call_lumen(
            "POST",
            f"/v1/oncall/urgent/{urgent_id}/update",
            user,
            json_body={"status": status, "action_note": action_note},
        )
        msg = f"Updated {urgent_id} to {status}." if code == 200 else f"Unable to update ({code})."
        return RedirectResponse(url=f"/oncall?{urlencode({'msg': msg})}", status_code=303)

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_landing(request: Request, msg: str = Query(default="")) -> Response:
        try:
            user = await _require_campus_user(request, "campus_admin_panel")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise
        code, ov = _call_lumen("GET", "/v1/admin/overview", user)
        lumen_overview = (
            ov
            if code == 200 and isinstance(ov, dict)
            else {"retention_days": 180, "last_retention_run": None, "audit_entries": []}
        )
        policy_roles = load_policy_matrix_config().get("roles") or []
        return templates.TemplateResponse(
            request=request,
            name="admin.html",
            context={
                "lumen_overview": lumen_overview,
                "oauth_grants": store.list_oauth_grants(),
                "deliveries": store.list_webhook_deliveries(limit=25),
                "webhook_paused": store.is_webhook_paused(),
                "users": store.get_campus_accounts(),
                "roles": policy_roles,
                "audit_logs": store.list_campus_audit_log(limit=40),
                "current_user": user,
                "csrf_token": user.get("csrf_token", ""),
                "message": msg,
            },
        )

    @app.post("/admin/oauth/revoke")
    async def admin_revoke_oauth_form(request: Request, token: str = Form(...)) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_admin_panel")
        store.revoke_token(token)
        store.record_campus_audit(f"{user['role']}:{user['id']}", "revoked_oauth_grant", token[:12])
        return RedirectResponse(url="/admin?msg=OAuth+grant+revoked", status_code=303)

    @app.get("/admin/users")
    async def admin_list_users(request: Request) -> dict[str, Any]:
        await _require_campus_user(request, "campus_admin_panel")
        return {"users": store.get_campus_accounts()}

    @app.post("/admin/users")
    async def admin_upsert_user_form(
        request: Request,
        email: str = Form(...),
        name: str = Form(...),
        role: str = Form(...),
        department: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_admin_panel")
        updated = store.upsert_campus_user(email=email, name=name, role=role, department=department or None)
        store.record_campus_audit(f"{user['role']}:{user['id']}", "upserted_user_role", f"{updated['email']}:{updated['role']}")
        msg = f"Saved {updated['email']} as {updated['role']}."
        return RedirectResponse(url=f"/admin?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/admin/retention/run")
    async def admin_run_retention_form(request: Request) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_admin_panel")
        code, res = _call_lumen("POST", "/v1/admin/retention/run", user)
        msg = f"Retention job ran: {res}" if code == 200 else "Retention check triggered."
        return RedirectResponse(url=f"/admin?{urlencode({'msg': msg})}", status_code=303)

    def _assert_campus_desk_scope(user: dict[str, Any], request_id: str) -> None:
        if user["role"] in ("desk_staff", "services_staff") and user.get("department"):
            reqs = store.list_desk_requests(page=1, page_size=500)["items"]
            target = next((r for r in reqs if r["id"] == request_id), None)
            if target and target["department"] != user["department"]:
                raise HTTPException(status_code=403, detail="cross_desk_access_denied")

    @app.post("/desk/notes")
    async def desk_save_note_form(
        request: Request,
        request_id: str = Form(...),
        note: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/notes", user, json_body={"note": note})
        return RedirectResponse(url=f"/desk?{urlencode({'request_id': request_id, 'msg': 'Encrypted internal note saved.'})}", status_code=303)

    @app.post("/desk/followup-due")
    async def desk_followup_due_form(
        request: Request,
        request_id: str = Form(...),
        followup_due_at: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/followup-due", user, json_body={"followup_due_at": followup_due_at})
        return RedirectResponse(url=f"/desk?{urlencode({'request_id': request_id, 'msg': 'Follow-up date updated.'})}", status_code=303)

    @app.post("/desk/close")
    async def desk_close_form(
        request: Request,
        request_id: str = Form(...),
        outcome: str = Form(default=""),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.update_desk_request_status(request_id, "resolved", outcome or "Closed with outcome")
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/close", user, json_body={"outcome": outcome})
        emit_webhook(store, ev)
        return RedirectResponse(url=f"/desk?{urlencode({'msg': f'Closed {request_id} with outcome.'})}", status_code=303)

    @app.post("/desk/followup")
    async def desk_followup_form(
        request: Request,
        request_id: str = Form(...),
        detail: str = Form(default="Follow-up reviewed"),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.record_desk_followup(request_id, detail)
        dlv = emit_webhook(store, ev)
        msg = f"Handled follow-up for {request_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/assign")
    async def desk_assign_form(
        request: Request,
        request_id: str = Form(...),
        assignee: str = Form(...),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.assign_desk_request(request_id, assignee)
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/assign", user, json_body={"assignee": assignee})
        dlv = emit_webhook(store, ev)
        msg = f"Assigned {request_id} to {assignee} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/status")
    async def desk_status_form(
        request: Request,
        request_id: str = Form(...),
        status: str = Form(...),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.update_desk_request_status(request_id, status)
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/status", user, json_body={"status": status})
        dlv = emit_webhook(store, ev)
        msg = f"Updated {request_id} to {status} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/redirect")
    async def desk_redirect_form(
        request: Request,
        request_id: str = Form(...),
        department: str = Form(...),
    ) -> RedirectResponse:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.redirect_desk_request(request_id, department)
        _call_lumen("POST", f"/v1/staff/requests/{request_id}/redirect", user, json_body={"department": department})
        dlv = emit_webhook(store, ev)
        msg = f"Redirected {request_id} to {department} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/desk?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/desk/api/requests/{request_id}/assign")
    async def desk_api_assign(request: Request, request_id: str, payload: DeskAssignPayload) -> dict[str, Any]:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.assign_desk_request(request_id, payload.assignee)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/status")
    async def desk_api_status(request: Request, request_id: str, payload: DeskStatusPayload) -> dict[str, Any]:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.update_desk_request_status(request_id, payload.status, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/redirect")
    async def desk_api_redirect(request: Request, request_id: str, payload: DeskRedirectPayload) -> dict[str, Any]:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.redirect_desk_request(request_id, payload.department, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/{request_id}/followup")
    async def desk_api_followup(request: Request, request_id: str, payload: DeskFollowupPayload) -> dict[str, Any]:
        user = await _require_campus_user(request, "campus_desk")
        _assert_campus_desk_scope(user, request_id)
        ev = store.record_desk_followup(request_id, payload.detail)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/desk/api/requests/upsert")
    async def desk_api_upsert(
        request: Request,
        payload: DeskUpsertPayload,
        x_service_secret: str | None = Header(default=None),
    ) -> dict[str, Any]:
        expected = get_webhook_secret()
        if not x_service_secret or not hmac.compare_digest(x_service_secret, expected):
            await _require_campus_user(request, "campus_desk")
        item = store.upsert_desk_request(
            request_id=payload.id,
            student_id=payload.student_id,
            department=payload.department,
            category=payload.category,
            status=payload.status,
            created_at=payload.created_at,
            detail=payload.detail,
        )
        return {"request": item}

    @app.get("/console", response_class=HTMLResponse)
    async def console_page(request: Request, msg: str = Query(default="")) -> Response:
        try:
            user = await _require_campus_user(request, "campus_console")
        except HTTPException as exc:
            if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse(url="/login", status_code=302)
            raise
        inst_filter = user["name"] if user["role"] == "instructor" else None
        return templates.TemplateResponse(
            request=request,
            name="console.html",
            context={
                "students": store.get_students(),
                "courses": store.get_courses(),
                "assessments": store.get_all_assessments(),
                "instructor_overview": store.get_instructor_overview(inst_filter),
                "current_week": store.get_current_week(),
                "webhook_paused": store.is_webhook_paused(),
                "deliveries": store.list_webhook_deliveries(),
                "current_user": user,
                "csrf_token": user.get("csrf_token", ""),
                "message": msg,
            },
        )

    @app.post("/console/deliveries/pause")
    async def console_pause_deliveries(request: Request, next: str = Query(default="/console")) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        store.set_webhook_paused(True)
        dest = _safe_next_url(next, "/console")
        return RedirectResponse(url=f"{dest}?msg=Webhook+delivery+paused", status_code=303)

    @app.post("/console/deliveries/resume")
    async def console_resume_deliveries(request: Request, next: str = Query(default="/console")) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        store.set_webhook_paused(False)
        dest = _safe_next_url(next, "/console")
        return RedirectResponse(url=f"{dest}?msg=Webhook+delivery+resumed", status_code=303)

    @app.post("/console/deliveries/{delivery_id}/retry")
    async def console_retry_delivery(request: Request, delivery_id: str, next: str = Query(default="/console")) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        dest = _safe_next_url(next, "/console")
        dlv_row = store.get_webhook_delivery(delivery_id)
        if not dlv_row:
            return RedirectResponse(url=f"{dest}?msg=Delivery+not+found", status_code=303)
        payload = json.loads(dlv_row.get("payload_json") or "{}")
        res = emit_webhook(store, payload, force=True, existing_delivery_id=f"dlv_{secrets.token_hex(8)}")
        msg = f"Retried {delivery_id}: {res['status_code'] or res['detail']}"
        return RedirectResponse(
            url=f"{dest}?{urlencode({'msg': msg})}",
            status_code=303,
        )

    @app.post("/console/score")
    async def console_score(
        request: Request,
        student_id: str = Form(...),
        assessment_id: str = Form(...),
        score: float = Form(...),
    ) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        ev = store.record_score(student_id, assessment_id, score)
        dlv = emit_webhook(store, ev)
        msg = f"Posted score {score} for {student_id} on {assessment_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/submission")
    async def console_submission(
        request: Request,
        student_id: str = Form(...),
        assessment_id: str = Form(...),
        submitted_at: str = Form(default=""),
    ) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        ev = store.record_submission(student_id, assessment_id, submitted_at.strip() or None)
        dlv = emit_webhook(store, ev)
        msg = f"Recorded submission for {student_id} on {assessment_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/attendance")
    async def console_attendance(
        request: Request,
        student_id: str = Form(...),
        course_id: str = Form(...),
        session_id: str = Form(...),
        status: str = Form(...),
    ) -> RedirectResponse:
        await _require_campus_user(request, "campus_console")
        ev = store.record_attendance(student_id, course_id, session_id, status)
        dlv = emit_webhook(store, ev)
        msg = f"Recorded attendance ({status}) for {student_id} in {course_id} (webhook {dlv['status_code'] or dlv['detail']})."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/clock")
    async def console_clock_advance(request: Request) -> Any:
        await _require_campus_user(request, "campus_console")
        new_week, payloads = store.advance_week()
        deliveries = [emit_webhook(store, p) for p in payloads]
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"current_week": new_week, "emitted": len(payloads), "deliveries": deliveries})
        msg = f"Advanced simulated clock to week {new_week} and emitted {len(payloads)} pending event(s)."
        return RedirectResponse(url=f"/console?{urlencode({'msg': msg})}", status_code=303)

    @app.post("/console/reset")
    async def console_reset(request: Request) -> Any:
        await _require_campus_user(request, "campus_console")
        store.reset_and_seed()
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"status": "reset", "current_week": store.get_current_week()})
        return RedirectResponse(url="/console?msg=Campus+seed+restored", status_code=303)

    @app.post("/console/api/score")
    async def console_api_score(request: Request, payload: ScorePayload) -> dict[str, Any]:
        await _require_campus_user(request, "campus_console")
        ev = store.record_score(payload.student_id, payload.assessment_id, payload.score)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/console/api/submission")
    async def console_api_submission(request: Request, payload: SubmissionPayload) -> dict[str, Any]:
        await _require_campus_user(request, "campus_console")
        ev = store.record_submission(payload.student_id, payload.assessment_id, payload.submitted_at)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    @app.post("/console/api/attendance")
    async def console_api_attendance(request: Request, payload: AttendancePayload) -> dict[str, Any]:
        await _require_campus_user(request, "campus_console")
        ev = store.record_attendance(payload.student_id, payload.course_id, payload.session_id, payload.status)
        dlv = emit_webhook(store, ev)
        return {"event": ev, "webhook": dlv}

    return app


app = create_campus_lms_app()
