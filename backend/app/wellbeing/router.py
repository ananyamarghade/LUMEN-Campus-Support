from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.wellbeing.config import load_helplines_config
from backend.app.wellbeing.db import get_wellbeing_db
from backend.app.wellbeing.models import SupportRequest, WellbeingAccount, WellbeingAuditLog, WellbeingFinding
from backend.app.wellbeing.policy import authenticate_account, record_audit, require_policy
from backend.app.wellbeing.retention import run_retention_cleanup
from backend.app.wellbeing.security import verify_password
from backend.app.wellbeing.service import (
    _desk_typical_response_days,
    answer_wellbeing_question,
    attach_capsule_to_request,
    build_manager_insights,
    build_privacy_overview,
    build_ui_config_payload,
    build_wellbeing_home,
    create_batch_support_requests,
    create_support_request,
    create_urgent_request,
    delete_all_student_wellbeing_data,
    detach_capsule_from_request,
    export_student_wellbeing_data,
    get_adaptive_checkin_form,
    get_campus_directory_ranked,
    list_checkin_history,
    list_consents,
    list_student_urgent_requests,
    send_request_followup,
    serialize_support_request,
    staff_assign_request,
    staff_read_attached_capsule,
    staff_redirect_request,
    staff_resolve_request,
    staff_respond_request,
    staff_update_status_request,
    submit_checkin,
    submit_request_closure,
    update_consent_scope,
)

wellbeing_router = APIRouter()


class LoginPayload(BaseModel):
    email: str
    password: str


class CheckInSubmitPayload(BaseModel):
    week_start: str | None = None
    stress: int | None = None
    overwhelm: int | None = None
    connection: int | None = None
    routine: int | None = None
    financial_strain: int | None = None
    help_topic: str | None = None
    wants_support: bool = False
    note: str | None = None


class BatchSupportRequestPayload(BaseModel):
    departments: list[str]
    category: str = ""
    attach_capsule: bool = False
    capsule_sections: list[str] = Field(default_factory=list)
    detail: str = ""


class RequestClosurePayload(BaseModel):
    answer: str


class WellbeingAnswerPayload(BaseModel):
    selected_option: str


class CreateSupportRequestPayload(BaseModel):
    category: str
    department: str | None = None
    attach_capsule: bool = False
    capsule_sections: list[str] = Field(default_factory=list)
    detail: str = ""


class AttachCapsulePayload(BaseModel):
    sections: list[str]


class ConsentPatchPayload(BaseModel):
    scope: str
    granted: bool


class PrivacySettingsPayload(BaseModel):
    financial_strain_enabled: bool


class StaffNotePayload(BaseModel):
    detail: str = ""


class StaffRedirectPayload(BaseModel):
    department: str
    detail: str = ""


class StaffAssignPayload(BaseModel):
    assignee: str


class StaffStatusPayload(BaseModel):
    status: str
    detail: str = ""


@wellbeing_router.post("/v1/wellbeing/auth/login")
def wellbeing_login(payload: LoginPayload, wb_db: Session = Depends(get_wellbeing_db)) -> dict[str, Any]:
    account = authenticate_account(wb_db, payload.email, payload.password)
    return {
        "id": account.id,
        "name": account.name,
        "email": account.email,
        "role": account.role,
        "department": account.department,
        "token": account.active_token,
    }


