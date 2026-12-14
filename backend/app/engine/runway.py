from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy.orm import Session

from backend.app.config_loader import load_engine_config
from backend.app.engine.recommendations import build_p2_two_week_plan
from backend.app.engine.signals import parse_iso
from backend.app.models import Assessment, CanonicalEvent, Course, Finding, SignalObservation


def compute_recovery_runway(
    db: Session,
    student_id: str,
    finding: Finding,
    target_pct: float | None = None,
) -> dict[str, Any]:
    cfg = load_engine_config()
    runway_cfg = cfg.get("runway") or {}
    courses = db.query(Course).filter(Course.student_id == student_id).all()
    courses_by_id = {c.course_id: c for c in courses}

    all_obs = (
        db.query(SignalObservation)
        .filter(SignalObservation.student_id == student_id)
        .order_by(SignalObservation.observed_at.asc())
        .all()
    )
    latest_dt = parse_iso(all_obs[-1].observed_at) if all_obs else datetime.now(timezone.utc)

    course_id = finding.course_id
    if not course_id and courses:
        course_id = courses[0].course_id

    course_obj = courses_by_id.get(course_id) if course_id else None
    course_name = course_obj.name if course_obj else "Your Course"

    score_obs = [
        o for o in all_obs if o.course_id == course_id and o.signal_name == "score_ratio"
    ]
    mu = float(score_obs[-1].baseline_mu) if score_obs else float(runway_cfg.get("default_mu", 0.80))
    sigma = float(score_obs[-1].baseline_sigma) if score_obs else float(runway_cfg.get("default_sigma", 0.05))
    band_mult = float(runway_cfg.get("band_sigma_multiplier", 1.0))
    threshold_ratio = max(0.0, mu - band_mult * sigma)
    threshold_pct = round(threshold_ratio * 100)
    usual_low_pct = threshold_pct
    usual_high_pct = min(100, round((mu + band_mult * sigma) * 100))

    default_target = float(runway_cfg.get("default_target_ratio", 0.78))
    target_ratio = (float(target_pct) / 100.0) if target_pct is not None else max(threshold_ratio, default_target)
    target_ratio = max(0.0, min(1.0, target_ratio))
    chosen_pct = round(target_ratio * 100, 1)

    assessments = (
        db.query(Assessment)
        .filter(Assessment.student_id == student_id, Assessment.course_id == course_id)
        .order_by(Assessment.due_at.asc())
        .all()
    )

    score_events = (
        db.query(CanonicalEvent)
        .filter(
            CanonicalEvent.student_id == student_id,
            CanonicalEvent.course_id == course_id,
            CanonicalEvent.event_type == "score_posted",
        )
        .all()
    )
    graded_ratios: dict[str, float] = {}
    for ev in score_events:
        p = json.loads(ev.payload_json)
        graded_ratios[str(p["assessment_id"])] = float(p["score"]) / float(p["max_score"])

    completed_weight = 0.0
    weighted_sum = 0.0
    next_assessment: Assessment | None = None
    for a in assessments:
        if a.assessment_id in graded_ratios:
            completed_weight += float(a.weight_pct)
            weighted_sum += graded_ratios[a.assessment_id] * float(a.weight_pct)
        elif next_assessment is None:
            next_assessment = a

    current_standing_pct = round((weighted_sum / completed_weight) * 100, 1) if completed_weight > 0 else 0.0

    if next_assessment:
        next_weight = float(next_assessment.weight_pct)
        projected_standing_pct = round(
            ((weighted_sum + target_ratio * next_weight) / (completed_weight + next_weight)) * 100, 1
        )
        next_info = {
            "assessment_id": next_assessment.assessment_id,
            "title": next_assessment.title,
            "weight_pct": next_weight,
            "due_at": next_assessment.due_at,
            "due_label": parse_iso(next_assessment.due_at).strftime("%b %d"),
        }
    else:
        projected_standing_pct = current_standing_pct
        next_info = None

    lands_in_band = target_ratio >= threshold_ratio
    p2_plan = (
        build_p2_two_week_plan(db, student_id, courses_by_id, latest_dt)
        if finding.primary_pattern == "P2" or finding.secondary_pattern == "P2"
        else []
    )

    return {
        "finding_id": finding.id,
        "course_id": course_id,
        "course_name": course_name,
        "calculation_note": "Planning calculation from your course weights and your usual range, not a prediction of future grades.",
        "baseline_band": {
            "mu_pct": round(mu * 100, 1),
            "threshold_pct": threshold_pct,
            "low_pct": usual_low_pct,
            "high_pct": usual_high_pct,
            "threshold_text": f"Back inside your usual range at {threshold_pct}% or above",
        },
        "target_pct": chosen_pct,
        "current_standing_pct": current_standing_pct,
        "resulting_standing_pct": projected_standing_pct,
        "completed_weight_pct": round(completed_weight, 1),
        "lands_in_usual_range": lands_in_band,
        "next_assessment": next_info,
        "two_week_plan": p2_plan,
    }
