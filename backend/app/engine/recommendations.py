import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.config_loader import load_actions_config, load_engine_config
from backend.app.engine.signals import parse_iso
from backend.app.models import ActionItem, Assessment, Course, Finding, SignalObservation


def _reference_now(series_map: dict[tuple[str, str], list[dict[str, Any]]]) -> datetime:
    latest_dt: datetime | None = None
    for pts in series_map.values():
        for pt in pts:
            dt = parse_iso(pt["observed_at"])
            if latest_dt is None or dt > latest_dt:
                latest_dt = dt
    return latest_dt or datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc)


def build_p2_two_week_plan(
    db: Session,
    student_id: str,
    courses_by_id: dict[str, Course],
    ref_now: datetime,
) -> list[dict[str, Any]]:
    assessments = db.query(Assessment).filter(Assessment.student_id == student_id).all()
    horizon = ref_now + timedelta(days=14)
    upcoming = []
    for a in assessments:
        due_dt = parse_iso(a.due_at)
        if ref_now <= due_dt <= horizon:
            upcoming.append((due_dt, -float(a.weight_pct), a))
    if not upcoming:
        future_all = []
        for a in assessments:
            due_dt = parse_iso(a.due_at)
            if due_dt >= ref_now:
                future_all.append((due_dt, -float(a.weight_pct), a))
        upcoming = future_all

    upcoming.sort(key=lambda item: (item[0].date(), item[1], item[2].assessment_id))
    plan = []
    for idx, (due_dt, _neg_w, a) in enumerate(upcoming, start=1):
        c = courses_by_id.get(a.course_id)
        plan.append(
            {
                "step": idx,
                "assessment_id": a.assessment_id,
                "title": a.title,
                "course_id": a.course_id,
                "course_name": c.name if c else a.course_id,
                "due_at": a.due_at,
                "due_label": due_dt.strftime("%b %d"),
                "weight_pct": float(a.weight_pct),
            }
        )
    return plan


def evaluate_completed_actions_recovery(
    db: Session,
    student_id: str,
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
    cfg: dict[str, Any],
) -> tuple[int, int]:
    rec_cfg = cfg["recovery"]
    min_post = int(rec_cfg["min_post_observations"])
    min_dev_before = float(rec_cfg["min_dev_before"])
    rec_ratio = float(rec_cfg["recovering_ratio"])
    rec_dev_max = float(rec_cfg["recovering_dev_now_max"])
    worsen_delta = float(rec_cfg["worsening_delta"])

    completed = (
        db.query(ActionItem)
        .filter(ActionItem.student_id == student_id, ActionItem.status == "done")
        .order_by(ActionItem.completed_at.asc())
        .all()
    )

    consecutive_flat = 0
    worsening_count = 0

    for item in completed:
        if item.completed_at is None:
            continue
        comp_dt = item.completed_at
        if comp_dt.tzinfo is None:
            comp_dt = comp_dt.replace(tzinfo=timezone.utc)
        targets = json.loads(item.target_signals_json or "[]")
        target_courses = [item.course_id] if item.course_id else list({cid for cid, _ in series_map.keys() if cid != "__ALL__"})

        before_devs: list[float] = []
        after_devs: list[float] = []
        for cid in target_courses:
            for sig in targets:
                for pt in series_map.get((cid, sig), []):
                    pt_dt = parse_iso(pt["observed_at"])
                    dev = max(0.0, float(pt["z_score"]))
                    if pt_dt <= comp_dt:
                        before_devs.append(dev)
                    else:
                        after_devs.append(dev)

        dev_before = item.baseline_dev if item.baseline_dev is not None else (max(before_devs[-2:]) if before_devs else 0.0)
        if len(after_devs) < min_post:
            item.recovery_status = "PENDING"
            item.recovery_label = f"Waiting for {min_post - len(after_devs)} more observation(s) since you completed this."
            continue

        dev_now = sum(after_devs[-min_post:]) / min_post
        if dev_before <= min_dev_before:
            item.recovery_status = "FLAT"
            item.recovery_label = "Your trend since you did this remains steady within your usual range."
            consecutive_flat += 1
            continue

        r_val = 1.0 - (dev_now / dev_before)
        if r_val >= rec_ratio and dev_now < rec_dev_max:
            item.recovery_status = "RECOVERING"
            item.recovery_label = "Your trend since you did this is moving back inside your usual band."
            consecutive_flat = 0
        elif dev_now > dev_before + worsen_delta:
            item.recovery_status = "WORSENING"
            item.recovery_label = "Your trend since you did this moved further outside your usual band."
            worsening_count += 1
            consecutive_flat = 0
        else:
            item.recovery_status = "FLAT"
            item.recovery_label = "Your trend since you did this has stayed flat so far."
            consecutive_flat += 1

    db.flush()
    return consecutive_flat, worsening_count


