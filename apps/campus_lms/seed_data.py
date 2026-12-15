from datetime import datetime, timedelta, timezone

from backend.app.wellbeing.config import load_desks_config

SEMESTER_START = datetime(2026, 10, 12, 9, 0, 0, tzinfo=timezone.utc)
INITIAL_WEEK = 8


def get_desk_departments() -> list[str]:
    return [str(d["department"]) for d in load_desks_config()]


DESK_DEPARTMENTS = get_desk_departments()


def week_dt(week: int, day_offset: int = 0, hour: int = 23, minute: int = 59) -> datetime:
    base = SEMESTER_START + timedelta(days=(week - 1) * 7 + day_offset)
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


COURSES = [
    {
        "id": "CS301",
        "code": "CS301",
        "name": "Database Systems",
        "instructor": "Dr. Kavita Rao",
        "term": "Fall 2026",
    },
    {
        "id": "MA204",
        "code": "MA204",
        "name": "Probability and Statistics",
        "instructor": "Prof. Arvind Kulkarni",
        "term": "Fall 2026",
    },
    {
        "id": "CS302",
        "code": "CS302",
        "name": "Operating Systems",
        "instructor": "Dr. Sanjay Deshmukh",
        "term": "Fall 2026",
    },
    {
        "id": "CS305",
        "code": "CS305",
        "name": "Computer Networks",
        "instructor": "Prof. Nisha Menon",
        "term": "Fall 2026",
    },
]

