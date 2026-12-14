import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.engine.signals import SEMESTER_START
from backend.app.env_config import get_demo_password
from backend.app.wellbeing.engine import recompute_wellbeing_for_student
from backend.app.wellbeing.models import (
    AuthSession,
    CheckIn,
    ConsentRecord,
    FollowUp,
    LoginAttempt,
    OfficerReview,
    SupportRequest,
    SupportRequestEvent,
    UrgentRequest,
    WellbeingAccount,
    WellbeingAuditLog,
    WellbeingEvidence,
    WellbeingFinding,
)
from backend.app.wellbeing.security import encrypt_note, hash_password

_SEED_PW_CACHE: dict[str, str] = {}


def _get_seeded_hash() -> str:
    pw = get_demo_password()
    if pw not in _SEED_PW_CACHE:
        _SEED_PW_CACHE[pw] = hash_password(pw)
    return _SEED_PW_CACHE[pw]


def clear_wellbeing_tables(wb_db: Session) -> None:
    for model in (
        AuthSession,
        LoginAttempt,
        OfficerReview,
        UrgentRequest,
        WellbeingAuditLog,
        WellbeingEvidence,
        WellbeingFinding,
        FollowUp,
        SupportRequestEvent,
        SupportRequest,
        ConsentRecord,
        CheckIn,
        WellbeingAccount,
    ):
        wb_db.query(model).delete()
    wb_db.commit()


