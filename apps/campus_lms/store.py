import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from apps.campus_lms.seed_data import INITIAL_WEEK, build_seed_records
from backend.app.env_config import (
    get_demo_password,
    get_login_lockout_minutes,
    get_login_max_failures,
    get_runtime_data_dir,
    get_session_ttl_hours,
    is_ephemeral_vercel_runtime,
    sign_stateless_session_id,
    verify_stateless_session_id,
)
from backend.app.wellbeing.security import hash_password, verify_password

_CACHED_PW_TEXT: str | None = None
_CACHED_PW_HASH: str | None = None


def get_cached_demo_password_hash() -> str:
    global _CACHED_PW_TEXT, _CACHED_PW_HASH
    pw = get_demo_password()
    if _CACHED_PW_HASH is None or _CACHED_PW_TEXT != pw:
        _CACHED_PW_TEXT = pw
        _CACHED_PW_HASH = hash_password(pw)
    return _CACHED_PW_HASH


def default_db_path() -> Path:
    env_path = os.environ.get("CAMPUS_LMS_DB_PATH")
    if env_path:
        return Path(env_path)
    return get_runtime_data_dir() / "campus_lms.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CampusLmsStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()
        if self.is_empty():
            self.reset_and_seed()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS students (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS courses (
                    id TEXT PRIMARY KEY,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    instructor TEXT NOT NULL,
                    term TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS enrollments (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    enrolled_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS assessments (
                    id TEXT PRIMARY KEY,
                    course_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    weight_pct REAL NOT NULL,
                    max_score REAL NOT NULL,
                    week INTEGER NOT NULL,
                    published_at TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    topic_tags_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS submissions (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    assessment_id TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    score REAL,
                    max_score REAL NOT NULL,
                    graded_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attendance (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    session_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS weekly_activity (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    week_index INTEGER NOT NULL,
                    week_start TEXT NOT NULL,
                    event_count INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS oauth_codes (
                    code TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    redirect_uri TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    token TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clock_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    current_week INTEGER NOT NULL,
                    webhook_paused INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS pending_week_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    week INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    emitted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS webhook_deliveries (
                    id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    target_url TEXT NOT NULL,
                    status_code INTEGER,
                    detail TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS desk_requests (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    department TEXT NOT NULL,
                    category TEXT NOT NULL,
                    status TEXT NOT NULL,
                    assignee TEXT NOT NULL DEFAULT 'Unassigned',
                    created_at TEXT NOT NULL,
                    first_response_at TEXT,
                    updated_at TEXT NOT NULL,
                    redirected_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS desk_request_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    department TEXT NOT NULL,
                    detail TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS campus_accounts (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    department TEXT,
                    password_hash TEXT NOT NULL,
                    api_token TEXT UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS campus_sessions (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    department TEXT,
                    csrf_token TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    revoked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS campus_login_attempts (
                    email TEXT PRIMARY KEY,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    locked_until TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS campus_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sub_stu ON submissions(student_id);
                CREATE INDEX IF NOT EXISTS idx_att_stu ON attendance(student_id);
                CREATE INDEX IF NOT EXISTS idx_act_stu ON weekly_activity(student_id);
                CREATE INDEX IF NOT EXISTS idx_ass_cid ON assessments(course_id);
                CREATE INDEX IF NOT EXISTS idx_desk_stu ON desk_requests(student_id);
                """
            )
            for alter_sql in (
                "ALTER TABLE clock_state ADD COLUMN webhook_paused INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE webhook_deliveries ADD COLUMN payload_json TEXT NOT NULL DEFAULT '{}'",
            ):
                try:
                    conn.execute(alter_sql)
                except sqlite3.OperationalError:
                    pass

    def is_empty(self) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM students").fetchone()
            return row["cnt"] == 0

    def reset_and_seed(self) -> None:
        data = build_seed_records()
        with self.connect() as conn:
            for table in (
                "students",
                "courses",
                "enrollments",
                "assessments",
                "submissions",
                "attendance",
                "weekly_activity",
                "oauth_codes",
                "oauth_tokens",
                "clock_state",
                "pending_week_events",
                "webhook_deliveries",
                "desk_request_events",
                "desk_requests",
                "campus_sessions",
                "campus_login_attempts",
                "campus_audit_log",
                "campus_accounts",
            ):
                conn.execute(f"DELETE FROM {table}")

            conn.executemany(
                "INSERT INTO students (id, name, email) VALUES (:id, :name, :email)",
                data["students"],
            )
            conn.executemany(
                "INSERT INTO courses (id, code, name, instructor, term) VALUES (:id, :code, :name, :instructor, :term)",
                data["courses"],
            )
            conn.executemany(
                "INSERT INTO enrollments (id, student_id, course_id, enrolled_at) VALUES (:id, :student_id, :course_id, :enrolled_at)",
                data["enrollments"],
            )
            conn.executemany(
                "INSERT INTO assessments (id, course_id, title, weight_pct, max_score, week, published_at, due_at, topic_tags_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        a["id"],
                        a["course_id"],
                        a["title"],
                        a["weight_pct"],
                        a["max_score"],
                        a["week"],
                        a["published_at"],
                        a["due_at"],
                        json.dumps(a["topic_tags"]),
                    )
                    for a in data["assessments"]
                ],
            )
            conn.executemany(
                "INSERT INTO submissions (id, student_id, course_id, assessment_id, submitted_at, score, max_score, graded_at, updated_at) VALUES (:id, :student_id, :course_id, :assessment_id, :submitted_at, :score, :max_score, :graded_at, :updated_at)",
                data["submissions"],
            )
            conn.executemany(
                "INSERT INTO attendance (id, student_id, course_id, session_id, session_at, status, updated_at) VALUES (:id, :student_id, :course_id, :session_id, :session_at, :status, :updated_at)",
                data["attendance"],
            )
            conn.executemany(
                "INSERT INTO weekly_activity (id, student_id, course_id, week_index, week_start, event_count, updated_at) VALUES (:id, :student_id, :course_id, :week_index, :week_start, :event_count, :updated_at)",
                data["activity"],
            )
            conn.execute("INSERT INTO clock_state (id, current_week, webhook_paused) VALUES (1, ?, 0)", (INITIAL_WEEK,))
            for week_num, events in data["pending_week_events"].items():
                for ev in events:
                    conn.execute(
                        "INSERT INTO pending_week_events (week, payload_json, emitted) VALUES (?, ?, 0)",
                        (week_num, json.dumps(ev)),
                    )
            conn.executemany(
                "INSERT INTO desk_requests (id, student_id, department, category, status, assignee, created_at, first_response_at, updated_at, redirected_count) VALUES (:id, :student_id, :department, :category, :status, :assignee, :created_at, :first_response_at, :updated_at, :redirected_count)",
                data["desk_requests"],
            )
            conn.executemany(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (:request_id, :event_type, :occurred_at, :department, :detail)",
                data["desk_request_events"],
            )
            pw_hash = get_cached_demo_password_hash()
            for aid, email, name, role, dept in data.get("staff_accounts", []):
                conn.execute(
                    "INSERT INTO campus_accounts (id, email, name, role, department, password_hash, api_token) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (aid, email.lower(), name, role, dept, pw_hash, f"tok_{aid}"),
                )
            for s in data["students"]:
                conn.execute(
                    "INSERT INTO campus_accounts (id, email, name, role, department, password_hash, api_token) VALUES (?, ?, ?, 'student', NULL, ?, ?)",
                    (s["id"], s["email"].lower(), s["name"], pw_hash, f"tok_{s['id']}"),
                )

    def get_students(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT id, name, email FROM students ORDER BY id").fetchall()
            return [dict(r) for r in rows]

    def get_courses(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT id, code, name, instructor, term FROM courses ORDER BY id").fetchall()
            return [dict(r) for r in rows]

    def get_all_assessments(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, course_id, title, weight_pct, max_score, week, published_at, due_at, topic_tags_json FROM assessments ORDER BY due_at"
            ).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                item["topic_tags"] = json.loads(item.pop("topic_tags_json"))
                result.append(item)
            return result

    def create_auth_code(self, student_id: str, scopes: list[str], redirect_uri: str, state: str) -> str:
        code = f"code_{secrets.token_urlsafe(24)}"
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO oauth_codes (code, student_id, scopes_json, redirect_uri, state, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (code, student_id, json.dumps(scopes), redirect_uri, state, utc_now_iso()),
            )
        return code

    def exchange_code(self, code: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM oauth_codes WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM oauth_codes WHERE code = ?", (code,))
            token = f"lms_tok_{secrets.token_urlsafe(32)}"
            conn.execute(
                "INSERT INTO oauth_tokens (token, student_id, scopes_json, revoked, created_at) VALUES (?, ?, ?, 0, ?)",
                (token, row["student_id"], row["scopes_json"], utc_now_iso()),
            )
            return {
                "access_token": token,
                "token_type": "bearer",
                "student_id": row["student_id"],
                "scopes": json.loads(row["scopes_json"]),
            }

    def issue_direct_token(self, student_id: str, scopes: list[str]) -> dict[str, Any]:
        token = f"lms_tok_{secrets.token_urlsafe(32)}"
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO oauth_tokens (token, student_id, scopes_json, revoked, created_at) VALUES (?, ?, ?, 0, ?)",
                (token, student_id, json.dumps(scopes), utc_now_iso()),
            )
        return {
            "access_token": token,
            "token_type": "bearer",
            "student_id": student_id,
            "scopes": scopes,
        }

    def validate_token(self, token: str, required_scope: str | None = None) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT token, student_id, scopes_json, revoked FROM oauth_tokens WHERE token = ?",
                (token,),
            ).fetchone()
            if not row or row["revoked"]:
                return None
            scopes = json.loads(row["scopes_json"])
            if required_scope and required_scope not in scopes:
                return None
            return {"student_id": row["student_id"], "scopes": scopes}

    def revoke_token(self, token: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("UPDATE oauth_tokens SET revoked = 1 WHERE token = ?", (token,))
            return cur.rowcount > 0

    def list_student_courses(self, student_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.code, c.name, c.instructor, c.term, e.enrolled_at
                FROM courses c
                JOIN enrollments e ON e.course_id = c.id
                WHERE e.student_id = ?
                ORDER BY c.id
                """,
                (student_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_course_assignments(self, course_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, course_id, title, weight_pct, max_score, week, published_at, due_at, topic_tags_json FROM assessments WHERE course_id = ? ORDER BY due_at",
                (course_id,),
            ).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                item["topic_tags"] = json.loads(item.pop("topic_tags_json"))
                result.append(item)
            return result

    def list_submissions(
        self, student_id: str, since: str | None = None, page: int = 1, page_size: int = 20
    ) -> dict[str, Any]:
        offset = max(0, (page - 1) * page_size)
        with self.connect() as conn:
            params: list[Any] = [student_id]
            where = "WHERE s.student_id = ?"
            if since:
                where += " AND s.updated_at > ?"
                params.append(since)
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM submissions s {where}", params
            ).fetchone()
            total = total_row["cnt"]
            rows = conn.execute(
                f"""
                SELECT s.*, a.due_at, a.title AS assessment_title, a.weight_pct
                FROM submissions s
                JOIN assessments a ON a.id = s.assessment_id
                {where}
                ORDER BY s.updated_at ASC, s.id ASC
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, offset],
            ).fetchall()
            items = [dict(r) for r in rows]
            has_next = offset + len(items) < total
            next_cursor = items[-1]["updated_at"] if items else since
            return {
                "items": items,
                "page": page,
                "page_size": page_size,
                "total": total,
                "next_page": page + 1 if has_next else None,
                "cursor": next_cursor,
            }

    def list_attendance(
        self, student_id: str, since: str | None = None, page: int = 1, page_size: int = 50
    ) -> dict[str, Any]:
        offset = max(0, (page - 1) * page_size)
        with self.connect() as conn:
            params: list[Any] = [student_id]
            where = "WHERE student_id = ?"
            if since:
                where += " AND updated_at > ?"
                params.append(since)
            total = conn.execute(f"SELECT COUNT(*) AS cnt FROM attendance {where}", params).fetchone()["cnt"]
            rows = conn.execute(
                f"SELECT * FROM attendance {where} ORDER BY updated_at ASC, id ASC LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()
            items = [dict(r) for r in rows]
            has_next = offset + len(items) < total
            next_cursor = items[-1]["updated_at"] if items else since
            return {
                "items": items,
                "page": page,
                "page_size": page_size,
                "total": total,
                "next_page": page + 1 if has_next else None,
                "cursor": next_cursor,
            }

    def list_weekly_activity(self, student_id: str, since: str | None = None) -> dict[str, Any]:
        with self.connect() as conn:
            params: list[Any] = [student_id]
            where = "WHERE student_id = ?"
            if since:
                where += " AND updated_at > ?"
                params.append(since)
            rows = conn.execute(
                f"SELECT * FROM weekly_activity {where} ORDER BY week_index ASC, course_id ASC",
                params,
            ).fetchall()
            items = [dict(r) for r in rows]
            next_cursor = items[-1]["updated_at"] if items else since
            return {"items": items, "cursor": next_cursor}

    def record_score(self, student_id: str, assessment_id: str, score: float) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            a = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
            if not a:
                raise ValueError("assessment_not_found")
            sub = conn.execute(
                "SELECT * FROM submissions WHERE student_id = ? AND assessment_id = ?",
                (student_id, assessment_id),
            ).fetchone()
            if sub:
                conn.execute(
                    "UPDATE submissions SET score = ?, graded_at = ?, updated_at = ? WHERE id = ?",
                    (score, now, now, sub["id"]),
                )
                sub_id = sub["id"]
            else:
                sub_id = f"sub-{student_id}-{assessment_id}"
                conn.execute(
                    "INSERT INTO submissions (id, student_id, course_id, assessment_id, submitted_at, score, max_score, graded_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (sub_id, student_id, a["course_id"], assessment_id, now, score, a["max_score"], now, now),
                )
            return {
                "event_type": "score_posted",
                "id": sub_id,
                "student_id": student_id,
                "course_id": a["course_id"],
                "assessment_id": assessment_id,
                "score": score,
                "max_score": a["max_score"],
                "graded_at": now,
                "due_at": a["due_at"],
                "weight_pct": a["weight_pct"],
            }

    def _record_submission_with_conn(
        self, conn: sqlite3.Connection, student_id: str, assessment_id: str, submitted_at: str | None = None
    ) -> dict[str, Any]:
        now = submitted_at or utc_now_iso()
        a = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
        if not a:
            raise ValueError("assessment_not_found")
        sub_id = f"sub-{student_id}-{assessment_id}"
        existing = conn.execute("SELECT * FROM submissions WHERE id = ?", (sub_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE submissions SET submitted_at = ?, updated_at = ? WHERE id = ?",
                (now, utc_now_iso(), sub_id),
            )
        else:
            conn.execute(
                "INSERT INTO submissions (id, student_id, course_id, assessment_id, submitted_at, score, max_score, graded_at, updated_at) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, ?)",
                (sub_id, student_id, a["course_id"], assessment_id, now, a["max_score"], utc_now_iso()),
            )
        return {
            "event_type": "submission_recorded",
            "id": sub_id,
            "student_id": student_id,
            "course_id": a["course_id"],
            "assessment_id": assessment_id,
            "submitted_at": now,
            "due_at": a["due_at"],
            "weight_pct": a["weight_pct"],
        }

    def record_submission(self, student_id: str, assessment_id: str, submitted_at: str | None = None) -> dict[str, Any]:
        with self.connect() as conn:
            return self._record_submission_with_conn(conn, student_id, assessment_id, submitted_at)

    def record_attendance(self, student_id: str, course_id: str, session_id: str, status: str) -> dict[str, Any]:
        now = utc_now_iso()
        att_id = f"att-{student_id}-{session_id}"
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM attendance WHERE id = ?", (att_id,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE attendance SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, att_id),
                )
            else:
                conn.execute(
                    "INSERT INTO attendance (id, student_id, course_id, session_id, session_at, status, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (att_id, student_id, course_id, session_id, now, status, now),
                )
        return {
            "event_type": "attendance_recorded",
            "id": att_id,
            "student_id": student_id,
            "course_id": course_id,
            "session_id": session_id,
            "session_at": now,
            "status": status,
        }

    def get_current_week(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT current_week FROM clock_state WHERE id = 1").fetchone()
            return int(row["current_week"]) if row else INITIAL_WEEK

    def advance_week(self) -> tuple[int, list[dict[str, Any]]]:
        with self.connect() as conn:
            cur = self.get_current_week()
            next_week = cur + 1
            conn.execute("UPDATE clock_state SET current_week = ? WHERE id = 1", (next_week,))
            rows = conn.execute(
                "SELECT id, payload_json FROM pending_week_events WHERE week = ? AND emitted = 0 ORDER BY id",
                (next_week,),
            ).fetchall()
            emitted_payloads: list[dict[str, Any]] = []
            for r in rows:
                ev = json.loads(r["payload_json"])
                etype = ev["event_type"]
                now = utc_now_iso()
                if etype == "submission_recorded":
                    res = self._record_submission_with_conn(conn, ev["student_id"], ev["assessment_id"], ev["submitted_at"])
                    emitted_payloads.append(res)
                elif etype == "score_posted":
                    a = conn.execute("SELECT * FROM assessments WHERE id = ?", (ev["assessment_id"],)).fetchone()
                    sub = conn.execute(
                        "SELECT * FROM submissions WHERE student_id = ? AND assessment_id = ?",
                        (ev["student_id"], ev["assessment_id"]),
                    ).fetchone()
                    raw_graded = ev.get("graded_at", now)
                    now_dt = datetime.now(timezone.utc) + timedelta(seconds=5 * len(emitted_payloads) + 5)
                    graded_at = max(raw_graded, now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
                    if sub:
                        conn.execute(
                            "UPDATE submissions SET score = ?, graded_at = ?, updated_at = ? WHERE id = ?",
                            (ev["score"], graded_at, now, sub["id"]),
                        )
                        sub_id = sub["id"]
                    else:
                        sub_id = f"sub-{ev['student_id']}-{ev['assessment_id']}"
                        conn.execute(
                            "INSERT INTO submissions (id, student_id, course_id, assessment_id, submitted_at, score, max_score, graded_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (sub_id, ev["student_id"], ev["course_id"], ev["assessment_id"], graded_at, ev["score"], ev["max_score"], graded_at, now),
                        )
                    emitted_payloads.append(
                        {
                            "event_type": "score_posted",
                            "id": sub_id,
                            "student_id": ev["student_id"],
                            "course_id": ev["course_id"],
                            "assessment_id": ev["assessment_id"],
                            "score": ev["score"],
                            "max_score": ev["max_score"],
                            "graded_at": graded_at,
                            "due_at": a["due_at"] if a else graded_at,
                            "weight_pct": a["weight_pct"] if a else 10.0,
                        }
                    )
                elif etype == "activity_recorded":
                    act_id = f"act-{ev['student_id']}-{ev['course_id']}-w{ev['week_index']}"
                    conn.execute(
                        "INSERT OR REPLACE INTO weekly_activity (id, student_id, course_id, week_index, week_start, event_count, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (act_id, ev["student_id"], ev["course_id"], ev["week_index"], ev["week_start"], ev["event_count"], now),
                    )
                    emitted_payloads.append(
                        {
                            "event_type": "activity_recorded",
                            "id": act_id,
                            "student_id": ev["student_id"],
                            "course_id": ev["course_id"],
                            "week_index": ev["week_index"],
                            "week_start": ev["week_start"],
                            "event_count": ev["event_count"],
                        }
                    )
                conn.execute("UPDATE pending_week_events SET emitted = 1 WHERE id = ?", (r["id"],))
            return next_week, emitted_payloads

    def is_webhook_paused(self) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT webhook_paused FROM clock_state WHERE id = 1").fetchone()
            return bool(row["webhook_paused"]) if row else False

    def set_webhook_paused(self, paused: bool) -> bool:
        with self.connect() as conn:
            conn.execute("UPDATE clock_state SET webhook_paused = ? WHERE id = 1", (1 if paused else 0,))
        return paused

    def log_webhook_delivery(
        self,
        delivery_id: str,
        event_type: str,
        target_url: str,
        status_code: int | None,
        detail: str,
        payload_json: str = "{}",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO webhook_deliveries (id, event_type, target_url, status_code, detail, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (delivery_id, event_type, target_url, status_code, detail, payload_json, utc_now_iso()),
            )

    def get_webhook_delivery(self, delivery_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM webhook_deliveries WHERE id = ?", (delivery_id,)).fetchone()
            return dict(row) if row else None

    def get_desk_manager_insights(self, min_cell_size: int = 5) -> dict[str, Any]:
        from backend.app.wellbeing.config import load_desks_config

        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM desk_requests").fetchall()
        by_dept: dict[str, list[dict[str, Any]]] = {}
        for d_cfg in load_desks_config():
            by_dept.setdefault(str(d_cfg["department"]), [])
        all_days: list[float] = []
        now_dt = datetime.now(timezone.utc)
        for r in rows:
            d = dict(r)
            by_dept.setdefault(d["department"], []).append(d)
            if d["first_response_at"]:
                c_dt = datetime.fromisoformat(d["created_at"].replace("Z", "+00:00"))
                f_dt = datetime.fromisoformat(d["first_response_at"].replace("Z", "+00:00"))
                all_days.append(max(0.1, (f_dt - c_dt).total_seconds() / 86400.0))

        breakdown = []
        all_desks_status = []
        suppressed = 0
        weekly_counts: dict[str, int] = {}
        for r in rows:
            c_dt = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
            wk_key = c_dt.strftime("%Y-W%W")
            weekly_counts[wk_key] = weekly_counts.get(wk_key, 0) + 1
        for dept, items in sorted(by_dept.items()):
            if len(items) < min_cell_size:
                suppressed += 1
                all_desks_status.append(
                    {
                        "department": dept,
                        "suppressed": True,
                        "request_count": None,
                        "display_note": "Not enough requests to show",
                    }
                )
                continue
            d_days = []
            close_days = []
            open_over_7d = 0
            redirected = 0
            closure_counts = {"yes": 0, "partly": 0, "no": 0}
            for it in items:
                c_dt = datetime.fromisoformat(it["created_at"].replace("Z", "+00:00"))
                if it["first_response_at"]:
                    f_dt = datetime.fromisoformat(it["first_response_at"].replace("Z", "+00:00"))
                    d_days.append(max(0.1, (f_dt - c_dt).total_seconds() / 86400.0))
                if it["status"] == "resolved":
                    u_dt = datetime.fromisoformat(it["updated_at"].replace("Z", "+00:00"))
                    close_days.append(max(0.1, (u_dt - c_dt).total_seconds() / 86400.0))
                elif (now_dt - c_dt).total_seconds() / 86400.0 > 7.0:
                    open_over_7d += 1
                if int(it["redirected_count"]) > 0:
                    redirected += 1
                ans = str(it.get("closure_outcome") or "").lower()
                if ans in closure_counts:
                    closure_counts[ans] += 1
            row_obj = {
                "department": dept,
                "suppressed": False,
                "request_count": len(items),
                "open_count": sum(1 for it in items if it["status"] != "resolved"),
                "open_over_7_days_count": open_over_7d,
                "redirect_rate_pct": round((redirected / len(items)) * 100.0, 1),
                "median_first_response_days": round(float(np.median(d_days)), 1) if len(d_days) >= min_cell_size else None,
                "median_close_days": round(float(np.median(close_days)), 1) if len(close_days) >= min_cell_size else None,
                "closure_counts": closure_counts,
                "display_note": None,
            }
            breakdown.append(row_obj)
            all_desks_status.append(row_obj)
        weekly_volume = [
            {"week": wk, "count": cnt if cnt >= min_cell_size else None, "suppressed": cnt < min_cell_size}
            for wk, cnt in sorted(weekly_counts.items())
        ]
        return {
            "min_cell_size": min_cell_size,
            "total_requests": len(rows) if len(rows) >= min_cell_size else None,
            "suppressed_departments": suppressed,
            "overall_median_first_response_days": round(float(np.median(all_days)), 1) if len(all_days) >= min_cell_size else None,
            "breakdown": breakdown,
            "all_desks_status": all_desks_status,
            "weekly_volume": weekly_volume,
        }

    def list_webhook_deliveries(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_pending_ungraded_submissions(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT s.student_id, st.name AS student_name, s.course_id, c.name AS course_name,
                       s.assessment_id, a.title AS assessment_title, a.max_score, s.score, s.submitted_at
                FROM submissions s
                JOIN students st ON st.id = s.student_id
                JOIN courses c ON c.id = s.course_id
                JOIN assessments a ON a.id = s.assessment_id
                ORDER BY CASE WHEN s.score IS NULL THEN 0 ELSE 1 END, s.student_id, a.due_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def list_desk_requests(
        self,
        student_id: str | None = None,
        since: str | None = None,
        department: str | None = None,
        status: str | None = None,
        category: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        offset = max(0, (page - 1) * page_size)
        with self.connect() as conn:
            clauses: list[str] = []
            params: list[Any] = []
            if student_id:
                clauses.append("r.student_id = ?")
                params.append(student_id)
            if since:
                clauses.append("r.updated_at > ?")
                params.append(since)
            if department:
                clauses.append("r.department = ?")
                params.append(department)
            if status:
                clauses.append("r.status = ?")
                params.append(status)
            if category:
                clauses.append("r.category = ?")
                params.append(category)
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            total = conn.execute(f"SELECT COUNT(*) AS cnt FROM desk_requests r {where}", params).fetchone()["cnt"]
            rows = conn.execute(
                f"""
                SELECT r.*, st.name AS student_name
                FROM desk_requests r
                JOIN students st ON st.id = r.student_id
                {where}
                ORDER BY r.updated_at ASC, r.id ASC
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, offset],
            ).fetchall()
            items = []
            now_dt = datetime.now(timezone.utc)
            for r in rows:
                item = dict(r)
                try:
                    c_dt = datetime.fromisoformat(str(item["created_at"]).replace("Z", "+00:00"))
                    item["days_open"] = max(0, int((now_dt - c_dt).total_seconds() // 86400))
                except Exception:
                    item["days_open"] = None
                item["exceeded_typical"] = bool(item["days_open"] is not None and item["days_open"] > 7)
                items.append(item)
            has_next = offset + len(items) < total
            next_cursor = items[-1]["updated_at"] if items else since
            return {
                "items": items,
                "page": page,
                "page_size": page_size,
                "total": total,
                "next_page": page + 1 if has_next else None,
                "cursor": next_cursor,
            }

    def assign_desk_request(self, request_id: str, assignee: str) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone()
            if not row:
                raise ValueError("desk_request_not_found")
            conn.execute(
                "UPDATE desk_requests SET assignee = ?, updated_at = ? WHERE id = ?",
                (assignee, now, request_id),
            )
            conn.execute(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (?, ?, ?, ?, ?)",
                (request_id, "assigned", now, row["department"], f"Assigned to {assignee}."),
            )
            updated = dict(conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone())
            updated["event_type"] = "request_status_changed"
            updated["detail"] = f"Assigned to {assignee}."
            return updated

    def update_desk_request_status(self, request_id: str, status: str, detail: str = "") -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone()
            if not row:
                raise ValueError("desk_request_not_found")
            first_resp = row["first_response_at"]
            if first_resp is None and status in ("in_progress", "responded", "resolved"):
                first_resp = now
            conn.execute(
                "UPDATE desk_requests SET status = ?, first_response_at = ?, updated_at = ? WHERE id = ?",
                (status, first_resp, now, request_id),
            )
            note = detail.strip() or f"Status updated to {status} by {row['department']}."
            conn.execute(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (?, ?, ?, ?, ?)",
                (request_id, "status_changed", now, row["department"], note),
            )
            updated = dict(conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone())
            updated["event_type"] = "request_status_changed"
            updated["detail"] = note
            return updated

    def redirect_desk_request(self, request_id: str, department: str, detail: str = "") -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone()
            if not row:
                raise ValueError("desk_request_not_found")
            old_dept = row["department"]
            new_cnt = int(row["redirected_count"]) + 1
            conn.execute(
                "UPDATE desk_requests SET department = ?, redirected_count = ?, updated_at = ? WHERE id = ?",
                (department, new_cnt, now, request_id),
            )
            note = detail.strip() or f"Redirected from {old_dept} to {department}."
            conn.execute(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (?, ?, ?, ?, ?)",
                (request_id, "redirected", now, department, note),
            )
            updated = dict(conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone())
            updated["event_type"] = "request_status_changed"
            updated["detail"] = note
            return updated

    def record_desk_followup(self, request_id: str, detail: str = "") -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone()
            if not row:
                raise ValueError("desk_request_not_found")
            conn.execute("UPDATE desk_requests SET updated_at = ? WHERE id = ?", (now, request_id))
            note = detail.strip() or f"Follow-up recorded on {row['department']} queue."
            conn.execute(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (?, ?, ?, ?, ?)",
                (request_id, "followup", now, row["department"], note),
            )
            updated = dict(conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone())
            updated["event_type"] = "request_followup"
            updated["detail"] = note
            return updated

    def upsert_desk_request(
        self,
        request_id: str,
        student_id: str,
        department: str,
        category: str,
        status: str,
        created_at: str | None = None,
        detail: str = "",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        c_at = created_at or now
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone()
            if row:
                conn.execute(
                    "UPDATE desk_requests SET department = ?, category = ?, status = ?, updated_at = ? WHERE id = ?",
                    (department, category, status, now, request_id),
                )
            else:
                conn.execute(
                    "INSERT INTO desk_requests (id, student_id, department, category, status, assignee, created_at, first_response_at, updated_at, redirected_count) VALUES (?, ?, ?, ?, ?, 'Unassigned', ?, NULL, ?, 0)",
                    (request_id, student_id, department, category, status, c_at, now),
                )
            conn.execute(
                "INSERT INTO desk_request_events (request_id, event_type, occurred_at, department, detail) VALUES (?, ?, ?, ?, ?)",
                (
                    request_id,
                    "student_update" if row else "created",
                    now,
                    department,
                    detail.strip() or f"Student request synced to {department}.",
                ),
            )
            return dict(conn.execute("SELECT * FROM desk_requests WHERE id = ?", (request_id,)).fetchone())

    def record_campus_audit(self, actor: str, action: str, target: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                (actor[:120], action[:120], target[:160], utc_now_iso()),
            )

    def list_campus_audit_log(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, actor, action, target, at FROM campus_audit_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_campus_accounts(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, email, name, role, department FROM campus_accounts ORDER BY role, id"
            ).fetchall()
            return [dict(r) for r in rows]

    def authenticate_campus_user(self, email: str, password: str) -> tuple[str, dict[str, Any] | None]:
        norm_email = email.strip().lower()
        now_dt = datetime.now(timezone.utc)
        now_iso = utc_now_iso()
        max_failures = get_login_max_failures()
        lockout_minutes = get_login_lockout_minutes()

        with self.connect() as conn:
            attempt = conn.execute(
                "SELECT email, failed_count, locked_until FROM campus_login_attempts WHERE email = ?",
                (norm_email,),
            ).fetchone()
            if attempt and attempt["locked_until"]:
                locked_dt = datetime.fromisoformat(attempt["locked_until"].replace("Z", "+00:00"))
                if locked_dt > now_dt:
                    conn.execute(
                        "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                        (f"email:{norm_email}", "login_locked", "campus_portal", now_iso),
                    )
                    return "locked", None
                conn.execute(
                    "UPDATE campus_login_attempts SET failed_count = 0, locked_until = NULL, updated_at = ? WHERE email = ?",
                    (now_iso, norm_email),
                )

            acc = conn.execute("SELECT * FROM campus_accounts WHERE email = ?", (norm_email,)).fetchone()
            if not acc or not verify_password(acc["password_hash"], password):
                new_cnt = (int(attempt["failed_count"]) + 1) if attempt else 1
                locked_iso = (
                    (now_dt + timedelta(minutes=lockout_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if new_cnt >= max_failures
                    else None
                )
                if attempt:
                    conn.execute(
                        "UPDATE campus_login_attempts SET failed_count = ?, locked_until = ?, updated_at = ? WHERE email = ?",
                        (new_cnt, locked_iso, now_iso, norm_email),
                    )
                else:
                    conn.execute(
                        "INSERT INTO campus_login_attempts (email, failed_count, locked_until, updated_at) VALUES (?, ?, ?, ?)",
                        (norm_email, new_cnt, locked_iso, now_iso),
                    )
                action_name = "login_locked" if locked_iso else "login_failed"
                conn.execute(
                    "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                    (f"email:{norm_email}", action_name, "campus_portal", now_iso),
                )
                return ("locked" if locked_iso else "invalid"), None

            if acc["role"] == "student":
                conn.execute(
                    "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                    (f"student:{acc['id']}", "login_role_rejected", "campus_portal", now_iso),
                )
                return "student_rejected", None

            conn.execute(
                "UPDATE campus_login_attempts SET failed_count = 0, locked_until = NULL, updated_at = ? WHERE email = ?",
                (now_iso, norm_email),
            )
            conn.execute(
                "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                (f"{acc['role']}:{acc['id']}", "login_success", "campus_portal", now_iso),
            )
            user_dict = dict(acc)
            user_dict.pop("password_hash", None)
            return "ok", user_dict

    def create_campus_session(self, account: dict[str, Any]) -> dict[str, Any]:
        now_dt = datetime.now(timezone.utc)
        ttl_h = get_session_ttl_hours()
        exp_dt = now_dt + timedelta(hours=ttl_h)
        csrf_tok = secrets.token_urlsafe(24)
        if is_ephemeral_vercel_runtime():
            sess_id = sign_stateless_session_id(account["id"], int(exp_dt.timestamp()), csrf_tok)
        else:
            sess_id = f"csess_{secrets.token_urlsafe(32)}"
        created = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        expires = exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO campus_sessions (id, account_id, role, department, csrf_token, created_at, expires_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (sess_id, account["id"], account["role"], account.get("department"), csrf_tok, created, expires),
            )
        return {
            "id": sess_id,
            "account_id": account["id"],
            "role": account["role"],
            "department": account.get("department"),
            "csrf_token": csrf_tok,
            "expires_at": expires,
        }

    def resolve_campus_session(
        self,
        session_id: str | None,
        method: str = "GET",
        csrf_val: str | None = None,
        enforce_csrf: bool = True,
    ) -> tuple[str, dict[str, Any] | None]:
        if not session_id:
            return "missing", None
        with self.connect() as conn:
            sess = conn.execute("SELECT * FROM campus_sessions WHERE id = ?", (session_id,)).fetchone()
            if sess is None and is_ephemeral_vercel_runtime():
                verified = verify_stateless_session_id(session_id)
                if verified is None:
                    return "invalid", None
                account_id, exp_epoch, csrf_token = verified
                if exp_epoch <= int(datetime.now(timezone.utc).timestamp()):
                    return "expired", None
                if enforce_csrf and method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                    if not csrf_val or not hmac.compare_digest(csrf_val, csrf_token):
                        return "csrf_invalid", None
                acc = conn.execute(
                    "SELECT id, email, name, role, department FROM campus_accounts WHERE id = ?",
                    (account_id,),
                ).fetchone()
                if not acc:
                    return "invalid", None
                out = dict(acc)
                out["csrf_token"] = csrf_token
                return "ok", out
            if not sess or sess["revoked_at"] is not None:
                return "invalid", None
            exp_dt = datetime.fromisoformat(sess["expires_at"].replace("Z", "+00:00"))
            if exp_dt <= datetime.now(timezone.utc):
                return "expired", None
            if enforce_csrf and method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                if not csrf_val or not hmac.compare_digest(csrf_val, sess["csrf_token"]):
                    return "csrf_invalid", None
            acc = conn.execute(
                "SELECT id, email, name, role, department FROM campus_accounts WHERE id = ?",
                (sess["account_id"],),
            ).fetchone()
            if not acc:
                return "invalid", None
            out = dict(acc)
            out["csrf_token"] = sess["csrf_token"]
            return "ok", out

    def revoke_campus_session(self, session_id: str | None) -> None:
        if not session_id:
            return
        now_iso = utc_now_iso()
        with self.connect() as conn:
            sess = conn.execute("SELECT account_id, role, revoked_at FROM campus_sessions WHERE id = ?", (session_id,)).fetchone()
            if sess and sess["revoked_at"] is None:
                conn.execute("UPDATE campus_sessions SET revoked_at = ? WHERE id = ?", (now_iso, session_id))
                conn.execute(
                    "INSERT INTO campus_audit_log (actor, action, target, at) VALUES (?, ?, ?, ?)",
                    (f"{sess['role']}:{sess['account_id']}", "logout", "campus_portal", now_iso),
                )

    def resolve_campus_api_token(self, token: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            acc = conn.execute(
                "SELECT id, email, name, role, department, api_token FROM campus_accounts WHERE api_token = ?",
                (token.strip(),),
            ).fetchone()
            return dict(acc) if acc else None

    def get_campus_account_token(self, account_id: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT api_token FROM campus_accounts WHERE id = ?", (account_id,)).fetchone()
            return str(row["api_token"]) if row else None

    def list_oauth_grants(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT t.token, t.student_id, st.name AS student_name, t.scopes_json, t.created_at, t.revoked
                FROM oauth_tokens t
                LEFT JOIN students st ON st.id = t.student_id
                ORDER BY t.created_at DESC
                """
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["scopes"] = json.loads(d.pop("scopes_json") or "[]")
                d["token_preview"] = f"{d['token'][:10]}..."
                out.append(d)
            return out

    def upsert_campus_user(
        self,
        email: str,
        name: str,
        role: str,
        department: str | None = None,
    ) -> dict[str, Any]:
        norm_email = email.strip().lower()
        clean_dept = department.strip() if department else None
        pw_hash = get_cached_demo_password_hash()
        with self.connect() as conn:
            existing = conn.execute("SELECT id FROM campus_accounts WHERE email = ?", (norm_email,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE campus_accounts SET name = ?, role = ?, department = ? WHERE id = ?",
                    (name.strip(), role.strip(), clean_dept, existing["id"]),
                )
                uid = existing["id"]
            else:
                uid = f"user_{secrets.token_hex(4)}"
                conn.execute(
                    "INSERT INTO campus_accounts (id, email, name, role, department, password_hash, api_token) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (uid, norm_email, name.strip(), role.strip(), clean_dept, pw_hash, f"tok_{uid}"),
                )
            row = conn.execute(
                "SELECT id, email, name, role, department FROM campus_accounts WHERE id = ?",
                (uid,),
            ).fetchone()
            return dict(row)

    def get_instructor_overview(self, instructor_name: str | None = None) -> dict[str, Any]:
        with self.connect() as conn:
            courses = conn.execute("SELECT * FROM courses ORDER BY id").fetchall()
            my_courses = [dict(c) for c in courses if not instructor_name or c["instructor"] == instructor_name]
            if not my_courses:
                my_courses = [dict(c) for c in courses]
            cids = [c["id"] for c in my_courses]
            ph = ",".join("?" for _ in cids)
            assignments = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM assessments WHERE course_id IN ({ph}) ORDER BY due_at",
                    cids,
                ).fetchall()
            ]
            gradebook = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT s.student_id, st.name AS student_name, s.course_id, a.title AS assessment_title,
                           s.score, a.max_score, s.submitted_at, s.graded_at
                    FROM submissions s
                    JOIN students st ON st.id = s.student_id
                    JOIN assessments a ON a.id = s.assessment_id
                    WHERE s.course_id IN ({ph})
                    ORDER BY s.graded_at DESC, s.submitted_at DESC
                    LIMIT 40
                    """,
                    cids,
                ).fetchall()
            ]
            attendance_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT att.student_id, st.name AS student_name, att.course_id, att.session_id,
                           att.session_at, att.status
                    FROM attendance att
                    JOIN students st ON st.id = att.student_id
                    WHERE att.course_id IN ({ph})
                    ORDER BY att.session_at DESC
                    LIMIT 30
                    """,
                    cids,
                ).fetchall()
            ]
            activity_rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT act.student_id, st.name AS student_name, act.course_id, act.week_index,
                           act.week_start, act.event_count
                    FROM weekly_activity act
                    JOIN students st ON st.id = act.student_id
                    WHERE act.course_id IN ({ph})
                    ORDER BY act.week_index DESC, act.student_id ASC
                    LIMIT 30
                    """,
                    cids,
                ).fetchall()
            ]
        return {
            "courses": my_courses,
            "assignments": assignments,
            "gradebook": gradebook,
            "attendance": attendance_rows,
            "activity": activity_rows,
        }