ASSESSMENTS = [
    {
        "id": "CS301-A1",
        "course_id": "CS301",
        "title": "ER Modeling Assignment",
        "weight_pct": 5.0,
        "max_score": 100.0,
        "week": 1,
        "published_at": iso(week_dt(1, 0, 9, 0)),
        "due_at": iso(week_dt(1, 5, 23, 59)),
        "topic_tags": ["entity-relationship", "schema-design"],
    },
    {
        "id": "CS301-A2",
        "course_id": "CS301",
        "title": "Relational Algebra Quiz",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 2,
        "published_at": iso(week_dt(2, 0, 9, 0)),
        "due_at": iso(week_dt(2, 5, 23, 59)),
        "topic_tags": ["relational-algebra", "joins"],
    },
    {
        "id": "CS301-A3",
        "course_id": "CS301",
        "title": "SQL and Normalization Lab",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 4,
        "published_at": iso(week_dt(4, 0, 9, 0)),
        "due_at": iso(week_dt(4, 5, 23, 59)),
        "topic_tags": ["sql", "bcnf", "functional-dependencies"],
    },
    {
        "id": "CS301-A4",
        "course_id": "CS301",
        "title": "Transactions and Recovery Midterm",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 6,
        "published_at": iso(week_dt(6, 0, 9, 0)),
        "due_at": iso(week_dt(6, 4, 23, 59)),
        "topic_tags": ["acid", "concurrency", "wal-recovery"],
    },
    {
        "id": "CS301-A5",
        "course_id": "CS301",
        "title": "Query Optimization Lab",
        "weight_pct": 15.0,
        "max_score": 100.0,
        "week": 7,
        "published_at": iso(week_dt(7, 0, 9, 0)),
        "due_at": iso(week_dt(7, 6, 23, 59)),
        "topic_tags": ["query-plans", "b-tree-indexes", "cost-estimation"],
    },
    {
        "id": "CS301-A6",
        "course_id": "CS301",
        "title": "Indexing and Storage Project",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 9,
        "published_at": iso(week_dt(8, 2, 9, 0)),
        "due_at": iso(week_dt(9, 5, 23, 59)),
        "topic_tags": ["b-plus-trees", "buffer-pool", "query-execution"],
    },
    {
        "id": "CS301-A7",
        "course_id": "CS301",
        "title": "Database Systems Final Exam",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 11,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(11, 2, 12, 0)),
        "topic_tags": ["distributed-transactions", "query-optimization"],
    },
    {
        "id": "MA204-A1",
        "course_id": "MA204",
        "title": "Counting and Axioms Problem Set",
        "weight_pct": 5.0,
        "max_score": 100.0,
        "week": 1,
        "published_at": iso(week_dt(1, 0, 9, 0)),
        "due_at": iso(week_dt(1, 4, 23, 59)),
        "topic_tags": ["combinatorics", "conditional-probability"],
    },
    {
        "id": "MA204-A2",
        "course_id": "MA204",
        "title": "Random Variables Quiz",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 3,
        "published_at": iso(week_dt(3, 0, 9, 0)),
        "due_at": iso(week_dt(3, 5, 23, 59)),
        "topic_tags": ["pmf", "expectation", "variance"],
    },
    {
        "id": "MA204-A3",
        "course_id": "MA204",
        "title": "Joint Distributions Lab",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 5,
        "published_at": iso(week_dt(5, 0, 9, 0)),
        "due_at": iso(week_dt(5, 5, 23, 59)),
        "topic_tags": ["joint-distributions", "covariance"],
    },
    {
        "id": "MA204-A4",
        "course_id": "MA204",
        "title": "Limit Theorems Midterm",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 6,
        "published_at": iso(week_dt(6, 0, 9, 0)),
        "due_at": iso(week_dt(6, 6, 23, 59)),
        "topic_tags": ["central-limit-theorem", "chebyshev-bounds"],
    },
    {
        "id": "MA204-A5",
        "course_id": "MA204",
        "title": "Maximum Likelihood Assignment",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 8,
        "published_at": iso(week_dt(8, 0, 9, 0)),
        "due_at": iso(week_dt(8, 5, 23, 59)),
        "topic_tags": ["mle", "confidence-intervals"],
    },
    {
        "id": "MA204-A6",
        "course_id": "MA204",
        "title": "Hypothesis Testing Report",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 9,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(9, 6, 23, 59)),
        "topic_tags": ["likelihood-ratio", "p-values", "power"],
    },
    {
        "id": "MA204-A7",
        "course_id": "MA204",
        "title": "Probability and Statistics Final Exam",
        "weight_pct": 25.0,
        "max_score": 100.0,
        "week": 11,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(11, 4, 12, 0)),
        "topic_tags": ["bayesian-inference", "linear-regression"],
    },
    {
        "id": "CS302-A1",
        "course_id": "CS302",
        "title": "System Calls Lab",
        "weight_pct": 5.0,
        "max_score": 100.0,
        "week": 1,
        "published_at": iso(week_dt(1, 0, 9, 0)),
        "due_at": iso(week_dt(1, 6, 23, 59)),
        "topic_tags": ["syscalls", "process-fork"],
    },
    {
        "id": "CS302-A2",
        "course_id": "CS302",
        "title": "CPU Scheduling Assignment",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 3,
        "published_at": iso(week_dt(3, 0, 9, 0)),
        "due_at": iso(week_dt(3, 4, 23, 59)),
        "topic_tags": ["cfs", "round-robin"],
    },
    {
        "id": "CS302-A3",
        "course_id": "CS302",
        "title": "Mutex and Semaphores Lab",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 5,
        "published_at": iso(week_dt(5, 0, 9, 0)),
        "due_at": iso(week_dt(5, 4, 23, 59)),
        "topic_tags": ["locks", "deadlock-avoidance"],
    },
    {
        "id": "CS302-A4",
        "course_id": "CS302",
        "title": "Virtual Memory and Paging Project",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 7,
        "published_at": iso(week_dt(7, 0, 9, 0)),
        "due_at": iso(week_dt(7, 4, 23, 59)),
        "topic_tags": ["page-tables", "tlb", "page-replacement"],
    },
    {
        "id": "CS302-A5",
        "course_id": "CS302",
        "title": "File Systems Lab",
        "weight_pct": 15.0,
        "max_score": 100.0,
        "week": 8,
        "published_at": iso(week_dt(8, 0, 9, 0)),
        "due_at": iso(week_dt(8, 6, 23, 59)),
        "topic_tags": ["inodes", "journaling"],
    },
    {
        "id": "CS302-A6",
        "course_id": "CS302",
        "title": "IO and Disk Scheduling Project",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 10,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(10, 3, 23, 59)),
        "topic_tags": ["nvme-queues", "raid"],
    },
    {
        "id": "CS302-A7",
        "course_id": "CS302",
        "title": "Operating Systems Final Exam",
        "weight_pct": 20.0,
        "max_score": 100.0,
        "week": 11,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(11, 5, 12, 0)),
        "topic_tags": ["concurrency", "virtual-memory", "file-systems"],
    },
    {
        "id": "CS305-A1",
        "course_id": "CS305",
        "title": "Socket Programming Lab",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 2,
        "published_at": iso(week_dt(2, 0, 9, 0)),
        "due_at": iso(week_dt(2, 4, 23, 59)),
        "topic_tags": ["tcp-sockets", "dns-parsing"],
    },
    {
        "id": "CS305-A2",
        "course_id": "CS305",
        "title": "Reliable Transport Quiz",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 4,
        "published_at": iso(week_dt(4, 0, 9, 0)),
        "due_at": iso(week_dt(4, 4, 23, 59)),
        "topic_tags": ["sliding-window", "congestion-control"],
    },
    {
        "id": "CS305-A3",
        "course_id": "CS305",
        "title": "Routing Protocols Lab",
        "weight_pct": 5.0,
        "max_score": 100.0,
        "week": 5,
        "published_at": iso(week_dt(5, 0, 9, 0)),
        "due_at": iso(week_dt(5, 6, 23, 59)),
        "topic_tags": ["ospf", "bgp", "dijkstra"],
    },
    {
        "id": "CS305-A4",
        "course_id": "CS305",
        "title": "Link Layer and Switching Assignment",
        "weight_pct": 10.0,
        "max_score": 100.0,
        "week": 8,
        "published_at": iso(week_dt(8, 0, 9, 0)),
        "due_at": iso(week_dt(8, 4, 23, 59)),
        "topic_tags": ["arp", "spanning-tree", "vlans"],
    },
    {
        "id": "CS305-A5",
        "course_id": "CS305",
        "title": "TLS and Network Security Lab",
        "weight_pct": 25.0,
        "max_score": 100.0,
        "week": 10,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(10, 4, 23, 59)),
        "topic_tags": ["tls-handshake", "certificates"],
    },
    {
        "id": "CS305-A6",
        "course_id": "CS305",
        "title": "Computer Networks Final Exam",
        "weight_pct": 40.0,
        "max_score": 100.0,
        "week": 11,
        "published_at": iso(week_dt(8, 3, 9, 0)),
        "due_at": iso(week_dt(11, 6, 12, 0)),
        "topic_tags": ["tcp-ip", "routing", "security"],
    },
]

