import re
from datetime import datetime, timezone
from typing import Any

PATH_TOKEN_RE = re.compile(r"([^\.\[\]]+)|\[(\d+)\]")


def extract_path(record: dict[str, Any], path_expr: str) -> Any:
    if not path_expr:
        return None
    current: Any = record
    for match in PATH_TOKEN_RE.finditer(path_expr):
        key, idx = match.group(1), match.group(2)
        if key is not None:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return None
        elif idx is not None:
            pos = int(idx)
            if isinstance(current, list) and 0 <= pos < len(current):
                current = current[pos]
            else:
                return None
    return current


def normalize_timestamp(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = str(value).strip()
    if text.isdigit():
        return datetime.fromtimestamp(int(text), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if text.endswith("Z"):
        return text
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return text


def apply_field_mapping(raw_record: dict[str, Any], field_map: dict[str, str]) -> dict[str, Any]:
    mapped: dict[str, Any] = {}
    for canonical_key, source_expr in field_map.items():
        val = extract_path(raw_record, source_expr)
        if canonical_key in (
            "enrolled_at",
            "published_at",
            "due_at",
            "submitted_at",
            "graded_at",
            "session_at",
            "week_start",
            "created_at",
            "first_response_at",
            "updated_at",
        ):
            val = normalize_timestamp(val)
        mapped[canonical_key] = val
    return mapped


def build_idempotency_key(provider: str, student_id: str, event_type: str, canonical: dict[str, Any]) -> str:
    if event_type == "course_enrolled":
        return f"{provider}:{student_id}:course_enrolled:{canonical.get('course_id')}"
    if event_type == "assessment_published":
        return f"{provider}:{student_id}:assessment_published:{canonical.get('assessment_id')}"
    if event_type == "submission_recorded":
        return f"{provider}:{student_id}:submission_recorded:{canonical.get('assessment_id')}:{canonical.get('submitted_at')}"
    if event_type == "score_posted":
        return f"{provider}:{student_id}:score_posted:{canonical.get('assessment_id')}:{canonical.get('score')}:{canonical.get('graded_at')}"
    if event_type == "attendance_recorded":
        return f"{provider}:{student_id}:attendance_recorded:{canonical.get('session_id')}:{canonical.get('status')}"
    if event_type == "activity_recorded":
        return f"{provider}:{student_id}:activity_recorded:{canonical.get('course_id')}:{canonical.get('week_index')}:{canonical.get('event_count')}"
    if event_type == "support_request_changed":
        return f"{provider}:{student_id}:support_request_changed:{canonical.get('request_id')}:{canonical.get('status')}:{canonical.get('department')}:{canonical.get('redirected_count')}:{canonical.get('updated_at')}"
    return f"{provider}:{student_id}:{event_type}:{hash(str(canonical))}"


def validate_canonical_event(event_type: str, payload: dict[str, Any]) -> tuple[bool, str | None]:
    required_by_type = {
        "course_enrolled": ["course_id", "course_name"],
        "assessment_published": ["assessment_id", "course_id", "title", "weight_pct", "max_score", "due_at"],
        "submission_recorded": ["course_id", "assessment_id", "submitted_at"],
        "score_posted": ["course_id", "assessment_id", "score", "max_score"],
        "attendance_recorded": ["course_id", "session_id", "session_at", "status"],
        "activity_recorded": ["course_id", "week_index", "event_count"],
        "support_request_changed": ["request_id", "department", "status"],
    }
    if event_type not in required_by_type:
        return False, f"unknown_event_type:{event_type}"
    for req in required_by_type[event_type]:
        val = payload.get(req)
        if val is None or val == "":
            return False, f"missing_required_field:{req}"
    if event_type == "score_posted":
        try:
            score = float(payload["score"])
            max_score = float(payload["max_score"])
            if max_score <= 0 or score < 0 or score > max_score * 1.1:
                return False, "invalid_score_range"
        except (TypeError, ValueError):
            return False, "non_numeric_score"
    if event_type == "assessment_published":
        try:
            float(payload["weight_pct"])
            if float(payload["max_score"]) <= 0:
                return False, "invalid_max_score"
        except (TypeError, ValueError):
            return False, "non_numeric_assessment_fields"
    if event_type == "attendance_recorded":
        if str(payload["status"]).lower() not in {"present", "absent", "late", "excused"}:
            return False, f"invalid_attendance_status:{payload['status']}"
    return True, None