def seed_wellbeing_data(
    wb_db: Session,
    academic_db: Session | None = None,
    ref_now: datetime | None = None,
) -> list[dict[str, Any]]:
    clear_wellbeing_tables(wb_db)
    now = ref_now or datetime.now(timezone.utc)
    default_pw_hash = _get_seeded_hash()

    student_defs = [
        ("stu_aanya", "Aanya Sharma", "aanya.sharma@campus.edu"),
        ("stu_rohan", "Rohan Verma", "rohan.verma@campus.edu"),
        ("stu_meera", "Meera Nair", "meera.nair@campus.edu"),
        ("stu_kabir", "Kabir Joshi", "kabir.joshi@campus.edu"),
        ("stu_diya", "Diya Patel", "diya.patel@campus.edu"),
        ("stu_vikram", "Vikram Iyer", "vikram.iyer@campus.edu"),
        ("stu_tara", "Tara Sen", "tara.sen@campus.edu"),
        ("stu_neil", "Neil Kapoor", "neil.kapoor@campus.edu"),
        ("stu_isha", "Isha Reddy", "isha.reddy@campus.edu"),
        ("stu_priya", "Priya Menon", "priya.menon@campus.edu"),
        ("stu_karan", "Karan Shah", "karan.shah@campus.edu"),
        ("stu_divya", "Divya Rao", "divya.rao@campus.edu"),
        ("stu_sneha", "Sneha Pillai", "sneha.pillai@campus.edu"),
        ("stu_arjun", "Arjun Rao", "arjun.rao@campus.edu"),
        ("stu_rahul", "Rahul Khanna", "rahul.khanna@campus.edu"),
    ]

    for sid, name, email in student_defs:
        wb_db.add(
            WellbeingAccount(
                id=sid,
                email=email,
                name=name,
                role="student",
                department=None,
                password_hash=default_pw_hash,
                active_token=f"tok_{sid}",
                financial_strain_enabled=False,
            )
        )
        for scope in ("checkins", "support_request_sharing", "capsule_sharing"):
            wb_db.add(
                ConsentRecord(
                    student_id=sid,
                    scope=scope,
                    granted_at=now - timedelta(days=70),
                    revoked_at=None,
                )
            )
        wb_db.add(
            ConsentRecord(
                student_id=sid,
                scope="staff_contact_suggestion",
                granted_at=None,
                revoked_at=None,
            )
        )
        wb_db.add(
            ConsentRecord(
                student_id=sid,
                scope="officer_review",
                granted_at=(now - timedelta(days=30)) if sid == "stu_rahul" else None,
                revoked_at=None,
            )
        )

    staff_defs = [
        ("inst_kavita", "kavita.rao@campus.edu", "Dr. Kavita Rao", "instructor", "Database Systems"),
        ("inst_arvind", "arvind.kulkarni@campus.edu", "Prof. Arvind Kulkarni", "instructor", "Probability and Statistics"),
        ("staff_counselling", "counselling.desk@campus.edu", "Meenakshi Iyer", "services_staff", "Counselling"),
        ("staff_affairs", "affairs.desk@campus.edu", "Raghavendra Menon", "desk_staff", "Student Affairs"),
        ("staff_financial", "financial.desk@campus.edu", "Nandini Kulkarni", "desk_staff", "Financial Aid"),
        ("staff_hostel", "hostel.welfare@campus.edu", "Rajesh Nair", "services_staff", "Hostel Welfare"),
        ("staff_career", "career.desk@campus.edu", "Vikramaditya Joshi", "desk_staff", "Career Mentor"),
        ("staff_communication", "communication.desk@campus.edu", "Sonia Nair", "desk_staff", "Communication Lab"),
        ("staff_flexibility", "flexibility.desk@campus.edu", "Dr. Ramesh Kulkarni", "desk_staff", "Academic Flexibility"),
        ("staff_mentor", "mentor.desk@campus.edu", "Prof. Nandita Sen", "desk_staff", "Faculty Mentor"),
        ("officer_lumen", "support.officer@campus.edu", "Deepak Malhotra", "support_officer", "Student Support"),
        ("oncall_lumen", "oncall.duty@campus.edu", "Anjali Deshmukh", "on_call_responder", "On-Call"),
        ("staff_manager", "services.manager@campus.edu", "Dr. Sunita Verma", "services_manager", "Student Services"),
        ("campus_admin_lumen", "campus.admin@campus.edu", "Ritu Sharma", "campus_admin", "Administration"),
        ("admin_lumen", "admin@campus.edu", "LUMEN Administrator", "admin", "Administration"),
    ]
    for uid, email, name, role, dept in staff_defs:
        wb_db.add(
            WellbeingAccount(
                id=uid,
                email=email,
                name=name,
                role=role,
                department=dept,
                password_hash=default_pw_hash,
                active_token=f"tok_{uid}",
                financial_strain_enabled=False,
            )
        )
    wb_db.commit()

    def add_checkins_series(
        sid: str,
        stress_seq: list[int],
        overwhelm_seq: list[int],
        conn_seq: list[int],
        routine_seq: list[int],
        note_last: str | None = None,
        help_topic_last: str | None = None,
    ) -> None:
        n = len(stress_seq)
        for idx in range(n):
            wk_dt = SEMESTER_START + timedelta(days=idx * 7)
            sub_dt = now - timedelta(days=(n - 1 - idx) * 7)
            note_enc = encrypt_note(note_last) if (note_last and idx == n - 1) else None
            wb_db.add(
                CheckIn(
                    id=f"chk_{sid}_w{idx + 1}",
                    student_id=sid,
                    week_start=wk_dt.strftime("%Y-%m-%d"),
                    submitted_at=sub_dt,
                    stress=stress_seq[idx],
                    overwhelm=overwhelm_seq[idx],
                    connection=conn_seq[idx],
                    routine=routine_seq[idx],
                    financial_strain=None,
                    help_topic=help_topic_last if (help_topic_last and idx == n - 1) else None,
                    wants_support=(sid == "stu_priya" and idx >= 7),
                    note_encrypted=note_enc,
                    source="Demo history",
                )
            )

    add_checkins_series(
        "stu_priya",
        [2, 2, 3, 2, 3, 3, 4, 4, 4, 5],
        [2, 2, 2, 3, 3, 3, 4, 4, 4, 4],
        [4, 4, 3, 3, 3, 2, 2, 2, 2, 1],
        [4, 4, 4, 3, 3, 3, 2, 2, 2, 2],
        note_last="Hostel floor has been noisy this month and adjusting to first year feels heavy.",
    )
    add_checkins_series(
        "stu_rohan",
        [2, 2, 2, 3, 3, 4, 4, 4],
        [2, 2, 2, 2, 2, 4, 4, 3],
        [4, 4, 4, 4, 4, 4, 4, 4],
        [4, 4, 4, 4, 4, 3, 3, 4],
    )
    add_checkins_series(
        "stu_karan",
        [2, 2, 2, 2, 2, 2, 2, 5],
        [2, 2, 2, 2, 2, 2, 2, 2],
        [4, 4, 4, 4, 4, 4, 4, 4],
        [4, 4, 4, 4, 4, 4, 4, 4],
    )
    add_checkins_series(
        "stu_divya",
        [2, 2, 2, 4, 4, 4, 3, 2, 2, 2],
        [2, 2, 2, 4, 4, 4, 3, 2, 2, 2],
        [4, 4, 4, 2, 2, 2, 3, 4, 4, 4],
        [4, 4, 4, 2, 2, 2, 3, 4, 4, 4],
    )
    add_checkins_series(
        "stu_aanya",
        [2, 2, 2, 2, 2, 2, 2, 2],
        [2, 2, 2, 2, 2, 2, 2, 2],
        [4, 4, 4, 4, 4, 4, 4, 4],
        [4, 4, 4, 4, 4, 4, 4, 4],
    )
    add_checkins_series(
        "stu_sneha",
        [2, 2, 3, 3, 4, 4, 4, 5],
        [2, 2, 3, 3, 3, 4, 4, 4],
        [4, 4, 4, 4, 4, 4, 4, 4],
        [4, 4, 4, 3, 3, 2, 2, 2],
    )
    add_checkins_series(
        "stu_arjun",
        [2, 2, 2, 2, 2, 2],
        [2, 2, 2, 2, 2, 2],
        [4, 4, 4, 4, 4, 4],
        [4, 4, 4, 4, 4, 4],
        help_topic_last="communication_practice",
    )
    add_checkins_series(
        "stu_rahul",
        [2, 2, 3, 2, 2, 3, 2, 2],
        [2, 2, 2, 3, 2, 2, 2, 2],
        [4, 4, 4, 4, 4, 4, 4, 4],
        [4, 4, 4, 4, 4, 3, 4, 4],
    )

    priya_req_created = now - timedelta(days=9)
    wb_db.add(
        SupportRequest(
            id="req_priya_counselling",
            student_id="stu_priya",
            department="Counselling",
            category="counselling",
            status="open",
            created_at=priya_req_created,
            first_response_at=None,
            updated_at=priya_req_created,
            redirected_count=0,
            capsule_id=None,
            capsule_sections_json="[]",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_priya_counselling",
            event_type="request_created",
            occurred_at=priya_req_created,
            department="Counselling",
            detail="Submitted initial counselling intake request.",
            source="Student Services desk",
        )
    )

    divya_req_created = now - timedelta(days=56)
    divya_req_resp = divya_req_created + timedelta(days=2)
    divya_req_res = divya_req_created + timedelta(days=5)
    wb_db.add(
        SupportRequest(
            id="req_divya_counselling",
            student_id="stu_divya",
            department="Counselling",
            category="counselling",
            status="resolved",
            created_at=divya_req_created,
            first_response_at=divya_req_resp,
            updated_at=divya_req_res,
            redirected_count=0,
            capsule_id=None,
            capsule_sections_json="[]",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_divya_counselling",
            event_type="request_created",
            occurred_at=divya_req_created,
            department="Counselling",
            detail="Submitted initial counselling check-in request.",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_divya_counselling",
            event_type="staff_responded",
            occurred_at=divya_req_resp,
            department="Counselling",
            detail="Counselling desk scheduled an appointment within two days.",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_divya_counselling",
            event_type="resolved",
            occurred_at=divya_req_res,
            department="Counselling",
            detail="Follow-up support plan completed.",
            source="Student Services desk",
        )
    )

    arjun_req_created = now - timedelta(days=14)
    arjun_req_resp = arjun_req_created + timedelta(days=2)
    arjun_req_res = now - timedelta(days=2)
    wb_db.add(
        SupportRequest(
            id="req_arjun_comm",
            student_id="stu_arjun",
            department="Communication Lab",
            category="communication_practice",
            status="resolved",
            assignee="Sonia Nair",
            created_at=arjun_req_created,
            first_response_at=arjun_req_resp,
            updated_at=arjun_req_res,
            redirected_count=0,
            capsule_id=None,
            capsule_sections_json="[]",
            closure_answer=None,
            closure_outcome="Completed two seminar communication sessions.",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_arjun_comm",
            event_type="request_created",
            occurred_at=arjun_req_created,
            department="Communication Lab",
            detail="Requested presentation and seminar speaking practice.",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_arjun_comm",
            event_type="staff_responded",
            occurred_at=arjun_req_resp,
            department="Communication Lab",
            detail="Completed first Communication Lab coaching session.",
            source="Student Services desk",
        )
    )
    wb_db.add(
        SupportRequestEvent(
            request_id="req_arjun_comm",
            event_type="resolved",
            occurred_at=arjun_req_res,
            department="Communication Lab",
            detail="Completed second practice session and wrapped up support plan.",
            source="Student Services desk",
        )
    )
    wb_db.commit()

    results: list[dict[str, Any]] = []
    for sid in ("stu_priya", "stu_rohan", "stu_karan", "stu_divya", "stu_aanya", "stu_sneha", "stu_arjun", "stu_rahul"):
        finding = recompute_wellbeing_for_student(wb_db, sid, academic_db=academic_db, ref_now=now)
        results.append(
            {
                "student_id": sid,
                "state": finding.state,
                "primary_pattern": finding.primary_pattern,
                "patterns": json.loads(finding.patterns_json),
                "trend_status": finding.trend_status,
                "context_link": finding.context_link_text,
            }
        )
    wb_db.commit()
    from backend.app.wellbeing.service import sync_academic_officer_reviews

    sync_academic_officer_reviews(wb_db, academic_db)
    return results