STUDENTS = [
    {"id": "stu_aanya", "name": "Aanya Sharma", "email": "aanya.sharma@campus.edu"},
    {"id": "stu_rohan", "name": "Rohan Verma", "email": "rohan.verma@campus.edu"},
    {"id": "stu_meera", "name": "Meera Nair", "email": "meera.nair@campus.edu"},
    {"id": "stu_kabir", "name": "Kabir Joshi", "email": "kabir.joshi@campus.edu"},
    {"id": "stu_diya", "name": "Diya Patel", "email": "diya.patel@campus.edu"},
    {"id": "stu_vikram", "name": "Vikram Iyer", "email": "vikram.iyer@campus.edu"},
    {"id": "stu_tara", "name": "Tara Sen", "email": "tara.sen@campus.edu"},
    {"id": "stu_neil", "name": "Neil Kapoor", "email": "neil.kapoor@campus.edu"},
    {"id": "stu_isha", "name": "Isha Reddy", "email": "isha.reddy@campus.edu"},
    {"id": "stu_priya", "name": "Priya Menon", "email": "priya.menon@campus.edu"},
    {"id": "stu_karan", "name": "Karan Shah", "email": "karan.shah@campus.edu"},
    {"id": "stu_divya", "name": "Divya Rao", "email": "divya.rao@campus.edu"},
    {"id": "stu_sneha", "name": "Sneha Pillai", "email": "sneha.pillai@campus.edu"},
    {"id": "stu_arjun", "name": "Arjun Rao", "email": "arjun.rao@campus.edu"},
    {"id": "stu_rahul", "name": "Rahul Khanna", "email": "rahul.khanna@campus.edu"},
]


