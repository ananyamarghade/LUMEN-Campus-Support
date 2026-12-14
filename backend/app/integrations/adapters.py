import csv
import io
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx

from backend.app.integrations.mapper import apply_field_mapping


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    max_retries: int = 3,
    base_backoff: float = 0.05,
) -> httpx.Response:
    attempt = 0
    while True:
        resp = client.request(method, url, headers=headers, params=params)
        if resp.status_code == 429 and attempt < max_retries:
            retry_after = resp.headers.get("Retry-After", "0.1")
            try:
                delay = min(float(retry_after), 2.0)
            except ValueError:
                delay = base_backoff * (2 ** attempt)
            time.sleep(delay)
            attempt += 1
            continue
        if resp.status_code >= 500 and attempt < max_retries:
            time.sleep(base_backoff * (2 ** attempt))
            attempt += 1
            continue
        resp.raise_for_status()
        return resp


class LmsAdapter(ABC):
    provider: str

    def __init__(self, base_url: str, access_token: str, http_client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token
        self.http_client = http_client

    @abstractmethod
    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        raise NotImplementedError

    def _effective_fields(
        self, mapping_config: dict[str, Any], event_type: str, override_mapping: dict[str, Any] | None
    ) -> dict[str, str]:
        base = dict(mapping_config["mappings"][event_type]["fields"])
        if override_mapping and event_type in override_mapping:
            base.update(override_mapping[event_type])
        return base


class DemoCampusLmsAdapter(LmsAdapter):
    provider = "campus_lms"

    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        events: list[tuple[str, dict[str, Any]]] = []
        new_cursors = dict(cursors)
        headers = {"Authorization": f"Bearer {self.access_token}"}
        own_client = self.http_client is None
        client = self.http_client or httpx.Client(timeout=10.0)
        try:
            course_ids: list[str] = []
            if "courses:read" in scopes:
                resp = request_with_retry(client, "GET", f"{self.base_url}/api/v1/courses", headers=headers)
                fmap = self._effective_fields(mapping_config, "course_enrolled", override_mapping)
                for raw in resp.json().get("items", []):
                    canonical = apply_field_mapping(raw, fmap)
                    events.append(("course_enrolled", canonical))
                    if canonical.get("course_id"):
                        course_ids.append(str(canonical["course_id"]))

            if "assessments:read" in scopes:
                fmap = self._effective_fields(mapping_config, "assessment_published", override_mapping)
                for cid in course_ids:
                    resp = request_with_retry(
                        client, "GET", f"{self.base_url}/api/v1/courses/{cid}/assignments", headers=headers
                    )
                    for raw in resp.json().get("items", []):
                        canonical = apply_field_mapping(raw, fmap)
                        events.append(("assessment_published", canonical))

            if "submissions:read" in scopes:
                since = cursors.get("submissions")
                page = 1
                sub_map = self._effective_fields(mapping_config, "submission_recorded", override_mapping)
                score_map = self._effective_fields(mapping_config, "score_posted", override_mapping)
                latest_cursor = since
                while True:
                    params: dict[str, Any] = {"page": page, "page_size": 100}
                    if since:
                        params["since"] = since
                    resp = request_with_retry(
                        client, "GET", f"{self.base_url}/api/v1/submissions", headers=headers, params=params
                    )
                    body = resp.json()
                    for raw in body.get("items", []):
                        sub_ev = apply_field_mapping(raw, sub_map)
                        events.append(("submission_recorded", sub_ev))
                        if "scores:read" in scopes and raw.get("score") is not None:
                            sc_ev = apply_field_mapping(raw, score_map)
                            events.append(("score_posted", sc_ev))
                    if body.get("cursor"):
                        latest_cursor = body["cursor"]
                    if not body.get("next_page"):
                        break
                    page = int(body["next_page"])
                new_cursors["submissions"] = latest_cursor

            if "attendance:read" in scopes:
                since = cursors.get("attendance")
                page = 1
                att_map = self._effective_fields(mapping_config, "attendance_recorded", override_mapping)
                latest_cursor = since
                while True:
                    params = {"page": page, "page_size": 200}
                    if since:
                        params["since"] = since
                    resp = request_with_retry(
                        client, "GET", f"{self.base_url}/api/v1/attendance", headers=headers, params=params
                    )
                    body = resp.json()
                    for raw in body.get("items", []):
                        events.append(("attendance_recorded", apply_field_mapping(raw, att_map)))
                    if body.get("cursor"):
                        latest_cursor = body["cursor"]
                    if not body.get("next_page"):
                        break
                    page = int(body["next_page"])
                new_cursors["attendance"] = latest_cursor

            if "activity:read" in scopes:
                since = cursors.get("activity")
                params = {"since": since} if since else None
                resp = request_with_retry(
                    client, "GET", f"{self.base_url}/api/v1/activity/weekly", headers=headers, params=params
                )
                body = resp.json()
                act_map = self._effective_fields(mapping_config, "activity_recorded", override_mapping)
                for raw in body.get("items", []):
                    events.append(("activity_recorded", apply_field_mapping(raw, act_map)))
                if body.get("cursor"):
                    new_cursors["activity"] = body["cursor"]
        finally:
            if own_client:
                client.close()

        return events, new_cursors


class CanvasFormatRestAdapter(LmsAdapter):
    provider = "canvas_rest"

    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        events: list[tuple[str, dict[str, Any]]] = []
        new_cursors = dict(cursors)
        headers = {"Authorization": f"Bearer {self.access_token}"}
        own_client = self.http_client is None
        client = self.http_client or httpx.Client(timeout=10.0)
        try:
            course_ids: list[str] = []
            if "courses:read" in scopes:
                resp = request_with_retry(
                    client, "GET", f"{self.base_url}/api/v1/courses", headers=headers, params={"include[]": "teachers"}
                )
                fmap = self._effective_fields(mapping_config, "course_enrolled", override_mapping)
                for raw in resp.json():
                    canonical = apply_field_mapping(raw, fmap)
                    canonical["course_id"] = str(canonical.get("course_id", ""))
                    events.append(("course_enrolled", canonical))
                    if canonical["course_id"]:
                        course_ids.append(canonical["course_id"])

            if "assessments:read" in scopes:
                fmap = self._effective_fields(mapping_config, "assessment_published", override_mapping)
                for cid in course_ids:
                    resp = request_with_retry(
                        client, "GET", f"{self.base_url}/api/v1/courses/{cid}/assignments", headers=headers
                    )
                    for raw in resp.json():
                        canonical = apply_field_mapping(raw, fmap)
                        canonical["assessment_id"] = str(canonical.get("assessment_id", ""))
                        canonical["course_id"] = str(canonical.get("course_id") or cid)
                        if canonical.get("weight_pct") is None:
                            canonical["weight_pct"] = 10.0
                        if not canonical.get("topic_tags"):
                            canonical["topic_tags"] = []
                        events.append(("assessment_published", canonical))

            if "submissions:read" in scopes:
                sub_map = self._effective_fields(mapping_config, "submission_recorded", override_mapping)
                score_map = self._effective_fields(mapping_config, "score_posted", override_mapping)
                for cid in course_ids:
                    resp = request_with_retry(
                        client,
                        "GET",
                        f"{self.base_url}/api/v1/courses/{cid}/students/submissions",
                        headers=headers,
                        params={"include[]": "assignment"},
                    )
                    for raw in resp.json():
                        if raw.get("submitted_at"):
                            sub_ev = apply_field_mapping(raw, sub_map)
                            sub_ev["course_id"] = str(sub_ev.get("course_id") or cid)
                            sub_ev["assessment_id"] = str(sub_ev.get("assessment_id", ""))
                            events.append(("submission_recorded", sub_ev))
                        if "scores:read" in scopes and raw.get("score") is not None:
                            sc_ev = apply_field_mapping(raw, score_map)
                            sc_ev["course_id"] = str(sc_ev.get("course_id") or cid)
                            sc_ev["assessment_id"] = str(sc_ev.get("assessment_id", ""))
                            events.append(("score_posted", sc_ev))
        finally:
            if own_client:
                client.close()
        return events, new_cursors


class MoodleWebServiceAdapter(LmsAdapter):
    provider = "moodle_ws"

    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        events: list[tuple[str, dict[str, Any]]] = []
        new_cursors = dict(cursors)
        own_client = self.http_client is None
        client = self.http_client or httpx.Client(timeout=10.0)
        try:
            course_ids: list[str] = []
            if "courses:read" in scopes:
                resp = request_with_retry(
                    client,
                    "GET",
                    f"{self.base_url}/webservice/rest/server.php",
                    params={
                        "wstoken": self.access_token,
                        "wsfunction": "core_enrol_get_users_courses",
                        "moodlewsrestformat": "json",
                    },
                )
                fmap = self._effective_fields(mapping_config, "course_enrolled", override_mapping)
                for raw in resp.json():
                    canonical = apply_field_mapping(raw, fmap)
                    canonical["course_id"] = str(canonical.get("course_id", ""))
                    events.append(("course_enrolled", canonical))
                    if canonical["course_id"]:
                        course_ids.append(canonical["course_id"])

            if "assessments:read" in scopes:
                resp = request_with_retry(
                    client,
                    "GET",
                    f"{self.base_url}/webservice/rest/server.php",
                    params={
                        "wstoken": self.access_token,
                        "wsfunction": "mod_assign_get_assignments",
                        "moodlewsrestformat": "json",
                    },
                )
                fmap = self._effective_fields(mapping_config, "assessment_published", override_mapping)
                for course_obj in resp.json().get("courses", []):
                    for raw in course_obj.get("assignments", []):
                        canonical = apply_field_mapping(raw, fmap)
                        canonical["assessment_id"] = str(canonical.get("assessment_id", ""))
                        canonical["course_id"] = str(canonical.get("course_id") or course_obj.get("id", ""))
                        if canonical.get("weight_pct") is None:
                            canonical["weight_pct"] = 10.0
                        if not canonical.get("topic_tags"):
                            canonical["topic_tags"] = []
                        events.append(("assessment_published", canonical))

            if "submissions:read" in scopes:
                resp = request_with_retry(
                    client,
                    "GET",
                    f"{self.base_url}/webservice/rest/server.php",
                    params={
                        "wstoken": self.access_token,
                        "wsfunction": "mod_assign_get_submissions",
                        "moodlewsrestformat": "json",
                    },
                )
                sub_map = self._effective_fields(mapping_config, "submission_recorded", override_mapping)
                for assign_obj in resp.json().get("assignments", []):
                    for raw in assign_obj.get("submissions", []):
                        enriched = dict(raw)
                        enriched.setdefault("assignment", assign_obj.get("assignmentid"))
                        enriched.setdefault("course", assign_obj.get("courseid"))
                        canonical = apply_field_mapping(enriched, sub_map)
                        canonical["assessment_id"] = str(canonical.get("assessment_id", ""))
                        canonical["course_id"] = str(canonical.get("course_id", ""))
                        events.append(("submission_recorded", canonical))

            if "scores:read" in scopes:
                score_map = self._effective_fields(mapping_config, "score_posted", override_mapping)
                for cid in course_ids:
                    resp = request_with_retry(
                        client,
                        "GET",
                        f"{self.base_url}/webservice/rest/server.php",
                        params={
                            "wstoken": self.access_token,
                            "wsfunction": "gradereport_user_get_grade_items",
                            "courseid": cid,
                            "moodlewsrestformat": "json",
                        },
                    )
                    for table in resp.json().get("usergrades", []):
                        for item in table.get("gradeitems", []):
                            if item.get("graderaw") is not None:
                                enriched = dict(item)
                                enriched.setdefault("courseid", cid)
                                canonical = apply_field_mapping(enriched, score_map)
                                canonical["assessment_id"] = str(canonical.get("assessment_id", ""))
                                canonical["course_id"] = str(canonical.get("course_id") or cid)
                                events.append(("score_posted", canonical))
        finally:
            if own_client:
                client.close()
        return events, new_cursors


class CsvAdapter(LmsAdapter):
    provider = "csv_upload"

    def __init__(self, csv_text: str = "") -> None:
        super().__init__(base_url="local://csv", access_token="csv")
        self.csv_text = csv_text

    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        events: list[tuple[str, dict[str, Any]]] = []
        if not self.csv_text.strip():
            return events, dict(cursors)
        reader = csv.DictReader(io.StringIO(self.csv_text))
        for row in reader:
            etype = (row.get("event_type") or "").strip()
            if etype not in mapping_config["mappings"]:
                events.append((etype or "unknown_csv_row", dict(row)))
                continue
            fmap = self._effective_fields(mapping_config, etype, override_mapping)
            mapped = apply_field_mapping(row, fmap)
            if etype == "assessment_published":
                raw_tags = mapped.get("topic_tags")
                if isinstance(raw_tags, str):
                    mapped["topic_tags"] = [t.strip() for t in raw_tags.split("|") if t.strip()]
                elif raw_tags is None:
                    mapped["topic_tags"] = []
                for num_k in ("weight_pct", "max_score"):
                    if mapped.get(num_k) not in (None, ""):
                        try:
                            mapped[num_k] = float(mapped[num_k])
                        except ValueError:
                            pass
            if etype == "score_posted":
                for num_k in ("score", "max_score"):
                    if mapped.get(num_k) not in (None, ""):
                        try:
                            mapped[num_k] = float(mapped[num_k])
                        except ValueError:
                            pass
            if etype == "activity_recorded":
                for num_k in ("week_index", "event_count"):
                    if mapped.get(num_k) not in (None, ""):
                        try:
                            mapped[num_k] = int(float(mapped[num_k]))
                        except ValueError:
                            pass
            if etype == "support_request_changed":
                if mapped.get("redirected_count") not in (None, ""):
                    try:
                        mapped["redirected_count"] = int(float(mapped["redirected_count"]))
                    except ValueError:
                        mapped["redirected_count"] = 0
                else:
                    mapped["redirected_count"] = 0
            events.append((etype, mapped))
        return events, dict(cursors)


class SupportDeskAdapter(LmsAdapter):
    provider = "support_desk"

    def fetch_events(
        self,
        scopes: list[str],
        cursors: dict[str, str | None],
        mapping_config: dict[str, Any],
        override_mapping: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, str | None]]:
        events: list[tuple[str, dict[str, Any]]] = []
        new_cursors = dict(cursors)
        if "support_requests:read" not in scopes:
            return events, new_cursors

        headers = {"Authorization": f"Bearer {self.access_token}"}
        own_client = self.http_client is None
        client = self.http_client or httpx.Client(timeout=10.0)
        try:
            since = cursors.get("desk_requests")
            page = 1
            fmap = self._effective_fields(mapping_config, "support_request_changed", override_mapping)
            latest_cursor = since
            while True:
                params: dict[str, Any] = {"page": page, "page_size": 20}
                if since:
                    params["since"] = since
                resp = request_with_retry(
                    client, "GET", f"{self.base_url}/api/v1/desk/requests", headers=headers, params=params
                )
                body = resp.json()
                for raw in body.get("items", []):
                    canonical = apply_field_mapping(raw, fmap)
                    events.append(("support_request_changed", canonical))
                if body.get("cursor"):
                    latest_cursor = body["cursor"]
                if not body.get("next_page"):
                    break
                page = int(body["next_page"])
            new_cursors["desk_requests"] = latest_cursor
        finally:
            if own_client:
                client.close()
        return events, new_cursors


def get_adapter(provider: str, base_url: str, access_token: str, http_client: httpx.Client | None = None) -> LmsAdapter:
    if provider == "campus_lms":
        return DemoCampusLmsAdapter(base_url=base_url, access_token=access_token, http_client=http_client)
    if provider == "support_desk":
        return SupportDeskAdapter(base_url=base_url, access_token=access_token, http_client=http_client)
    if provider == "canvas_rest":
        return CanvasFormatRestAdapter(base_url=base_url, access_token=access_token, http_client=http_client)
    if provider == "moodle_ws":
        return MoodleWebServiceAdapter(base_url=base_url, access_token=access_token, http_client=http_client)
    if provider == "csv_upload":
        return CsvAdapter()
    raise ValueError(f"unsupported_provider:{provider}")
