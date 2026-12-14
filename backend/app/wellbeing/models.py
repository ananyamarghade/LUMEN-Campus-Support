from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.wellbeing.db import WellbeingBase


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WellbeingAccount(WellbeingBase):
    __tablename__ = "wellbeing_accounts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    department: Mapped[str | None] = mapped_column(String(80), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    active_token: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    financial_strain_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CheckIn(WellbeingBase):
    __tablename__ = "checkins"
    __table_args__ = (UniqueConstraint("student_id", "week_start", name="uq_wellbeing_checkin_week"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    week_start: Mapped[str] = mapped_column(String(32), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    stress: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overwhelm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    connection: Mapped[int | None] = mapped_column(Integer, nullable=True)
    routine: Mapped[int | None] = mapped_column(Integer, nullable=True)
    financial_strain: Mapped[int | None] = mapped_column(Integer, nullable=True)
    help_topic: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wants_support: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(48), nullable=False)


class ConsentRecord(WellbeingBase):
    __tablename__ = "consent_records"
    __table_args__ = (UniqueConstraint("student_id", "scope", name="uq_wellbeing_consent_scope"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SupportRequest(WellbeingBase):
    __tablename__ = "support_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    redirected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    capsule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    capsule_sections_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    assignee: Mapped[str] = mapped_column(String(120), default="Unassigned", nullable=False)
    followup_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closure_answer: Mapped[str | None] = mapped_column(String(24), nullable=True)
    closure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closure_outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_note_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(48), default="Student Services desk", nullable=False)


class SupportRequestEvent(WellbeingBase):
    __tablename__ = "support_request_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("support_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(48), default="Student Services desk", nullable=False)


class FollowUp(WellbeingBase):
    __tablename__ = "followups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("support_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WellbeingFinding(WellbeingBase):
    __tablename__ = "wellbeing_findings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    primary_pattern: Mapped[str | None] = mapped_column(String(16), nullable=True)
    patterns_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    watching_notes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    strength_label: Mapped[str] = mapped_column(String(24), default="weak", nullable=False)
    onset_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    statements_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    context_link_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    academic_context_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    scores_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    clarifying_answer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    clarifying_routed_department: Mapped[str | None] = mapped_column(String(80), nullable=True)
    trend_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WellbeingEvidence(WellbeingBase):
    __tablename__ = "wellbeing_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[str] = mapped_column(
        ForeignKey("wellbeing_findings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    match_value: Mapped[float] = mapped_column(Float, nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)


class WellbeingAuditLog(WellbeingBase):
    __tablename__ = "wellbeing_audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    target: Mapped[str] = mapped_column(String(160), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuthSession(WellbeingBase):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    csrf_token: Mapped[str] = mapped_column(String(96), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginAttempt(WellbeingBase):
    __tablename__ = "login_attempts"

    email: Mapped[str] = mapped_column(String(160), primary_key=True)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class UrgentRequest(WellbeingBase):
    __tablename__ = "urgent_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contact_ref: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    action_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class OfficerReview(WellbeingBase):
    __tablename__ = "officer_reviews"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trigger_source: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    target_desk: Mapped[str | None] = mapped_column(String(80), nullable=True)
    case_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    followup_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
