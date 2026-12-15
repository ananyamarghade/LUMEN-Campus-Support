import json
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from backend.app.config_loader import load_engine_config, load_patterns_config
from backend.app.engine.capsule import ALLOWED_SECTIONS
from backend.app.engine.detector import _select_question, strength_from_score
from backend.app.engine.recommendations import build_p2_two_week_plan
from backend.app.engine.runway import compute_recovery_runway
from backend.app.engine.signals import parse_iso, week_index_for_dt
from backend.app.models import (
    ActionItem,
    Assessment,
    CanonicalEvent,
    CapsuleAccessLog,
    ContextCapsule,
    Course,
    DeadLetterEvent,
    Finding,
    IntegrationSource,
    QuestionResponse,
    SignalObservation,
    Student,
    SyncRun,
)
from backend.app.wellbeing.config import load_templates_config


def _chart_meta(
    sig_name: str,
    points: list[dict[str, Any]],
    onset_at: str | None,
    cname: str,
) -> dict[str, Any]:
    charts_tpl = load_templates_config().get("charts") or {}
    onset_lbl = parse_iso(onset_at).strftime("%b %d") if onset_at else ""
    has_alarm = bool(points and any(p.get("in_alarm") for p in points[-2:]))
    if sig_name == "score_ratio":
        title = (
            str(charts_tpl.get("score_title_down", "Marks dipped since {onset_label}")).format(onset_label=onset_lbl or "recently")
            if (has_alarm and onset_lbl)
            else str(charts_tpl.get("score_title_up", "Marks stayed near your usual range"))
        )
        return {
            "title": f"{cname}: {title}" if cname else title,
            "caption": str(charts_tpl.get("score_caption", "")),
            "info": str(charts_tpl.get("score_info", "")),
            "unit_label": "% marks",
            "onset_label": onset_lbl or None,
        }
    if sig_name == "lateness_h":
        title = (
            str(charts_tpl.get("lateness_title_late", "Work came in late since {onset_label}")).format(onset_label=onset_lbl or "recently")
            if (has_alarm and onset_lbl)
            else str(charts_tpl.get("lateness_title_steady", "You turned work in near your usual time"))
        )
        return {
            "title": f"{cname}: {title}" if cname else title,
            "caption": str(charts_tpl.get("lateness_caption", "")),
            "info": str(charts_tpl.get("lateness_info", "")),
            "unit_label": "hours",
            "onset_label": onset_lbl or None,
        }
    if sig_name == "activity_log":
        title = (
            str(charts_tpl.get("activity_title_down", "Activity dipped since {onset_label}")).format(onset_label=onset_lbl or "recently")
            if (has_alarm and onset_lbl)
            else str(charts_tpl.get("activity_title_steady", "Course activity stayed inside your usual range"))
        )
        return {
            "title": f"{cname}: {title}" if cname else title,
            "caption": str(charts_tpl.get("activity_caption", "")),
            "info": str(charts_tpl.get("activity_info", "")),
            "unit_label": "activity log",
            "onset_label": onset_lbl or None,
        }
    if sig_name == "attendance_rate":
        title = (
            str(charts_tpl.get("attendance_title_down", "Attendance dipped since {onset_label}")).format(onset_label=onset_lbl or "recently")
            if (has_alarm and onset_lbl)
            else str(charts_tpl.get("attendance_title_steady", "Class attendance stayed steady"))
        )
        return {
            "title": f"{cname}: {title}" if cname else title,
            "caption": str(charts_tpl.get("attendance_caption", "")),
            "info": str(charts_tpl.get("attendance_info", "")),
            "unit_label": "% present",
            "onset_label": onset_lbl or None,
        }
    return {
        "title": str(charts_tpl.get("load_index_title", "Upcoming tasks and weekly course weight")),
        "caption": str(charts_tpl.get("load_index_caption", "")),
        "info": str(charts_tpl.get("load_index_info", "")),
        "unit_label": "% weight",
        "onset_label": None,
    }