def build_seed_records() -> dict:
    assessment_map = {a["id"]: a for a in ASSESSMENTS}
    enrollments = []
    submissions = []
    attendance = []
    activity = []
    pending_week_events = {9: [], 10: []}

    for student in STUDENTS:
        sid = student["id"]
        for course in COURSES:
            enrollments.append(
                {
                    "id": f"enr-{sid}-{course['id']}",
                    "student_id": sid,
                    "course_id": course["id"],
                    "enrolled_at": iso(week_dt(1, 0, 8, 0)),
                }
            )

    def add_sub(sid: str, aid: str, lateness_h: float, score_ratio: float | None, graded_delay_h: float = 24.0) -> None:
        a = assessment_map[aid]
        due = datetime.fromisoformat(a["due_at"].replace("Z", "+00:00"))
        sub_dt = due + timedelta(hours=lateness_h)
        graded_dt = (sub_dt if lateness_h > 0 else due) + timedelta(hours=graded_delay_h)
        score_val = round(score_ratio * a["max_score"], 2) if score_ratio is not None else None
        submissions.append(
            {
                "id": f"sub-{sid}-{aid}",
                "student_id": sid,
                "course_id": a["course_id"],
                "assessment_id": aid,
                "submitted_at": iso(sub_dt),
                "score": score_val,
                "max_score": a["max_score"],
                "graded_at": iso(graded_dt) if score_val is not None else None,
                "updated_at": iso(graded_dt if score_val is not None else sub_dt),
            }
        )

    def add_att_series(sid: str, cid: str, weeks: int, absent_weeks: set[tuple[int, int]]) -> None:
        for w in range(1, weeks + 1):
            for s_idx, day_off in enumerate((0, 2, 4), start=1):
                status = "absent" if (w, s_idx) in absent_weeks else "present"
                sess_dt = week_dt(w, day_off, 10, 0)
                attendance.append(
                    {
                        "id": f"att-{sid}-{cid}-w{w}-s{s_idx}",
                        "student_id": sid,
                        "course_id": cid,
                        "session_id": f"{cid}-W{w}-S{s_idx}",
                        "session_at": iso(sess_dt),
                        "status": status,
                        "updated_at": iso(sess_dt + timedelta(hours=1)),
                    }
                )

    def add_act_series(sid: str, cid: str, counts: list[int]) -> None:
        for idx, count in enumerate(counts, start=1):
            w_end = week_dt(idx, 6, 22, 0)
            activity.append(
                {
                    "id": f"act-{sid}-{cid}-w{idx}",
                    "student_id": sid,
                    "course_id": cid,
                    "week_index": idx,
                    "week_start": iso(week_dt(idx, 0, 0, 0)),
                    "event_count": count,
                    "updated_at": iso(w_end),
                }
            )

    add_sub("stu_aanya", "CS301-A1", -20.0, 0.84)
    add_sub("stu_aanya", "CS301-A2", -19.0, 0.80)
    add_sub("stu_aanya", "CS301-A3", -21.0, 0.82)
    add_sub("stu_aanya", "CS301-A4", -18.5, 0.70)
    add_sub("stu_aanya", "CS301-A5", -19.5, None)

    for aid, sr in [("MA204-A1", 0.83), ("MA204-A2", 0.81), ("MA204-A3", 0.84), ("MA204-A4", 0.80), ("MA204-A5", 0.82)]:
        add_sub("stu_aanya", aid, -20.0, sr)
    for aid, sr in [("CS302-A1", 0.80), ("CS302-A2", 0.82), ("CS302-A3", 0.79), ("CS302-A4", 0.81), ("CS302-A5", 0.83)]:
        add_sub("stu_aanya", aid, -21.0, sr)
    for aid, sr in [("CS305-A1", 0.85), ("CS305-A2", 0.83), ("CS305-A3", 0.84), ("CS305-A4", 0.82)]:
        add_sub("stu_aanya", aid, -18.0, sr)

    add_att_series("stu_aanya", "CS301", 8, {(3, 2), (7, 1)})
    add_att_series("stu_aanya", "MA204", 8, {(4, 1), (8, 2)})
    add_att_series("stu_aanya", "CS302", 8, {(2, 3), (6, 2)})
    add_att_series("stu_aanya", "CS305", 8, {(5, 1), (8, 3)})

    add_act_series("stu_aanya", "CS301", [22, 24, 21, 23, 22, 24, 23, 22])
    add_act_series("stu_aanya", "MA204", [18, 19, 17, 20, 18, 19, 18, 20])
    add_act_series("stu_aanya", "CS302", [20, 21, 19, 20, 22, 20, 21, 20])
    add_act_series("stu_aanya", "CS305", [16, 17, 16, 18, 17, 16, 17, 18])

    add_sub("stu_rohan", "CS301-A1", -20.0, 0.79)
    add_sub("stu_rohan", "CS301-A2", -21.0, 0.77)
    add_sub("stu_rohan", "CS301-A3", -19.0, 0.80)
    add_sub("stu_rohan", "CS301-A4", 16.0, 0.76)
    add_sub("stu_rohan", "CS301-A5", 24.0, 0.78)

    add_sub("stu_rohan", "MA204-A1", -20.0, 0.78)
    add_sub("stu_rohan", "MA204-A2", -21.0, 0.76)
    add_sub("stu_rohan", "MA204-A3", -19.0, 0.74)
    add_sub("stu_rohan", "MA204-A4", 22.0, 0.62)
    add_sub("stu_rohan", "MA204-A5", -18.0, 0.61)

    add_sub("stu_rohan", "CS302-A1", -22.0, 0.81)
    add_sub("stu_rohan", "CS302-A2", -19.0, 0.79)
    add_sub("stu_rohan", "CS302-A3", -20.0, 0.80)
    add_sub("stu_rohan", "CS302-A4", 28.0, 0.77)
    add_sub("stu_rohan", "CS302-A5", -19.0, 0.80)

    add_sub("stu_rohan", "CS305-A1", -20.0, 0.80)
    add_sub("stu_rohan", "CS305-A2", -18.0, 0.78)
    add_sub("stu_rohan", "CS305-A3", -21.0, 0.79)
    add_sub("stu_rohan", "CS305-A4", -19.0, 0.81)

    add_att_series("stu_rohan", "CS301", 8, {(6, 2)})
    add_att_series("stu_rohan", "MA204", 8, {(5, 3), (7, 2)})
    add_att_series("stu_rohan", "CS302", 8, {(4, 2)})
    add_att_series("stu_rohan", "CS305", 8, {(3, 1)})

    add_act_series("stu_rohan", "CS301", [20, 21, 19, 20, 21, 19, 18, 21])
    add_act_series("stu_rohan", "MA204", [19, 20, 18, 19, 20, 18, 19, 20])
    add_act_series("stu_rohan", "CS302", [18, 19, 20, 18, 19, 17, 18, 19])
    add_act_series("stu_rohan", "CS305", [17, 18, 17, 18, 17, 18, 17, 18])

    add_sub("stu_meera", "CS305-A1", -16.0, 0.80)
    add_sub("stu_meera", "CS305-A2", -17.0, 0.78)
    add_sub("stu_meera", "CS305-A3", -15.0, 0.71)
    add_sub("stu_meera", "CS305-A4", -14.0, 0.68)

    for aid, sr in [("CS301-A1", 0.81), ("CS301-A2", 0.79), ("CS301-A3", 0.82), ("CS301-A4", 0.80), ("CS301-A5", 0.81)]:
        add_sub("stu_meera", aid, -16.0, sr)
    for aid, sr in [("MA204-A1", 0.77), ("MA204-A2", 0.79), ("MA204-A3", 0.78), ("MA204-A4", 0.80), ("MA204-A5", 0.79)]:
        add_sub("stu_meera", aid, -15.0, sr)
    for aid, sr in [("CS302-A1", 0.80), ("CS302-A2", 0.81), ("CS302-A3", 0.79), ("CS302-A4", 0.80), ("CS302-A5", 0.82)]:
        add_sub("stu_meera", aid, -17.0, sr)

    add_att_series("stu_meera", "CS301", 8, {(3, 1)})
    add_att_series("stu_meera", "MA204", 8, {(5, 2)})
    add_att_series("stu_meera", "CS302", 8, {(4, 3)})
    add_att_series("stu_meera", "CS305", 8, {(6, 1)})

    add_act_series("stu_meera", "CS301", [22, 21, 23, 22, 21, 22, 23, 22])
    add_act_series("stu_meera", "MA204", [20, 21, 19, 20, 21, 20, 19, 20])
    add_act_series("stu_meera", "CS302", [19, 20, 20, 19, 21, 20, 19, 20])
    add_act_series("stu_meera", "CS305", [25, 24, 25, 24, 19, 15, 12, 10])

    for sid, base_s in [
        ("stu_kabir", 0.86),
        ("stu_diya", 0.78),
        ("stu_vikram", 0.82),
        ("stu_priya", 0.83),
        ("stu_karan", 0.81),
        ("stu_divya", 0.84),
    ]:
        for idx, aid in enumerate(["CS301-A1", "CS301-A2", "CS301-A3", "CS301-A4", "CS301-A5"]):
            add_sub(sid, aid, -18.0 + (idx % 3), round(base_s + ((idx % 3) - 1) * 0.02, 2))
        for idx, aid in enumerate(["MA204-A1", "MA204-A2", "MA204-A3", "MA204-A4", "MA204-A5"]):
            add_sub(sid, aid, -16.0 - (idx % 2), round(base_s - 0.01 + ((idx % 3) - 1) * 0.02, 2))
        for idx, aid in enumerate(["CS302-A1", "CS302-A2", "CS302-A3", "CS302-A4", "CS302-A5"]):
            add_sub(sid, aid, -19.0 + (idx % 2), round(base_s + ((idx % 2) * 0.02), 2))
        for idx, aid in enumerate(["CS305-A1", "CS305-A2", "CS305-A3", "CS305-A4"]):
            add_sub(sid, aid, -17.0, round(base_s - 0.01 + ((idx % 2) * 0.02), 2))
        for cid in ("CS301", "MA204", "CS302", "CS305"):
            add_att_series(sid, cid, 8, {(3, 2)})
            add_act_series(sid, cid, [20, 21, 20, 22, 21, 20, 21, 22])

    for idx, aid in enumerate(["CS301-A1", "CS301-A2", "CS301-A3", "CS301-A4", "CS301-A5"]):
        add_sub("stu_tara", aid, -18.0, [0.82, 0.80, 0.81, 0.83, 0.80][idx])
    for idx, aid in enumerate(["MA204-A1", "MA204-A2", "MA204-A3", "MA204-A4", "MA204-A5"]):
        add_sub("stu_tara", aid, -16.0, [0.79, 0.81, 0.78, 0.80, 0.79][idx])
    for idx, aid in enumerate(["CS302-A1", "CS302-A2", "CS302-A3", "CS302-A4", "CS302-A5"]):
        late = 26.0 if aid == "CS302-A5" else -19.0
        add_sub("stu_tara", aid, late, [0.80, 0.82, 0.81, 0.79, 0.80][idx])
    for idx, aid in enumerate(["CS305-A1", "CS305-A2", "CS305-A3", "CS305-A4"]):
        add_sub("stu_tara", aid, -15.0, [0.81, 0.80, 0.82, 0.81][idx])
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_tara", cid, 8, {(4, 1)})
        add_act_series("stu_tara", cid, [19, 20, 19, 20, 19, 20, 19, 20])

    add_sub("stu_neil", "CS301-A1", -12.0, 0.75)
    add_sub("stu_neil", "CS301-A2", -10.0, 0.78)
    add_sub("stu_neil", "MA204-A1", -14.0, 0.76)
    add_sub("stu_neil", "CS302-A1", -11.0, 0.79)
    add_sub("stu_neil", "CS305-A1", -13.0, 0.77)
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_neil", cid, 2, set())
        add_act_series("stu_neil", cid, [18, 19])

    for idx, aid in enumerate(["CS301-A1", "CS301-A2", "CS301-A3", "CS301-A4", "CS301-A5"]):
        add_sub("stu_isha", aid, -10.0, [0.74, 0.73, 0.75, 0.74, 0.73][idx])
    for idx, aid in enumerate(["MA204-A1", "MA204-A2", "MA204-A3", "MA204-A4", "MA204-A5"]):
        add_sub("stu_isha", aid, -12.0, [0.72, 0.74, 0.73, 0.72, 0.73][idx])
    for idx, aid in enumerate(["CS302-A1", "CS302-A2", "CS302-A3", "CS302-A4", "CS302-A5"]):
        add_sub("stu_isha", aid, -8.0, [0.48, 0.47, 0.49, 0.48, 0.48][idx])
    for idx, aid in enumerate(["CS305-A1", "CS305-A2", "CS305-A3", "CS305-A4"]):
        add_sub("stu_isha", aid, -11.0, [0.75, 0.74, 0.73, 0.74][idx])
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_isha", cid, 8, {(2, 1), (6, 2)})
        add_act_series("stu_isha", cid, [16, 17, 16, 16, 17, 16, 16, 17])

    for idx, aid in enumerate(["CS301-A1", "CS301-A2", "CS301-A3", "CS301-A4", "CS301-A5"]):
        late = 16.0 if aid == "CS301-A5" else -16.0
        add_sub("stu_sneha", aid, late, [0.80, 0.79, 0.78, 0.77, 0.76][idx])
    for idx, aid in enumerate(["MA204-A1", "MA204-A2", "MA204-A3", "MA204-A4", "MA204-A5"]):
        add_sub("stu_sneha", aid, -15.0, [0.79, 0.80, 0.78, 0.77, 0.77][idx])
    for idx, aid in enumerate(["CS302-A1", "CS302-A2", "CS302-A3", "CS302-A4", "CS302-A5"]):
        add_sub("stu_sneha", aid, -14.0, [0.80, 0.78, 0.79, 0.77, 0.76][idx])
    for idx, aid in enumerate(["CS305-A1", "CS305-A2", "CS305-A3", "CS305-A4"]):
        late = 18.0 if aid == "CS305-A4" else -15.0
        add_sub("stu_sneha", aid, late, [0.79, 0.78, 0.77, 0.76][idx])
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_sneha", cid, 8, {(3, 1), (6, 2), (7, 1), (8, 3)})
        add_act_series("stu_sneha", cid, [19, 20, 19, 20, 19, 18, 19, 18])

    for aid, sr in [("CS301-A1", 0.86), ("CS301-A2", 0.88), ("CS301-A3", 0.85), ("CS301-A4", 0.87), ("CS301-A5", 0.86)]:
        add_sub("stu_arjun", aid, -18.0, sr)
    for aid, sr in [("MA204-A1", 0.85), ("MA204-A2", 0.87), ("MA204-A3", 0.86), ("MA204-A4", 0.88), ("MA204-A5", 0.86)]:
        add_sub("stu_arjun", aid, -17.0, sr)
    for aid, sr in [("CS302-A1", 0.87), ("CS302-A2", 0.85), ("CS302-A3", 0.88), ("CS302-A4", 0.86), ("CS302-A5", 0.87)]:
        add_sub("stu_arjun", aid, -19.0, sr)
    for aid, sr in [("CS305-A1", 0.88), ("CS305-A2", 0.86), ("CS305-A3", 0.87), ("CS305-A4", 0.85)]:
        add_sub("stu_arjun", aid, -16.0, sr)
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_arjun", cid, 8, {(4, 2)})
        add_act_series("stu_arjun", cid, [21, 22, 21, 22, 21, 22, 21, 22])

    for aid, sr in [("CS301-A1", 0.90), ("CS301-A2", 0.89), ("CS301-A3", 0.90), ("CS301-A4", 0.58), ("CS301-A5", 0.55)]:
        add_sub("stu_rahul", aid, -14.0 if sr > 0.7 else 4.0, sr)
    for aid, sr in [("MA204-A1", 0.89), ("MA204-A2", 0.90), ("MA204-A3", 0.88), ("MA204-A4", 0.57), ("MA204-A5", 0.55)]:
        add_sub("stu_rahul", aid, -15.0 if sr > 0.7 else 6.0, sr)
    for aid, sr in [("CS302-A1", 0.90), ("CS302-A2", 0.89), ("CS302-A3", 0.90), ("CS302-A4", 0.59), ("CS302-A5", 0.55)]:
        add_sub("stu_rahul", aid, -13.0 if sr > 0.7 else 3.0, sr)
    for aid, sr in [("CS305-A1", 0.91), ("CS305-A2", 0.89), ("CS305-A3", 0.88), ("CS305-A4", 0.56)]:
        add_sub("stu_rahul", aid, -14.0 if sr > 0.7 else 5.0, sr)
    for cid in ("CS301", "MA204", "CS302", "CS305"):
        add_att_series("stu_rahul", cid, 8, {(3, 2), (5, 2), (6, 1), (7, 3), (8, 2)})
        add_act_series("stu_rahul", cid, [20, 21, 20, 19, 15, 13, 12, 11])

    pending_week_events[9] = [
        {
            "event_type": "submission_recorded",
            "student_id": "stu_rohan",
            "course_id": "CS301",
            "assessment_id": "CS301-A6",
            "submitted_at": iso(week_dt(9, 4, 22, 0)),
            "lateness_h": -25.98,
        },
        {
            "event_type": "score_posted",
            "student_id": "stu_rohan",
            "course_id": "CS301",
            "assessment_id": "CS301-A6",
            "score": 80.0,
            "max_score": 100.0,
            "graded_at": iso(week_dt(9, 6, 12, 0)),
        },
        {
            "event_type": "activity_recorded",
            "student_id": "stu_rohan",
            "course_id": "CS301",
            "week_index": 9,
            "week_start": iso(week_dt(9, 0, 0, 0)),
            "event_count": 21,
        },
        {
            "event_type": "activity_recorded",
            "student_id": "stu_aanya",
            "course_id": "CS301",
            "week_index": 9,
            "week_start": iso(week_dt(9, 0, 0, 0)),
            "event_count": 23,
        },
        {
            "event_type": "submission_recorded",
            "student_id": "stu_aanya",
            "course_id": "CS301",
            "assessment_id": "CS301-A6",
            "submitted_at": iso(week_dt(9, 4, 20, 0)),
            "lateness_h": -19.98,
        },
        {
            "event_type": "score_posted",
            "student_id": "stu_aanya",
            "course_id": "CS301",
            "assessment_id": "CS301-A6",
            "score": 81.0,
            "max_score": 100.0,
            "graded_at": iso(week_dt(9, 6, 14, 0)),
        },
    ]

    pending_week_events[10] = [
        {
            "event_type": "submission_recorded",
            "student_id": "stu_aanya",
            "course_id": "CS301",
            "assessment_id": "CS301-A7",
            "submitted_at": iso(week_dt(10, 4, 18, 0)),
            "lateness_h": -20.0,
        },
        {
            "event_type": "score_posted",
            "student_id": "stu_aanya",
            "course_id": "CS301",
            "assessment_id": "CS301-A7",
            "score": 83.0,
            "max_score": 100.0,
            "graded_at": iso(week_dt(10, 6, 14, 0)),
        },
    ]

    now_utc = datetime.now(timezone.utc)
    priya_created = iso(now_utc - timedelta(days=9))
    divya_created = iso(now_utc - timedelta(days=56))
    divya_resp = iso(now_utc - timedelta(days=54))
    divya_res = iso(now_utc - timedelta(days=51))
    arjun_created = iso(now_utc - timedelta(days=14))
    arjun_resp = iso(now_utc - timedelta(days=12))
    arjun_res = iso(now_utc - timedelta(days=2))

    desk_requests = [
        {
            "id": "req_priya_counselling",
            "student_id": "stu_priya",
            "department": "Counselling",
            "category": "counselling",
            "status": "open",
            "assignee": "Unassigned",
            "created_at": priya_created,
            "first_response_at": None,
            "updated_at": priya_created,
            "redirected_count": 0,
        },
        {
            "id": "req_divya_counselling",
            "student_id": "stu_divya",
            "department": "Counselling",
            "category": "counselling",
            "status": "resolved",
            "assignee": "Meenakshi Iyer",
            "created_at": divya_created,
            "first_response_at": divya_resp,
            "updated_at": divya_res,
            "redirected_count": 0,
        },
        {
            "id": "req_arjun_comm",
            "student_id": "stu_arjun",
            "department": "Communication Lab",
            "category": "communication_practice",
            "status": "resolved",
            "assignee": "Sonia Nair",
            "created_at": arjun_created,
            "first_response_at": arjun_resp,
            "updated_at": arjun_res,
            "redirected_count": 0,
        },
    ]

    desk_request_events = [
        {
            "request_id": "req_priya_counselling",
            "event_type": "request_created",
            "occurred_at": priya_created,
            "department": "Counselling",
            "detail": "Submitted initial counselling intake request.",
        },
        {
            "request_id": "req_divya_counselling",
            "event_type": "request_created",
            "occurred_at": divya_created,
            "department": "Counselling",
            "detail": "Submitted initial counselling check-in request.",
        },
        {
            "request_id": "req_divya_counselling",
            "event_type": "staff_responded",
            "occurred_at": divya_resp,
            "department": "Counselling",
            "detail": "Counselling desk scheduled an appointment within two days.",
        },
        {
            "request_id": "req_divya_counselling",
            "event_type": "resolved",
            "occurred_at": divya_res,
            "department": "Counselling",
            "detail": "Follow-up support plan completed.",
        },
        {
            "request_id": "req_arjun_comm",
            "event_type": "request_created",
            "occurred_at": arjun_created,
            "department": "Communication Lab",
            "detail": "Requested presentation and seminar speaking practice.",
        },
        {
            "request_id": "req_arjun_comm",
            "event_type": "staff_responded",
            "occurred_at": arjun_resp,
            "department": "Communication Lab",
            "detail": "Completed first Communication Lab coaching session.",
        },
        {
            "request_id": "req_arjun_comm",
            "event_type": "resolved",
            "occurred_at": arjun_res,
            "department": "Communication Lab",
            "detail": "Completed second practice session and wrapped up support plan.",
        },
    ]

    staff_accounts = [
        ("inst_kavita", "kavita.rao@campus.edu", "Dr. Kavita Rao", "instructor", "Database Systems"),
        ("inst_arvind", "arvind.kulkarni@campus.edu", "Prof. Arvind Kulkarni", "instructor", "Probability and Statistics"),
        ("staff_counselling", "counselling.desk@campus.edu", "Meenakshi Iyer", "desk_staff", "Counselling"),
        ("staff_affairs", "affairs.desk@campus.edu", "Raghavendra Menon", "desk_staff", "Student Affairs"),
        ("staff_financial", "financial.desk@campus.edu", "Nandini Kulkarni", "desk_staff", "Financial Aid"),
        ("staff_hostel", "hostel.welfare@campus.edu", "Rajesh Nair", "desk_staff", "Hostel Welfare"),
        ("staff_career", "career.desk@campus.edu", "Vikramaditya Joshi", "desk_staff", "Career Mentor"),
        ("staff_communication", "communication.desk@campus.edu", "Sonia Nair", "desk_staff", "Communication Lab"),
        ("staff_flexibility", "flexibility.desk@campus.edu", "Dr. Ramesh Kulkarni", "desk_staff", "Academic Flexibility"),
        ("staff_mentor", "mentor.desk@campus.edu", "Prof. Nandita Sen", "desk_staff", "Faculty Mentor"),
        ("officer_lumen", "support.officer@campus.edu", "Deepak Malhotra", "support_officer", "Student Support"),
        ("oncall_lumen", "oncall.duty@campus.edu", "Anjali Deshmukh", "on_call_responder", "On-Call"),
        ("staff_manager", "services.manager@campus.edu", "Dr. Sunita Verma", "services_manager", "Student Services"),
        ("admin_lumen", "admin@campus.edu", "LUMEN Administrator", "campus_admin", "Administration"),
    ]

    return {
        "courses": COURSES,
        "assessments": ASSESSMENTS,
        "students": STUDENTS,
        "staff_accounts": staff_accounts,
        "enrollments": enrollments,
        "submissions": submissions,
        "attendance": attendance,
        "activity": activity,
        "pending_week_events": pending_week_events,
        "desk_requests": desk_requests,
        "desk_request_events": desk_request_events,
    }
