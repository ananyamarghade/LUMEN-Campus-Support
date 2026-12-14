from typing import Any

from pydantic import BaseModel, Field


class AuthorizeIntegrationRequest(BaseModel):
    base_url: str | None = None
    access_token: str | None = None
    code: str | None = None
    student_id: str | None = None
    scopes: list[str] = Field(
        default_factory=lambda: [
            "courses:read",
            "assessments:read",
            "submissions:read",
            "scores:read",
            "attendance:read",
            "activity:read",
        ]
    )
    csv_text: str | None = None
    display_name: str | None = None
    mapping_override: dict[str, Any] | None = None


class AnswerQuestionRequest(BaseModel):
    question_id: str
    selected_option: str


class PatchActionRequest(BaseModel):
    status: str


class CreateCapsuleRequest(BaseModel):
    title: str = "Academic Context Capsule"
    sections: list[str]
    expires_hours: int = 72
    view_limit: int | None = 10


class PreviewCapsuleRequest(BaseModel):
    sections: list[str]


class DemoPersonaRequest(BaseModel):
    student_id: str