def _group_signals(obs_rows: list[SignalObservation]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for o in obs_rows:
        key = (o.course_id, o.signal_name)
        grouped.setdefault(key, []).append(
            {
                "observed_at": o.observed_at,
                "week_index": o.week_index,
                "value": o.value,
                "baseline_mu": o.baseline_mu,
                "baseline_sigma": o.baseline_sigma,
                "band_low": round(o.baseline_mu - o.baseline_sigma, 4),
                "band_high": round(o.baseline_mu + o.baseline_sigma, 4),
                "z_score": o.z_score,
                "cusum": o.cusum,
                "in_alarm": o.in_alarm,
                "onset_at": o.onset_at,
                "meta": json.loads(o.meta_json or "{}"),
            }
        )
    return grouped


def _get_open_question_for_finding(db: Session, finding: Finding | None, course_name: str) -> dict[str, Any] | None:
    if not finding or finding.state != "AMBIGUOUS":
        return None
    scores = json.loads(finding.scores_json or "{}")
    if len(scores) < 2:
        return None
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    q = _select_question(ranked[0][0], ranked[1][0], course_name, finding, db, load_engine_config())
    if q:
        q["finding_id"] = finding.id
    return q


def _reference_dt(obs_rows: list[SignalObservation]) -> datetime:
    if not obs_rows:
        return datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc)
    latest = max(parse_iso(o.observed_at) for o in obs_rows)
    return latest


def serialize_finding(db: Session, student_id: str, finding: Finding | None) -> dict[str, Any] | None:
    if not finding:
        return None
    patterns_cfg = load_patterns_config()
    cfg = load_engine_config()
    courses = {c.course_id: c.name for c in db.query(Course).filter(Course.student_id == student_id).all()}
    cname = courses.get(finding.course_id, "Multiple courses") if finding.course_id else "Multiple courses"
    scores = json.loads(finding.scores_json or "{}")
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    ranked_patterns = [
        {
            "pattern": pcode,
            "label": patterns_cfg[pcode]["label"],
            "strength_label": strength_from_score(sc, cfg),
        }
        for pcode, sc in ranked
    ]
    ledger = json.loads(finding.evidence_ledger_json or "{}")
    rivals = json.loads(finding.rivals_json or "[]")
    what_changes = json.loads(finding.what_would_change_this_json or "[]")
    open_q = _get_open_question_for_finding(db, finding, cname)

    return {
        "id": finding.id,
        "state": finding.state,
        "primary_pattern": finding.primary_pattern,
        "primary_label": patterns_cfg[finding.primary_pattern]["label"] if finding.primary_pattern in patterns_cfg else None,
        "secondary_pattern": finding.secondary_pattern,
        "secondary_label": patterns_cfg[finding.secondary_pattern]["label"] if finding.secondary_pattern in patterns_cfg else None,
        "course_id": finding.course_id,
        "course_name": cname,
        "strength_label": finding.strength_label,
        "onset_at": finding.onset_at,
        "onset_label": parse_iso(finding.onset_at).strftime("%b %d") if finding.onset_at else None,
        "summary_text": finding.summary_text,
        "ranked_patterns": ranked_patterns,
        "evidence_ledger": ledger,
        "rivals": rivals,
        "what_would_change_this": what_changes,
        "open_question": open_q,
        "is_resolved": finding.is_resolved,
        "resolved_at": finding.resolved_at.isoformat() if finding.resolved_at else None,
        "updated_at": finding.updated_at.isoformat() if finding.updated_at else None,
    }