def compute_current_deviation(
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
    course_id: str | None,
    target_signals: list[str],
) -> float:
    devs: list[float] = []
    cids = [course_id] if course_id else [c for c, _ in series_map.keys() if c != "__ALL__"]
    for cid in cids:
        for sig in target_signals:
            pts = series_map.get((cid, sig), [])
            if pts:
                devs.append(max(0.0, float(pts[-1]["z_score"])))
    return round(max(devs) if devs else 0.0, 4)


def sync_actions_for_student(
    db: Session,
    student_id: str,
    finding: Finding,
    pass_mark_notes: list[dict[str, Any]],
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
) -> dict[str, Any]:
    cfg = load_engine_config()
    action_templates = load_actions_config()
    courses = db.query(Course).filter(Course.student_id == student_id).all()
    courses_by_id = {c.course_id: c for c in courses}
    assessments = db.query(Assessment).filter(Assessment.student_id == student_id).order_by(Assessment.due_at.asc()).all()
    ref_now = _reference_now(series_map)

    consecutive_flat, worsening_count = evaluate_completed_actions_recovery(db, student_id, series_map, cfg)

    human_needed = False
    human_reason = ""
    if finding.primary_pattern == "P3" and finding.onset_at:
        onset_dt = parse_iso(finding.onset_at)
        if (ref_now - onset_dt).days >= int(cfg["recommendation"]["human_p3_persist_weeks"]) * 7:
            human_needed = True
            human_reason = "Engagement drift has persisted for three or more weeks."
    if worsening_count >= int(cfg["recommendation"]["human_worsening_actions"]):
        human_needed = True
        human_reason = "Two completed actions showed a worsening trend since completion."
    elif consecutive_flat >= int(cfg["recovery"]["flat_escalation_count"]):
        human_needed = True
        human_reason = "Two completed actions showed flat trend since completion; direct check-in or an alternative route is recommended."

    now = datetime.now(timezone.utc)
    existing_items = db.query(ActionItem).filter(ActionItem.student_id == student_id).all()
    suppressed_codes = {
        a.action_code
        for a in existing_items
        if a.status == "dismissed" and a.dismissed_until and a.dismissed_until.replace(tzinfo=timezone.utc) > now
    }
    done_codes = {a.action_code for a in existing_items if a.status == "done"}
    done_by_route_success = sum(1 for a in existing_items if a.status == "done" and a.recovery_status == "RECOVERING")
    open_items = [a for a in existing_items if a.status == "open"]

    active_patterns: list[str] = []
    if finding.state in ("CLEAR", "COMPOUND", "AMBIGUOUS") and finding.primary_pattern:
        active_patterns.append(finding.primary_pattern)
        if finding.secondary_pattern and finding.state == "COMPOUND":
            active_patterns.append(finding.secondary_pattern)
    elif pass_mark_notes:
        active_patterns.append("PASS_MARK_NOTE")

    from backend.app.wellbeing.db import WellbeingSessionLocal
    from backend.app.wellbeing.models import SupportRequest, WellbeingFinding

    wb_patterns: list[str] = []
    wb_scores: dict[str, float] = {}
    days_open_val = 0
    desk_department = "Student Services"
    routed_desk = "Campus Counselling Centre"

    wb_db = WellbeingSessionLocal()
    try:
        wb_finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == student_id).first()
        if wb_finding and wb_finding.state in ("EMERGING", "MULTIPLE_PERSISTENT"):
            wb_patterns = json.loads(wb_finding.patterns_json or "[]")
            wb_scores = json.loads(wb_finding.scores_json or "{}")
            if wb_finding.clarifying_routed_department:
                routed_desk = wb_finding.clarifying_routed_department
        open_req = (
            wb_db.query(SupportRequest)
            .filter(SupportRequest.student_id == student_id, SupportRequest.status != "resolved")
            .order_by(SupportRequest.created_at.asc())
            .first()
        )
        if open_req:
            c_dt = (
                open_req.created_at.replace(tzinfo=timezone.utc)
                if open_req.created_at.tzinfo is None
                else open_req.created_at
            )
            days_open_val = max(0, int((datetime.now(timezone.utc) - c_dt).total_seconds() // 86400))
            desk_department = open_req.department
    finally:
        wb_db.close()

    for wp in wb_patterns:
        if wp not in active_patterns:
            active_patterns.append(wp)

    if not active_patterns:
        for item in open_items:
            db.delete(item)
        db.flush()
        return {"human_route_recommended": human_needed, "human_reason": human_reason, "p2_plan": []}

    p2_plan = build_p2_two_week_plan(db, student_id, courses_by_id, ref_now) if "P2" in active_patterns else []

    budget = int(cfg["recommendation"]["weekly_budget_minutes"])
    max_open = int(cfg["recommendation"]["max_open"])
    scores_dict = json.loads(finding.scores_json or "{}")
    scores_dict.update(wb_scores)

    target_course_id = finding.course_id
    if not target_course_id and pass_mark_notes:
        target_course_id = pass_mark_notes[0]["course_id"]
    course_obj = courses_by_id.get(target_course_id) if target_course_id else (courses[0] if courses else None)
    cname = course_obj.name if course_obj else "your course"
    instructor_name = course_obj.instructor if course_obj else "your instructor"

    next_assess = None
    for a in assessments:
        if (not target_course_id or a.course_id == target_course_id) and parse_iso(a.due_at) >= ref_now:
            next_assess = a
            break
    if not next_assess and assessments:
        next_assess = assessments[-1]

    topic_tags = json.loads(next_assess.topic_tags_json) if next_assess else ["core concepts"]
    topic_tags_text = ", ".join(t.replace("-", " ") for t in topic_tags[:2]) or "core concepts"
    next_title = next_assess.title if next_assess else "the next assessment"
    next_deadline_date = parse_iso(next_assess.due_at).strftime("%b %d") if next_assess else "the next deadline"
    next_weight_pct = round(next_assess.weight_pct) if next_assess else 15

    sc_series = series_map.get((course_obj.course_id, "score_ratio"), []) if course_obj else []
    baseline_pct = round(sc_series[-1]["baseline_mu"] * 100) if sc_series else 80
    recent_pct = round(sc_series[-1]["value"] * 100) if sc_series else 70

    late_series = series_map.get((course_obj.course_id, "lateness_h"), []) if course_obj else []
    if not late_series:
        for (_, sig_k), pts in series_map.items():
            if sig_k == "lateness_h" and pts:
                late_series = pts
                break
    if late_series:
        mu_h = float(late_series[-1]["baseline_mu"])
        baseline_timing_str = f"{round(abs(mu_h))}h early" if mu_h <= 0 else f"{round(mu_h)}h late"
    else:
        baseline_timing_str = "on your usual schedule"

    act_series = series_map.get((course_obj.course_id, "activity_log"), []) if course_obj else []
    baseline_act = round(float(act_series[-1]["meta"].get("event_count", 20))) if act_series else 20
    recent_act = round(float(act_series[-1]["meta"].get("event_count", 12))) if act_series else 12

    load_series = series_map.get(("__ALL__", "load_index"), [])
    load_vals = [pt["value"] for pt in load_series]
    median_load_pct = round(sorted(load_vals)[len(load_vals) // 2]) if load_vals else 20
    peak_load_pct = round(max(load_vals)) if load_vals else 40

    seq_summary = "; ".join(f"{p['course_name']} {p['title']} ({p['weight_pct']:.0f}%, due {p['due_label']})" for p in p2_plan[:3])
    if not seq_summary:
        seq_summary = f"{next_title} ({next_weight_pct}%, due {next_deadline_date})"

    fmt_ctx = {
        "course_name": cname,
        "instructor_name": instructor_name,
        "topic_tags_text": topic_tags_text,
        "next_assessment_title": next_title,
        "next_deadline_date": next_deadline_date,
        "next_weight_pct": next_weight_pct,
        "baseline_pct": baseline_pct,
        "recent_pct": recent_pct,
        "pass_mark_pct": round(float(cfg["pass_mark_threshold"]) * 100),
        "baseline_timing": baseline_timing_str,
        "peak_load_pct": peak_load_pct,
        "median_load_pct": median_load_pct,
        "sequence_summary": seq_summary,
        "recent_activity": recent_act,
        "baseline_activity": baseline_act,
        "days_open": days_open_val,
        "desk_department": desk_department,
        "routed_desk": routed_desk,
    }

    candidates: list[tuple[float, dict[str, Any]]] = []
    for tmpl in action_templates:
        pat = tmpl["pattern"]
        if pat not in active_patterns and not (human_needed and pat == "ESCALATION"):
            continue
        if tmpl["id"] in suppressed_codes or tmpl["id"] in done_codes:
            continue
        pre = tmpl.get("preconditions", {})
        if pre.get("human_escalation") and not human_needed:
            continue

        pattern_fit = float(scores_dict.get(pat, 0.55))
        if pat == "W3":
            pattern_fit = max(pattern_fit, 0.92)
        if pat == "ESCALATION":
            pattern_fit = 0.90
        effort = int(tmpl["effort_minutes"])
        feasibility = 0.25 if effort <= budget else 0.05
        if effort <= 15:
            feasibility += 0.12
        if next_assess and (parse_iso(next_assess.due_at) - ref_now).days >= 1:
            feasibility += 0.10
        past_success = 0.10 * min(2, done_by_route_success)
        fatigue = 0.05 * len(open_items)
        rank = round(pattern_fit + feasibility + past_success - fatigue, 4)
        candidates.append((rank, tmpl))

    candidates.sort(key=lambda x: (-x[0], x[1]["id"]))
    selected = candidates[:max_open]

    for old in open_items:
        db.delete(old)
    db.flush()

    for idx, (rank_val, tmpl) in enumerate(selected):
        c_id = target_course_id if tmpl["pattern"] in ("P1", "P3", "PASS_MARK_NOTE", "ESCALATION") else None
        db.add(
            ActionItem(
                id=f"act_{secrets.token_hex(6)}",
                student_id=student_id,
                finding_id=finding.id,
                action_code=tmpl["id"],
                pattern=tmpl["pattern"],
                route=tmpl["route"],
                title=tmpl["title_template"].format(**fmt_ctx),
                body=tmpl["body_template"].format(**fmt_ctx),
                why_this_fits=tmpl["why_template"].format(**fmt_ctx),
                effort_minutes=int(tmpl["effort_minutes"]),
                target_signals_json=json.dumps(tmpl.get("target_signals", [])),
                course_id=c_id,
                status="open",
                is_primary=(idx == 0),
                rank_score=rank_val,
                created_at=now,
                updated_at=now,
            )
        )
    db.flush()
    return {"human_route_recommended": human_needed, "human_reason": human_reason, "p2_plan": p2_plan}