@wellbeing_router.get("/v1/wellbeing/home")
def get_wellbeing_home_route(
    account: WellbeingAccount = require_policy("wellbeing_home"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return build_wellbeing_home(wb_db, academic_db, account)


@wellbeing_router.get("/v1/wellbeing/checkins/form")
def get_checkin_form_route(
    account: WellbeingAccount = require_policy("wellbeing_checkin_form"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return get_adaptive_checkin_form(wb_db, account)


@wellbeing_router.get("/v1/wellbeing/checkins")
def get_checkin_history_route(
    account: WellbeingAccount = require_policy("wellbeing_checkin_history"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return list_checkin_history(wb_db, account)


@wellbeing_router.post("/v1/wellbeing/checkins")
def post_checkin_route(
    payload: CheckInSubmitPayload,
    account: WellbeingAccount = require_policy("wellbeing_checkin_submit"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return submit_checkin(
        wb_db,
        academic_db,
        account,
        week_start=payload.week_start,
        stress=payload.stress,
        overwhelm=payload.overwhelm,
        connection=payload.connection,
        routine=payload.routine,
        financial_strain=payload.financial_strain,
        help_topic=payload.help_topic,
        wants_support=payload.wants_support,
        note=payload.note,
        source="Your check-in",
    )


@wellbeing_router.post("/v1/wellbeing/findings/{finding_id}/answers")
def post_wellbeing_answer_route(
    finding_id: str,
    payload: WellbeingAnswerPayload,
    account: WellbeingAccount = require_policy("wellbeing_finding_answer"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return answer_wellbeing_question(wb_db, academic_db, account, finding_id, payload.selected_option)


@wellbeing_router.get("/v1/wellbeing/requests")
def get_my_requests_route(
    account: WellbeingAccount = require_policy("wellbeing_requests_list"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    reqs = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.student_id == account.id)
        .order_by(SupportRequest.created_at.desc())
        .all()
    )
    typical = _desk_typical_response_days(wb_db)
    return {
        "requests": [serialize_support_request(wb_db, academic_db, r, typical) for r in reqs],
        "typical_by_desk": typical,
    }


@wellbeing_router.post("/v1/wellbeing/requests")
def create_my_request_route(
    payload: CreateSupportRequestPayload,
    account: WellbeingAccount = require_policy("wellbeing_requests_create"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_support_request(
        wb_db,
        academic_db,
        account,
        category=payload.category,
        department=payload.department,
        attach_capsule=payload.attach_capsule,
        capsule_sections=payload.capsule_sections,
        detail=payload.detail,
    )


@wellbeing_router.post("/v1/wellbeing/requests/{request_id}/followup")
def post_request_followup_route(
    request_id: str,
    account: WellbeingAccount = require_policy("wellbeing_request_followup"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return send_request_followup(wb_db, academic_db, account, request_id)


@wellbeing_router.post("/v1/wellbeing/requests/{request_id}/capsule")
def attach_request_capsule_route(
    request_id: str,
    payload: AttachCapsulePayload,
    account: WellbeingAccount = require_policy("wellbeing_request_capsule_attach"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return attach_capsule_to_request(wb_db, academic_db, account, request_id, payload.sections)


@wellbeing_router.delete("/v1/wellbeing/requests/{request_id}/capsule")
def detach_request_capsule_route(
    request_id: str,
    account: WellbeingAccount = require_policy("wellbeing_request_capsule_detach"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return detach_capsule_from_request(wb_db, academic_db, account, request_id)


@wellbeing_router.post("/v1/wellbeing/requests/batch")
def create_batch_requests_route(
    payload: BatchSupportRequestPayload,
    account: WellbeingAccount = require_policy("wellbeing_requests_batch"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_batch_support_requests(
        wb_db,
        academic_db,
        account,
        departments=payload.departments,
        category=payload.category,
        attach_capsule=payload.attach_capsule,
        capsule_sections=payload.capsule_sections,
        detail=payload.detail,
    )


@wellbeing_router.post("/v1/wellbeing/requests/{request_id}/closure")
def submit_request_closure_route(
    request_id: str,
    payload: RequestClosurePayload,
    account: WellbeingAccount = require_policy("wellbeing_request_closure"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return submit_request_closure(wb_db, academic_db, account, request_id, payload.answer)


@wellbeing_router.post("/v1/wellbeing/urgent")
def create_urgent_request_route(
    account: WellbeingAccount = require_policy("wellbeing_urgent_create"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return create_urgent_request(wb_db, account)


@wellbeing_router.get("/v1/wellbeing/urgent")
def list_urgent_requests_route(
    account: WellbeingAccount = require_policy("wellbeing_urgent_list"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return {"urgent_requests": list_student_urgent_requests(wb_db, account)}


@wellbeing_router.get("/v1/config/ui")
def get_ui_config_route(
    _account: WellbeingAccount = require_policy("wellbeing_ui_config"),
) -> dict[str, Any]:
    return build_ui_config_payload()


@wellbeing_router.get("/v1/wellbeing/directory")
def get_directory_route(
    account: WellbeingAccount = require_policy("wellbeing_directory"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()
    clarifying = finding.clarifying_answer if finding else None
    desks = get_campus_directory_ranked(clarifying_answer=clarifying)
    typical = _desk_typical_response_days(wb_db)
    for d in desks:
        d["typical_first_response_days"] = typical.get(d["department"])
    return {"desks": desks, "clarifying_answer": clarifying}


@wellbeing_router.get("/v1/wellbeing/helplines")
def get_helplines_route(
    _account: WellbeingAccount = require_policy("wellbeing_helplines"),
) -> dict[str, Any]:
    return load_helplines_config()


@wellbeing_router.get("/v1/wellbeing/privacy")
def get_privacy_route(
    account: WellbeingAccount = require_policy("wellbeing_privacy_view"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return build_privacy_overview(wb_db, academic_db, account)


@wellbeing_router.patch("/v1/wellbeing/privacy/consents")
def patch_privacy_consent_route(
    payload: ConsentPatchPayload,
    account: WellbeingAccount = require_policy("wellbeing_privacy_consents"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_consent_scope(wb_db, academic_db, account, payload.scope, payload.granted)


@wellbeing_router.get("/v1/wellbeing/consents")
def list_consents_route(
    account: WellbeingAccount = require_policy("wellbeing_consents_list"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return {"consents": list_consents(wb_db, account.id)}


@wellbeing_router.post("/v1/wellbeing/consents/{scope}/grant")
def grant_consent_route(
    scope: str,
    account: WellbeingAccount = require_policy("wellbeing_consent_grant"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_consent_scope(wb_db, academic_db, account, scope, True)


@wellbeing_router.post("/v1/wellbeing/consents/{scope}/revoke")
def revoke_consent_route(
    scope: str,
    account: WellbeingAccount = require_policy("wellbeing_consent_revoke"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_consent_scope(wb_db, academic_db, account, scope, False)


@wellbeing_router.patch("/v1/wellbeing/privacy/settings")
def patch_privacy_settings_route(
    payload: PrivacySettingsPayload,
    account: WellbeingAccount = require_policy("wellbeing_privacy_settings"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    account.financial_strain_enabled = payload.financial_strain_enabled
    record_audit(
        wb_db,
        actor=f"student:{account.id}",
        action="financial_strain_toggle",
        target=str(payload.financial_strain_enabled),
    )
    wb_db.commit()
    return {"financial_strain_enabled": account.financial_strain_enabled}


@wellbeing_router.get("/v1/wellbeing/privacy/export")
def export_privacy_data_route(
    account: WellbeingAccount = require_policy("wellbeing_privacy_export"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return export_student_wellbeing_data(wb_db, account)


@wellbeing_router.delete("/v1/wellbeing/privacy/data")
def delete_privacy_data_route(
    account: WellbeingAccount = require_policy("wellbeing_privacy_delete"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_all_student_wellbeing_data(wb_db, academic_db, account)


@wellbeing_router.get("/v1/staff/requests")
def staff_list_requests_route(
    staff: WellbeingAccount = require_policy("staff_requests_list"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    reqs = wb_db.query(SupportRequest).order_by(SupportRequest.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    items = []
    for r in reqs:
        c_at = r.created_at.replace(tzinfo=timezone.utc) if r.created_at.tzinfo is None else r.created_at
        items.append(
            {
                "id": r.id,
                "student_id": r.student_id,
                "department": r.department,
                "category": r.category,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
                "first_response_at": r.first_response_at.isoformat() if r.first_response_at else None,
                "days_open": round((now - c_at).total_seconds() / 86400.0, 1),
                "redirected_count": r.redirected_count,
                "has_capsule": bool(r.capsule_id),
                "source": r.source,
            }
        )
    record_audit(wb_db, actor=f"{staff.role}:{staff.id}", action="staff_listed_requests", target=str(len(items)))
    wb_db.commit()
    return {"requests": items}


@wellbeing_router.post("/v1/staff/requests/{request_id}/assign")
def staff_assign_route(
    request_id: str,
    payload: StaffAssignPayload,
    staff: WellbeingAccount = require_policy("staff_request_assign"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_assign_request(wb_db, academic_db, staff, request_id, payload.assignee)


@wellbeing_router.post("/v1/staff/requests/{request_id}/status")
def staff_status_route(
    request_id: str,
    payload: StaffStatusPayload,
    staff: WellbeingAccount = require_policy("staff_request_status"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_update_status_request(wb_db, academic_db, staff, request_id, payload.status, payload.detail)


@wellbeing_router.post("/v1/staff/requests/{request_id}/respond")
def staff_respond_route(
    request_id: str,
    payload: StaffNotePayload,
    staff: WellbeingAccount = require_policy("staff_request_respond"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_respond_request(wb_db, academic_db, staff, request_id, payload.detail)


@wellbeing_router.post("/v1/staff/requests/{request_id}/redirect")
def staff_redirect_route(
    request_id: str,
    payload: StaffRedirectPayload,
    staff: WellbeingAccount = require_policy("staff_request_redirect"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_redirect_request(wb_db, academic_db, staff, request_id, payload.department, payload.detail)


@wellbeing_router.post("/v1/staff/requests/{request_id}/resolve")
def staff_resolve_route(
    request_id: str,
    payload: StaffNotePayload,
    staff: WellbeingAccount = require_policy("staff_request_resolve"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_resolve_request(wb_db, academic_db, staff, request_id, payload.detail)


@wellbeing_router.get("/v1/staff/requests/{request_id}/capsule")
def staff_read_capsule_route(
    request_id: str,
    staff: WellbeingAccount = require_policy("staff_request_capsule_read"),
    wb_db: Session = Depends(get_wellbeing_db),
    academic_db: Session = Depends(get_db),
) -> dict[str, Any]:
    return staff_read_attached_capsule(wb_db, academic_db, staff, request_id)


@wellbeing_router.get("/v1/staff/desk-metrics")
def staff_desk_metrics_route(
    mgr: WellbeingAccount = require_policy("staff_desk_metrics"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return build_manager_insights(wb_db, mgr, min_cell_size=5)


@wellbeing_router.get("/v1/staff/manager-insights")
def staff_manager_insights_route(
    mgr: WellbeingAccount = require_policy("staff_manager_insights"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    return build_manager_insights(wb_db, mgr, min_cell_size=5)


@wellbeing_router.post("/v1/admin/retention/run")
def admin_run_retention_route(
    admin: WellbeingAccount = require_policy("admin_retention_run"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, int]:
    return run_retention_cleanup(wb_db, actor=f"{admin.role}:{admin.id}")


@wellbeing_router.get("/v1/admin/audit-log")
def admin_audit_log_route(
    _admin: WellbeingAccount = require_policy("admin_audit_log"),
    wb_db: Session = Depends(get_wellbeing_db),
) -> dict[str, Any]:
    logs = wb_db.query(WellbeingAuditLog).order_by(WellbeingAuditLog.at.desc()).limit(100).all()
    return {
        "entries": [
            {"id": l.id, "actor": l.actor, "action": l.action, "target": l.target, "at": l.at.isoformat()}
            for l in logs
        ]
    }