def serialize_action(item: ActionItem, courses: dict[str, Course]) -> dict[str, Any]:
    c = courses.get(item.course_id) if item.course_id else None
    return {
        "id": item.id,
        "finding_id": item.finding_id,
        "action_code": item.action_code,
        "pattern": item.pattern,
        "route": item.route,
        "title": item.title,
        "body": item.body,
        "why_this_fits": item.why_this_fits,
        "effort_minutes": item.effort_minutes,
        "target_signals": json.loads(item.target_signals_json or "[]"),
        "course_id": item.course_id,
        "course_name": c.name if c else None,
        "status": item.status,
        "is_primary": item.is_primary,
        "recovery_status": item.recovery_status,
        "recovery_label": item.recovery_label,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


def build_home_payload(db: Session, student: Student) -> dict[str, Any]:
    finding = (
        db.query(Finding)
        .filter(Finding.student_id == student.id, Finding.finding_key == "PRIMARY")
        .first()
    )
    courses = db.query(Course).filter(Course.student_id == student.id).all()
    course_names = {c.course_id: c.name for c in courses}
    obs_rows = (
        db.query(SignalObservation)
        .filter(SignalObservation.student_id == student.id)
        .order_by(SignalObservation.observed_at.asc())
        .all()
    )
    ref_now = _reference_dt(obs_rows)

    load_rows = [o for o in obs_rows if o.course_id == "__ALL__" and o.signal_name == "load_index"]
    median_load = float(np.median([o.value for o in load_rows])) if load_rows else 20.0

    assessments = (
        db.query(Assessment)
        .filter(Assessment.student_id == student.id)
        .order_by(Assessment.due_at.asc())
        .all()
    )
    upcoming_all = [a for a in assessments if parse_iso(a.due_at) >= ref_now]
    weekly_weights: dict[int, float] = {}
    for a in assessments:
        wk = week_index_for_dt(parse_iso(a.due_at))
        weekly_weights[wk] = weekly_weights.get(wk, 0.0) + float(a.weight_pct)

    next_deadlines = []
    for a in upcoming_all[:3]:
        due_dt = parse_iso(a.due_at)
        wk = week_index_for_dt(due_dt)
        wk_load = weekly_weights.get(wk, float(a.weight_pct))
        load_level = "elevated" if (median_load > 0 and wk_load >= median_load * 1.5) else "normal"
        next_deadlines.append(
            {
                "assessment_id": a.assessment_id,
                "course_id": a.course_id,
                "course_name": course_names.get(a.course_id, a.course_id),
                "title": a.title,
                "due_at": a.due_at,
                "due_label": due_dt.strftime("%b %d"),
                "weight_pct": a.weight_pct,
                "week_load_pct": round(wk_load, 1),
                "load_level": load_level,
            }
        )

    charts_tpl = load_templates_config().get("charts") or {}
    cutoff_14d = ref_now + timedelta(days=14)
    strip_items = []
    for a in upcoming_all:
        due_dt = parse_iso(a.due_at)
        if due_dt > cutoff_14d:
            continue
        wk = week_index_for_dt(due_dt)
        wk_load = weekly_weights.get(wk, float(a.weight_pct))
        elevated = bool(median_load > 0 and wk_load >= median_load * 1.5)
        strip_items.append(
            {
                "assessment_id": a.assessment_id,
                "course_name": course_names.get(a.course_id, a.course_id),
                "title": a.title,
                "due_label": due_dt.strftime("%b %d"),
                "weight_pct": round(float(a.weight_pct), 1),
                "week_load_pct": round(wk_load, 1),
                "elevated": elevated,
            }
        )
    deadline_strip = {
        "title": str(charts_tpl.get("deadline_strip_title", "Next 14 days of task weights")),
        "caption": str(charts_tpl.get("deadline_strip_caption", "")),
        "info": str(charts_tpl.get("deadline_strip_info", "")),
        "median_load_pct": round(median_load, 1),
        "items": strip_items,
    }

    what_changed_timeline: list[dict[str, Any]] = []
    seen_tl: set[tuple[str, str]] = set()
    for o in obs_rows:
        if o.in_alarm and o.onset_at:
            cname = course_names.get(o.course_id, o.course_id)
            lbl = parse_iso(o.onset_at).strftime("%b %d")
            key = (o.course_id, o.signal_name)
            if key not in seen_tl:
                seen_tl.add(key)
                what_changed_timeline.append(
                    {
                        "date_label": lbl,
                        "title": f"Change started in {cname}",
                        "source": "Campus LMS",
                    }
                )

    integrations = (
        db.query(IntegrationSource)
        .filter(IntegrationSource.student_id == student.id)
        .order_by(IntegrationSource.last_synced_at.desc())
        .all()
    )
    last_synced = next((i.last_synced_at.isoformat() for i in integrations if i.last_synced_at), None)

    f_serialized = serialize_finding(db, student.id, finding)
    ledger = f_serialized["evidence_ledger"] if f_serialized else {}
    pass_mark_notes = ledger.get("pass_mark_notes", [])
    open_question = f_serialized["open_question"] if f_serialized else None

    if not integrations:
        headline = "No academic data source is connected yet."
        summary = "Connect Campus LMS or upload a CSV export in Integrations to build your usual range."
        state = "NO_SOURCE"
    elif not f_serialized:
        headline = "Collecting your early coursework records."
        summary = "Sync an integration to compute your usual range."
        state = "INSUFFICIENT_EVIDENCE"
    elif f_serialized["state"] == "HEALTHY":
        headline = f_serialized["summary_text"]
        summary = "All tracked coursework and attendance sit inside your usual range."
        state = "HEALTHY"
    elif f_serialized["state"] == "INSUFFICIENT_EVIDENCE":
        headline = "Building your usual range."
        summary = f_serialized["summary_text"]
        state = "INSUFFICIENT_EVIDENCE"
    else:
        cname = f_serialized["course_name"]
        since_part = f" since {f_serialized['onset_label']}" if f_serialized["onset_label"] else ""
        pat_label = f_serialized["primary_label"] or "Coursework change"
        headline = f"{pat_label} in {cname}{since_part} ({f_serialized['strength_label']})."
        summary = f_serialized["summary_text"]
        state = f_serialized["state"]

    return {
        "student": {"id": student.id, "name": student.name, "email": student.email},
        "important_change": {
            "finding_id": f_serialized["id"] if f_serialized else None,
            "state": state,
            "headline": headline,
            "summary": summary,
            "course_id": f_serialized["course_id"] if f_serialized else None,
            "course_name": f_serialized["course_name"] if f_serialized else None,
            "since": f_serialized["onset_label"] if f_serialized else None,
            "strength_label": f_serialized["strength_label"] if f_serialized else "weak",
            "primary_pattern": f_serialized["primary_pattern"] if f_serialized else None,
            "secondary_pattern": f_serialized["secondary_pattern"] if f_serialized else None,
        },
        "pass_mark_notes": pass_mark_notes,
        "open_question": open_question,
        "next_deadlines": next_deadlines,
        "deadline_strip": deadline_strip,
        "what_changed_timeline": what_changed_timeline,
        "last_synced_at": last_synced,
        "connected_sources_count": len(integrations),
    }


def build_academic_health_payload(db: Session, student: Student) -> dict[str, Any]:
    courses = db.query(Course).filter(Course.student_id == student.id).order_by(Course.course_id.asc()).all()
    obs_rows = (
        db.query(SignalObservation)
        .filter(SignalObservation.student_id == student.id)
        .order_by(SignalObservation.observed_at.asc())
        .all()
    )
    grouped = _group_signals(obs_rows)

    assessments_all = (
        db.query(Assessment)
        .filter(Assessment.student_id == student.id)
        .order_by(Assessment.due_at.asc())
        .all()
    )
    score_events = (
        db.query(CanonicalEvent)
        .filter(CanonicalEvent.student_id == student.id, CanonicalEvent.event_type == "score_posted")
        .all()
    )
    graded_pct_map: dict[str, float] = {}
    for ev in score_events:
        p = json.loads(ev.payload_json)
        if float(p.get("max_score", 0)) > 0:
            graded_pct_map[str(p["assessment_id"])] = round(float(p["score"]) / float(p["max_score"]) * 100.0, 1)

    charts_tpl = load_templates_config().get("charts") or {}
    course_cards = []
    for c in courses:
        sig_dict: dict[str, Any] = {}
        for sig_name in ("score_ratio", "lateness_h", "activity_log", "attendance_rate"):
            pts = grouped.get((c.course_id, sig_name), [])
            latest = pts[-1] if pts else None
            onset_at = latest["onset_at"] if latest else None
            sig_dict[sig_name] = {
                "points": pts,
                "latest_value": latest["value"] if latest else None,
                "mu": latest["baseline_mu"] if latest else None,
                "sigma": latest["baseline_sigma"] if latest else None,
                "band_low": latest["band_low"] if latest else None,
                "band_high": latest["band_high"] if latest else None,
                "in_alarm": latest["in_alarm"] if latest else False,
                "onset_at": onset_at,
                "chart_meta": _chart_meta(sig_name, pts, onset_at, c.name),
            }
        c_assess = [a for a in assessments_all if a.course_id == c.course_id]
        comp_w = 0.0
        w_sum = 0.0
        total_w = 0.0
        st_items = []
        for a in c_assess:
            w = float(a.weight_pct)
            total_w += w
            sc = graded_pct_map.get(a.assessment_id)
            if sc is not None:
                comp_w += w
                w_sum += (sc / 100.0) * w
            st_items.append({"title": a.title, "weight_pct": round(w, 1), "score_pct": sc})
        standing = {
            "completed_weight_pct": round(comp_w, 1),
            "remaining_weight_pct": round(max(0.0, total_w - comp_w), 1),
            "weighted_standing_pct": round((w_sum / comp_w) * 100.0, 1) if comp_w > 0 else 0.0,
            "caption": str(charts_tpl.get("standing_caption", "")),
            "info": str(charts_tpl.get("standing_info", "")),
            "items": st_items,
        }
        course_cards.append(
            {
                "course_id": c.course_id,
                "code": c.code,
                "name": c.name,
                "instructor": c.instructor,
                "signals": sig_dict,
                "standing": standing,
            }
        )

    load_pts = grouped.get(("__ALL__", "load_index"), [])
    med_load = round(float(np.median([p["value"] for p in load_pts])), 1) if load_pts else 0.0

    finding = (
        db.query(Finding)
        .filter(Finding.student_id == student.id, Finding.finding_key == "PRIMARY")
        .first()
    )
    f_serialized = serialize_finding(db, student.id, finding)
    runway = compute_recovery_runway(db, student.id, finding) if finding else None

    return {
        "courses": course_cards,
        "load_index": {
            "median_load_pct": med_load,
            "points": load_pts,
            "chart_meta": _chart_meta("load_index", load_pts, None, ""),
        },
        "finding": f_serialized,
        "runway": runway,
    }


def build_action_plan_payload(db: Session, student: Student) -> dict[str, Any]:
    courses = {c.course_id: c for c in db.query(Course).filter(Course.student_id == student.id).all()}
    actions = (
        db.query(ActionItem)
        .filter(ActionItem.student_id == student.id, ActionItem.status == "open")
        .order_by(ActionItem.is_primary.desc(), ActionItem.rank_score.desc())
        .all()
    )
    serialized = [serialize_action(a, courses) for a in actions]
    primary = serialized[0] if serialized else None
    secondary = serialized[1:3]

    finding = (
        db.query(Finding)
        .filter(Finding.student_id == student.id, Finding.finding_key == "PRIMARY")
        .first()
    )
    obs_rows = (
        db.query(SignalObservation)
        .filter(SignalObservation.student_id == student.id)
        .order_by(SignalObservation.observed_at.asc())
        .all()
    )
    ref_now = _reference_dt(obs_rows)
    p2_plan = (
        build_p2_two_week_plan(db, student.id, courses, ref_now)
        if finding and ("P2" in (finding.primary_pattern or "", finding.secondary_pattern or ""))
        else []
    )

    done_actions = db.query(ActionItem).filter(ActionItem.student_id == student.id, ActionItem.status == "done").all()
    worsening_count = sum(1 for a in done_actions if a.recovery_status == "WORSENING")
    flat_count = sum(1 for a in done_actions if a.recovery_status == "FLAT")
    p3_persists = bool(
        finding and finding.primary_pattern == "P3" and finding.onset_at and (ref_now - parse_iso(finding.onset_at)).days >= 21
    )
    human_recommended = p3_persists or worsening_count >= 2 or flat_count >= 2
    human_reason = (
        "Engagement drift persisted three weeks or longer."
        if p3_persists
        else "Two recent actions showed a flat or worsening trend since completion."
        if (worsening_count >= 2 or flat_count >= 2)
        else "Optional direct support if you want to talk through your academic plan."
    )

    course_obj = courses.get(finding.course_id) if finding and finding.course_id else (next(iter(courses.values()), None))
    human_contacts = [
        {
            "role": "Academic Adviser",
            "name": "Student Academic Advising Office",
            "note": "Share a Context Capsule before your appointment so your adviser starts with full context.",
        },
        {
            "role": "Course Instructor",
            "name": course_obj.instructor if course_obj else "Course Instructor",
            "note": f"Office hours for {course_obj.name}" if course_obj else "Course office hours",
        },
        {
            "role": "Campus Counselling",
            "name": "Student Support and Counselling",
            "note": "Confidential pacing and wellbeing support. Nothing is sent automatically.",
        },
    ]

    capsules = (
        db.query(ContextCapsule)
        .filter(ContextCapsule.student_id == student.id)
        .order_by(ContextCapsule.created_at.desc())
        .all()
    )
    capsule_list = []
    for cap in capsules:
        logs = (
            db.query(CapsuleAccessLog)
            .filter(CapsuleAccessLog.capsule_id == cap.id)
            .order_by(CapsuleAccessLog.accessed_at.desc())
            .all()
        )
        capsule_list.append(
            {
                "id": cap.id,
                "token": cap.token,
                "title": cap.title,
                "sections": json.loads(cap.sections_json),
                "expires_at": cap.expires_at.isoformat(),
                "view_limit": cap.view_limit,
                "view_count": cap.view_count,
                "revoked": cap.revoked,
                "created_at": cap.created_at.isoformat(),
                "access_log": [
                    {
                        "id": lg.id,
                        "accessed_at": lg.accessed_at.isoformat(),
                        "viewer_context": lg.viewer_context,
                        "sections_shared": json.loads(lg.sections_shared_json),
                    }
                    for lg in logs
                ],
            }
        )

    return {
        "primary_action": primary,
        "secondary_actions": secondary,
        "p2_plan": p2_plan,
        "human_route": {
            "recommended": human_recommended,
            "reason": human_reason,
            "contacts": human_contacts,
        },
        "capsules": capsule_list,
    }


def build_progress_payload(db: Session, student: Student) -> dict[str, Any]:
    courses = {c.course_id: c for c in db.query(Course).filter(Course.student_id == student.id).all()}
    obs_rows = (
        db.query(SignalObservation)
        .filter(SignalObservation.student_id == student.id)
        .order_by(SignalObservation.observed_at.asc())
        .all()
    )
    grouped = _group_signals(obs_rows)

    done_actions = (
        db.query(ActionItem)
        .filter(ActionItem.student_id == student.id, ActionItem.status == "done")
        .order_by(ActionItem.completed_at.desc())
        .all()
    )
    completed_list = []
    for a in done_actions:
        targets = json.loads(a.target_signals_json or "[]")
        sig = targets[0] if targets else "score_ratio"
        cid = a.course_id or (next(iter(courses.keys()), "__ALL__"))
        pts = grouped.get((cid, sig), [])
        item_dict = serialize_action(a, courses)
        item_dict["trend_signal"] = sig
        item_dict["trend_points"] = pts
        completed_dt = (
            a.completed_at.replace(tzinfo=timezone.utc)
            if (a.completed_at and a.completed_at.tzinfo is None)
            else a.completed_at
        )
        item_dict["action_marker_label"] = (
            f"W{week_index_for_dt(completed_dt)}.{max(1, len(pts) - 1)}"
            if (completed_dt and pts)
            else None
        )
        cname = courses[cid].name if cid in courses else ""
        item_dict["chart_meta"] = _chart_meta(sig, pts, None, cname)
        completed_list.append(item_dict)

    resolved_findings = (
        db.query(Finding)
        .filter(Finding.student_id == student.id, Finding.is_resolved == True)
        .order_by(Finding.resolved_at.desc())
        .all()
    )

    timeline: list[dict[str, Any]] = []
    for o in obs_rows:
        if o.in_alarm and o.onset_at == o.observed_at:
            cname = courses[o.course_id].name if o.course_id in courses else o.course_id
            timeline.append(
                {
                    "timestamp": o.observed_at,
                    "kind": "onset",
                    "title": f"Shift began in {cname} ({o.signal_name.replace('_', ' ')})",
                }
            )
    for a in done_actions:
        if a.completed_at:
            timeline.append(
                {
                    "timestamp": a.completed_at.isoformat(),
                    "kind": "action_done",
                    "title": f"Completed: {a.title}",
                }
            )
    responses = db.query(QuestionResponse).filter(QuestionResponse.student_id == student.id).all()
    for r in responses:
        timeline.append(
            {
                "timestamp": r.answered_at.isoformat(),
                "kind": "question_answered",
                "title": f"Clarifying question answered ({r.selected_option.replace('_', ' ')})",
            }
        )
    timeline.sort(key=lambda x: x["timestamp"], reverse=True)

    return {
        "completed_actions": completed_list,
        "resolved_findings": [serialize_finding(db, student.id, f) for f in resolved_findings],
        "episode_timeline": timeline,
    }


def serialize_integration(db: Session, src: IntegrationSource) -> dict[str, Any]:
    runs = (
        db.query(SyncRun)
        .filter(SyncRun.integration_id == src.id)
        .order_by(SyncRun.started_at.desc())
        .limit(10)
        .all()
    )
    dead_letters = (
        db.query(DeadLetterEvent)
        .filter(DeadLetterEvent.integration_id == src.id)
        .order_by(DeadLetterEvent.created_at.desc())
        .limit(20)
        .all()
    )
    return {
        "id": src.id,
        "provider": src.provider,
        "display_name": src.display_name,
        "base_url": src.base_url,
        "scopes": json.loads(src.scopes_json),
        "status": src.status,
        "last_synced_at": src.last_synced_at.isoformat() if src.last_synced_at else None,
        "runs": [
            {
                "id": r.id,
                "trigger_type": r.trigger_type,
                "status": r.status,
                "fetched_count": r.fetched_count,
                "accepted_count": r.accepted_count,
                "duplicate_count": r.duplicate_count,
                "rejected_count": r.rejected_count,
                "error_detail": r.error_detail,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in runs
        ],
        "dead_letters": [
            {
                "id": dl.id,
                "event_type": dl.event_type,
                "failure_reason": dl.failure_reason,
                "replayed": dl.replayed,
                "created_at": dl.created_at.isoformat(),
                "payload": json.loads(dl.payload_json),
            }
            for dl in dead_letters
        ],
    }
