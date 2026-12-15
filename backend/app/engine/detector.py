import json
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from backend.app.config_loader import (
    load_engine_config,
    load_patterns_config,
    load_questions_config,
    load_templates_config,
)
from backend.app.models import Course, Finding, QuestionResponse


def _pattern_weights(pcode: str, group: str) -> dict[str, float]:
    pat = load_patterns_config()[pcode]
    return {item["key"]: float(item["weight"]) for item in pat[group]}


def strength_from_score(score: float, cfg: dict[str, Any]) -> str:
    th = cfg["thresholds"]
    if score >= float(th["strong"]):
        return "strong"
    if score >= float(th["moderate"]):
        return "moderate"
    return "weak"


def clip01(val: float) -> float:
    return max(0.0, min(1.0, val))


def _latest(series: list[dict[str, Any]]) -> dict[str, Any] | None:
    return series[-1] if series else None


def _count_shifted_run(series: list[dict[str, Any]]) -> int:
    cnt = 0
    for pt in reversed(series):
        if pt["z_score"] > 1.0 or pt["cusum"] > 0.0:
            cnt += 1
        else:
            break
    return cnt


def _eval_p1_for_course(
    cid: str,
    course_names: dict[str, str],
    all_courses: list[str],
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    score_s = series_map.get((cid, "score_ratio"), [])
    late_s = series_map.get((cid, "lateness_h"), [])
    act_s = series_map.get((cid, "activity_log"), [])
    att_s = series_map.get((cid, "attendance_rate"), [])

    latest_score = _latest(score_s)
    if not latest_score:
        req_match = 0.0
    elif latest_score["in_alarm"]:
        req_match = 1.0
    else:
        shifted = _count_shifted_run(score_s)
        if shifted >= 2 and latest_score["cusum"] >= 1.5:
            req_match = clip01(latest_score["cusum"] / float(cfg["cusum"]["h"]))
        else:
            req_match = 0.0

    latest_late = _latest(late_s)
    if not latest_late:
        still_on_time = 0.7
        on_time_detail = "No submission timing shift observed."
    elif not latest_late["in_alarm"] and latest_late["z_score"] <= 1.0:
        still_on_time = 1.0
        on_time_detail = f"Latest submission in {course_names.get(cid, cid)} arrived within your usual timing band."
    elif latest_late["z_score"] <= 1.0:
        still_on_time = 0.55
        on_time_detail = f"Most recent submission in {course_names.get(cid, cid)} returned to your usual timing."
    else:
        still_on_time = 0.0
        on_time_detail = f"Recent submission arrived {round(latest_late['value'], 1)}h relative to due date."

    latest_act = _latest(act_s)
    if not latest_act:
        still_active = 0.7
        act_detail = "Weekly activity count steady."
    elif not latest_act["in_alarm"] and latest_act["cusum"] < 2.0:
        still_active = 1.0
        act_detail = f"Course activity in {course_names.get(cid, cid)} stayed inside your personal band."
    else:
        still_active = clip01(1.0 - latest_act["cusum"] / 6.0)
        act_detail = f"Course activity in {course_names.get(cid, cid)} shifted below your usual range."

    other_cids = [c for c in all_courses if c != cid]
    if not other_cids:
        other_stable = 0.5
        other_detail = "Only one course enrolled."
    else:
        stable_count = 0
        for oc in other_cids:
            o_score = _latest(series_map.get((oc, "score_ratio"), []))
            o_act = _latest(series_map.get((oc, "activity_log"), []))
            o_att = _latest(series_map.get((oc, "attendance_rate"), []))
            o_alarm = any(pt and pt["in_alarm"] for pt in (o_score, o_act, o_att))
            if not o_alarm:
                stable_count += 1
        other_stable = stable_count / len(other_cids)
        other_detail = f"{stable_count} of {len(other_cids)} other courses stayed inside your usual range."

    latest_att = _latest(att_s)
    if latest_att and latest_att["in_alarm"]:
        att_contra = 1.0
        att_detail = f"Attendance in {course_names.get(cid, cid)} dropped below your usual range."
    else:
        att_contra = 0.0
        att_detail = f"Attendance in {course_names.get(cid, cid)} remained inside your usual band."

    req_min = float(cfg["thresholds"]["required_min_match"])
    support_weights = _pattern_weights("P1", "support")
    contra_weights = _pattern_weights("P1", "contra")

    if req_match < req_min:
        raw_score = 0.0
    else:
        num = (
            support_weights["still_on_time"] * still_on_time
            + support_weights["still_active"] * still_active
            + support_weights["other_courses_stable"] * other_stable
            - contra_weights["attendance_alarm_in_course"] * att_contra
        )
        raw_score = clip01(num / sum(support_weights.values()))

    onset_at = latest_score["onset_at"] if latest_score and latest_score["onset_at"] else None
    if not onset_at and len(score_s) >= 2:
        for pt in score_s:
            if pt["cusum"] > 0.0:
                onset_at = pt["observed_at"]
                break

    return {
        "pattern": "P1",
        "course_id": cid,
        "score": round(raw_score, 4),
        "req_match": round(req_match, 4),
        "onset_at": onset_at,
        "support_items": [
            {
                "key": "score_drop_in_course",
                "label": f"Marks shifted below your usual range in {course_names.get(cid, cid)}",
                "match": round(req_match, 2),
                "detail": f"Usual range {round((latest_score['baseline_mu'] if latest_score else 0) * 100)}%, latest {round((latest_score['value'] if latest_score else 0) * 100)}%."
                if latest_score
                else "No graded assessments yet.",
            },
            {
                "key": "still_on_time",
                "label": "Submissions remain on time",
                "match": round(still_on_time, 2),
                "detail": on_time_detail,
            },
            {
                "key": "still_active",
                "label": "Weekly activity remains steady",
                "match": round(still_active, 2),
                "detail": act_detail,
            },
            {
                "key": "other_courses_stable",
                "label": "Other courses remain inside your usual range",
                "match": round(other_stable, 2),
                "detail": other_detail,
            },
        ],
        "contra_items": [
            {
                "key": "attendance_alarm_in_course",
                "label": "Attendance dropped in this course",
                "match": round(att_contra, 2),
                "detail": att_detail,
            }
        ],
    }


def _eval_p2(
    all_courses: list[str],
    course_names: dict[str, str],
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    affected_courses: list[tuple[str, str]] = []
    for cid in all_courses:
        late_s = series_map.get((cid, "lateness_h"), [])
        score_s = series_map.get((cid, "score_ratio"), [])
        l_pt = _latest(late_s)
        s_pt = _latest(score_s)
        if l_pt and l_pt["in_alarm"]:
            affected_courses.append((cid, l_pt["onset_at"] or l_pt["observed_at"]))
        elif s_pt and s_pt["in_alarm"]:
            affected_courses.append((cid, s_pt["onset_at"] or s_pt["observed_at"]))

    if len(affected_courses) >= 2:
        req_match = 1.0
    elif len(affected_courses) == 1:
        req_match = 0.20
    else:
        req_match = 0.0

    load_s = series_map.get(("__ALL__", "load_index"), [])
    load_values = [pt["value"] for pt in load_s]
    median_load = float(np.median(load_values)) if load_values else 0.0
    peak_weeks = [pt for pt in load_s if median_load > 0 and pt["value"] >= median_load * 1.5]

    earliest_onset: str | None = None
    earliest_onset_week: int | None = None
    for cid, onset in affected_courses:
        if earliest_onset is None or onset < earliest_onset:
            earliest_onset = onset
        for pt in series_map.get((cid, "lateness_h"), []):
            if pt["in_alarm"]:
                if earliest_onset_week is None or pt["week_index"] < earliest_onset_week:
                    earliest_onset_week = pt["week_index"]
                break

    if peak_weeks:
        load_above_median = 1.0
        peak_val = max(pt["value"] for pt in peak_weeks)
        load_detail = f"Peak weekly deadline weight reached {round(peak_val)}% vs your {round(median_load)}% median."
    else:
        load_above_median = 0.0
        load_detail = f"Weekly deadline weight stayed near your {round(median_load)}% median."

    near_load = 0.0
    near_detail = "No timing shift coincided with a heavy deadline week."
    if earliest_onset_week is not None and peak_weeks:
        for pw in peak_weeks:
            if abs(earliest_onset_week - pw["week_index"]) <= 1:
                near_load = 1.0
                near_detail = f"Timing shift began in week {earliest_onset_week}, matching the week {pw['week_index']} load rise."
                break

    persists_after = 0.0
    persist_detail = "Submissions returned to your usual timing once weekly load normalized."
    if peak_weeks:
        last_peak_week = max(pt["week_index"] for pt in peak_weeks)
        normal_weeks = [pt["week_index"] for pt in load_s if pt["week_index"] > last_peak_week and pt["value"] <= median_load * 1.25]
        if normal_weeks:
            check_from = min(normal_weeks)
            late_after = 0
            total_after = 0
            for cid in all_courses:
                for pt in series_map.get((cid, "lateness_h"), []):
                    if pt["week_index"] >= check_from:
                        total_after += 1
                        if pt["z_score"] > 1.0:
                            late_after += 1
            if total_after > 0 and late_after >= 2 and (max(normal_weeks) - check_from >= 1):
                persists_after = 1.0
                persist_detail = "Late submissions persisted two or more weeks after weekly load returned to normal."

    req_min = float(cfg["thresholds"]["required_min_match"])
    support_weights = _pattern_weights("P2", "support")
    contra_weights = _pattern_weights("P2", "contra")

    if req_match < req_min:
        raw_score = 0.0
    else:
        num = (
            support_weights["load_above_median_at_onset"] * load_above_median
            + support_weights["lateness_onset_near_load_rise"] * near_load
            - contra_weights["lateness_persists_after_load_normalises"] * persists_after
        )
        raw_score = clip01(num / sum(support_weights.values()))

    affected_names = [course_names.get(c, c) for c, _ in affected_courses]
    return {
        "pattern": "P2",
        "course_id": None,
        "score": round(raw_score, 4),
        "req_match": round(req_match, 4),
        "onset_at": earliest_onset,
        "affected_courses": [c for c, _ in affected_courses],
        "support_items": [
            {
                "key": "multi_course_lateness_or_score_alarm",
                "label": "Timing or score shifts across multiple courses",
                "match": round(req_match, 2),
                "detail": f"Shifted across {', '.join(affected_names)}." if affected_names else "Fewer than two courses shifted.",
            },
            {
                "key": "load_above_median_at_onset",
                "label": "Weekly deadline weight exceeded personal median",
                "match": round(load_above_median, 2),
                "detail": load_detail,
            },
            {
                "key": "lateness_onset_near_load_rise",
                "label": "Shift began within one week of the load rise",
                "match": round(near_load, 2),
                "detail": near_detail,
            },
        ],
        "contra_items": [
            {
                "key": "lateness_persists_after_load_normalises",
                "label": "Late submissions continued after load normalized",
                "match": round(persists_after, 2),
                "detail": persist_detail,
            }
        ],
    }


def _eval_p3(
    all_courses: list[str],
    course_names: dict[str, str],
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    act_alarm_courses: list[str] = []
    att_alarm_courses: list[str] = []
    act_onsets: list[tuple[str, int]] = []
    gradual_courses: list[str] = []

    for cid in all_courses:
        act_s = series_map.get((cid, "activity_log"), [])
        att_s = series_map.get((cid, "attendance_rate"), [])
        la = _latest(act_s)
        lt = _latest(att_s)
        if la and la["in_alarm"]:
            act_alarm_courses.append(cid)
            onset_ts = la["onset_at"] or la["observed_at"]
            onset_wk = la["week_index"]
            for pt in act_s:
                if pt["observed_at"] == onset_ts:
                    onset_wk = pt["week_index"]
                    break
            act_onsets.append((onset_ts, onset_wk))
            if len(act_s) >= 4:
                diffs = [act_s[i]["value"] - act_s[i - 1]["value"] for i in range(max(1, len(act_s) - 3), len(act_s))]
                if sum(1 for d in diffs if d < 0) >= 2:
                    gradual_courses.append(cid)
        if lt and lt["in_alarm"]:
            att_alarm_courses.append(cid)

    both_in_one = bool(set(act_alarm_courses) & set(att_alarm_courses))
    if len(act_alarm_courses) >= 2 or both_in_one:
        req_match = 1.0
    elif len(act_alarm_courses) == 1:
        req_match = 0.70
    else:
        req_match = 0.0

    gradual_match = 1.0 if gradual_courses else 0.0
    att_match = 1.0 if att_alarm_courses else 0.0

    load_s = series_map.get(("__ALL__", "load_index"), [])
    load_vals = [pt["value"] for pt in load_s]
    med_load = float(np.median(load_vals)) if load_vals else 0.0
    high_load_contra = 0.0
    onset_at: str | None = None
    if act_onsets:
        act_onsets.sort(key=lambda x: x[0])
        onset_at = act_onsets[0][0]
        onset_wk = act_onsets[0][1]
        for pt in load_s:
            if abs(pt["week_index"] - onset_wk) <= 1 and med_load > 0 and pt["value"] >= med_load * 1.5:
                high_load_contra = 1.0
                break

    req_min = float(cfg["thresholds"]["required_min_match"])
    support_weights = _pattern_weights("P3", "support")
    contra_weights = _pattern_weights("P3", "contra")

    if req_match < req_min:
        raw_score = 0.0
    else:
        num = (
            support_weights["gradual_ramp"] * gradual_match
            + support_weights["attendance_alarm_present"] * att_match
            - contra_weights["high_load_at_onset"] * high_load_contra
        )
        raw_score = clip01(num / sum(support_weights.values()))

    act_names = [course_names.get(c, c) for c in act_alarm_courses]
    return {
        "pattern": "P3",
        "course_id": act_alarm_courses[0] if len(act_alarm_courses) == 1 else None,
        "score": round(raw_score, 4),
        "req_match": round(req_match, 4),
        "onset_at": onset_at,
        "support_items": [
            {
                "key": "activity_or_attendance_drift",
                "label": "Weekly course activity or attendance shifted below your usual range",
                "match": round(req_match, 2),
                "detail": f"Activity shifted in {', '.join(act_names)}." if act_names else "No sustained activity drop.",
            },
            {
                "key": "gradual_ramp",
                "label": "Activity declined gradually across consecutive weeks",
                "match": round(gradual_match, 2),
                "detail": "Consecutive multi-week step down in weekly LMS interactions." if gradual_match else "No gradual downward ramp.",
            },
            {
                "key": "attendance_alarm_present",
                "label": "Attendance fell below your usual range",
                "match": round(att_match, 2),
                "detail": f"Attendance notice in {len(att_alarm_courses)} course(s)." if att_match else "Attendance remained inside your usual range.",
            },
        ],
        "contra_items": [
            {
                "key": "high_load_at_onset",
                "label": "Heavy deadline load at onset",
                "match": round(high_load_contra, 2),
                "detail": "Onset occurred during a high-load week." if high_load_contra else "Onset occurred during a normal-load week.",
            }
        ],
    }


def _select_question(
    top_p: str,
    second_p: str,
    course_name: str,
    finding: Finding | None,
    db: Session,
    cfg: dict[str, Any],
) -> dict[str, Any] | None:
    if finding is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=int(cfg["investigation"]["cooldown_days"]))
        recent = (
            db.query(QuestionResponse)
            .filter(QuestionResponse.finding_id == finding.id)
            .order_by(QuestionResponse.answered_at.desc())
            .first()
        )
        if recent:
            ans_dt = recent.answered_at
            if ans_dt.tzinfo is None:
                ans_dt = ans_dt.replace(tzinfo=timezone.utc)
            if ans_dt >= cutoff:
                return None

    questions = load_questions_config()
    pair = {top_p, second_p}
    best_q = None
    best_gain = -1.0
    for q in questions:
        if set(q["target_pair"]) == pair:
            gains = []
            for opt_key, opt_val in q["options"].items():
                if opt_key == "prefer_not_to_say":
                    continue
                adj = opt_val.get("adjustments", {})
                gains.append(abs(float(adj.get(top_p, 0.0)) - float(adj.get(second_p, 0.0))))
            gain = max(gains) if gains else 0.0
            if gain > best_gain:
                best_gain = gain
                best_q = q

    if not best_q:
        return None
    return {
        "question_id": best_q["id"],
        "prompt": best_q["prompt_template"].replace("{course_name}", course_name),
        "options": [
            {"key": k, "label": v["label"]} for k, v in best_q["options"].items()
        ],
        "expected_margin_gain": round(best_gain, 3),
    }


def detect_and_update_findings(
    db: Session,
    student_id: str,
    series_map: dict[tuple[str, str], list[dict[str, Any]]],
) -> tuple[list[Finding], list[dict[str, Any]], dict[str, Any] | None]:
    cfg = load_engine_config()
    patterns_cfg = load_patterns_config()
    courses = db.query(Course).filter(Course.student_id == student_id).order_by(Course.course_id.asc()).all()
    course_names = {c.course_id: c.name for c in courses}
    all_cids = [c.course_id for c in courses]

    pass_mark = float(cfg["pass_mark_threshold"])
    pass_mark_notes: list[dict[str, Any]] = []
    for cid in all_cids:
        sc_s = series_map.get((cid, "score_ratio"), [])
        if len(sc_s) >= 3:
            recent_vals = [pt["value"] for pt in sc_s[-3:]]
            med_recent = float(np.median(recent_vals))
            if med_recent <= pass_mark:
                pass_mark_notes.append(
                    {
                        "course_id": cid,
                        "course_name": course_names[cid],
                        "recent_median_pct": round(med_recent * 100),
                        "pass_mark_pct": round(pass_mark * 100),
                        "message": f"Marks in {course_names[cid]} are steady around {round(med_recent * 100)}%, near the {round(pass_mark * 100)}% pass mark.",
                    }
                )

    min_obs = int(cfg["baseline_min_observations"])
    enough_obs = False
    for cid in all_cids:
        for sig in ("score_ratio", "lateness_h", "activity_log", "attendance_rate"):
            if len(series_map.get((cid, sig), [])) >= min_obs:
                enough_obs = True
                break
        if enough_obs:
            break

    now = datetime.now(timezone.utc)
    if not all_cids or not enough_obs:
        msgs = load_templates_config().get("student_messages", {})
        f = _upsert_finding(
            db,
            student_id=student_id,
            finding_key="PRIMARY",
            state="INSUFFICIENT_EVIDENCE",
            primary_pattern=None,
            secondary_pattern=None,
            course_id=None,
            strength_label="weak",
            margin=0.0,
            onset_at=None,
            summary_text=str(msgs.get("insufficient_evidence_summary", "")),
            scores={},
            evidence_ledger={"support": [], "counter_evidence": [], "pass_mark_notes": pass_mark_notes},
            rivals=[],
            what_would_change_this=[str(msgs.get("insufficient_evidence_hint", ""))],
            now=now,
        )
        return [f], pass_mark_notes, None

    active_alarms: list[tuple[str, str, dict[str, Any]]] = []
    for cid in all_cids:
        for sig in ("score_ratio", "lateness_h", "activity_log", "attendance_rate"):
            s = series_map.get((cid, sig), [])
            pt = _latest(s)
            if pt and pt["in_alarm"]:
                active_alarms.append((cid, sig, pt))

    if not active_alarms:
        msgs = load_templates_config().get("student_messages", {})
        sub_count = sum(len(series_map.get((cid, "lateness_h"), [])) for cid in all_cids)
        recent_n = min(6, sub_count)
        summary = (
            str(msgs.get("healthy_recent_submissions", "Your last {recent_n} submissions are inside your usual range.")).format(
                recent_n=recent_n
            )
            if recent_n > 0
            else str(msgs.get("healthy_coursework_steady", "Your coursework records are inside your usual range."))
        )
        f = _upsert_finding(
            db,
            student_id=student_id,
            finding_key="PRIMARY",
            state="HEALTHY",
            primary_pattern=None,
            secondary_pattern=None,
            course_id=None,
            strength_label="weak",
            margin=0.0,
            onset_at=None,
            summary_text=summary,
            scores={},
            evidence_ledger={"support": [], "counter_evidence": [], "pass_mark_notes": pass_mark_notes},
            rivals=[],
            what_would_change_this=["A sustained shift across two or more observations outside your personal band would open a finding."],
            now=now,
        )
        return [f], pass_mark_notes, None

    if len(active_alarms) == 1:
        cid, sig, pt = active_alarms[0]
        series = series_map[(cid, sig)]
        shifted_run = _count_shifted_run(series)
        other_elevated = any(
            (_latest(series_map.get((oc, osig), [])) or {}).get("cusum", 0.0) >= 1.5
            for oc in all_cids
            for osig in ("score_ratio", "lateness_h", "activity_log", "attendance_rate")
            if not (oc == cid and osig == sig)
        )
        if shifted_run <= 1 and not other_elevated:
            cname = course_names.get(cid, cid)
            f = _upsert_finding(
                db,
                student_id=student_id,
                finding_key="PRIMARY",
                state="INCIDENT",
                primary_pattern=None,
                secondary_pattern=None,
                course_id=cid,
                strength_label="weak",
                margin=0.0,
                onset_at=pt["onset_at"] or pt["observed_at"],
                summary_text=f"One isolated shift appeared in {cname} without persistence across other signals or courses.",
                scores={},
                evidence_ledger={
                    "support": [
                        {
                            "key": "single_alarm",
                            "label": f"Single shifted observation in {cname} ({sig.replace('_', ' ')})",
                            "match": 1.0,
                            "detail": f"Observed {round(pt['value'], 2)} vs usual {round(pt['baseline_mu'], 2)}.",
                        }
                    ],
                    "counter_evidence": [],
                    "pass_mark_notes": pass_mark_notes,
                },
                rivals=[],
                what_would_change_this=[
                    f"A second consecutive shifted observation in {cname} would confirm a persistent pattern.",
                    "Returning inside your usual band for two consecutive observations clears this note.",
                ],
                now=now,
            )
            return [f], pass_mark_notes, None

    p1_candidates = [_eval_p1_for_course(cid, course_names, all_cids, series_map, cfg) for cid in all_cids]
    p1_best = max(p1_candidates, key=lambda x: x["score"])
    p2_res = _eval_p2(all_cids, course_names, series_map, cfg)
    p3_res = _eval_p3(all_cids, course_names, series_map, cfg)

    eval_map = {"P1": p1_best, "P2": p2_res, "P3": p3_res}
    raw_scores = {k: float(v["score"]) for k, v in eval_map.items()}
    raw_ranked = sorted(raw_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    raw_top_p, raw_top_s = raw_ranked[0]
    raw_second_s = raw_ranked[1][1]
    raw_margin = raw_top_s - raw_second_s

    existing_primary = (
        db.query(Finding)
        .filter(Finding.student_id == student_id, Finding.finding_key == "PRIMARY")
        .first()
    )

    adj_scores = dict(raw_scores)
    max_adj = float(cfg["investigation"]["max_adjustment"])
    user_told_us: str | None = None
    if existing_primary:
        latest_ans = (
            db.query(QuestionResponse)
            .filter(QuestionResponse.finding_id == existing_primary.id)
            .order_by(QuestionResponse.answered_at.desc())
            .first()
        )
        if latest_ans and latest_ans.selected_option != "prefer_not_to_say":
            deltas = json.loads(latest_ans.adjustments_json or "{}")
            strong_data_result = raw_top_s >= float(cfg["thresholds"]["strong"]) and raw_margin >= float(cfg["thresholds"]["ambiguous_margin"])
            for pcode, delta in deltas.items():
                if pcode in adj_scores:
                    clamped = max(-max_adj, min(max_adj, float(delta)))
                    adj_scores[pcode] = clip01(adj_scores[pcode] + clamped)
            if strong_data_result:
                adj_top = max(adj_scores.items(), key=lambda kv: kv[1])[0]
                if adj_top != raw_top_p:
                    adj_scores = dict(raw_scores)
            user_told_us = f"You told us: {latest_ans.selected_option}"
            questions = load_questions_config()
            for q in questions:
                if q["id"] == latest_ans.question_id and latest_ans.selected_option in q["options"]:
                    user_told_us = f"You told us: {q['options'][latest_ans.selected_option]['label']}"
                    break

    ranked = sorted(adj_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top_p, top_s = ranked[0]
    second_p, second_s = ranked[1]
    margin = round(top_s - second_s, 4)

    ambiguous_thresh = float(cfg["thresholds"]["ambiguous_margin"])
    compound_thresh = float(cfg["thresholds"]["compound_secondary"])

    primary_eval = eval_map[top_p]
    secondary_eval = eval_map[second_p]

    is_distinct_compound = (
        second_s >= compound_thresh
        and top_s >= compound_thresh
        and {top_p, second_p} == {"P1", "P2"}
        and primary_eval.get("onset_at") != secondary_eval.get("onset_at")
    )

    open_question: dict[str, Any] | None = None
    if is_distinct_compound:
        state = "COMPOUND"
        pair_evals = [primary_eval, secondary_eval]
        pair_evals.sort(key=lambda e: (e.get("onset_at") or "9999", e["pattern"]))
        ordered_first = pair_evals[0]
        ordered_second = pair_evals[1]
        final_primary = ordered_first["pattern"]
        final_secondary = ordered_second["pattern"]
        final_course_id = ordered_second["course_id"] or ordered_first["course_id"]
        onset_at = ordered_first.get("onset_at")
        first_label = patterns_cfg[final_primary]["label"]
        second_label = patterns_cfg[final_secondary]["label"]
        second_cname = course_names.get(final_course_id, "") if final_course_id else ""
        summary_text = (
            f"Two patterns emerged: {first_label} began first, followed by {second_label}"
            + (f" in {second_cname}" if second_cname else "")
            + ". Beginning first does not mean one caused the other."
        )
        strength = strength_from_score(max(top_s, second_s), cfg)
    elif margin < ambiguous_thresh:
        state = "AMBIGUOUS"
        final_primary = top_p
        final_secondary = second_p
        final_course_id = primary_eval["course_id"] or secondary_eval["course_id"]
        onset_at = primary_eval.get("onset_at") or secondary_eval.get("onset_at")
        cname = course_names.get(final_course_id, "your course") if final_course_id else "your courses"
        summary_text = (
            f"Observed signals are consistent with either {patterns_cfg[top_p]['label']} or {patterns_cfg[second_p]['label']}"
            + (f" in {cname}" if final_course_id else "")
            + ". One clarifying question helps separate them."
        )
        strength = strength_from_score(top_s, cfg)
        open_question = _select_question(top_p, second_p, cname, existing_primary, db, cfg)
    else:
        state = "CLEAR"
        final_primary = top_p
        final_secondary = None
        final_course_id = primary_eval["course_id"]
        onset_at = primary_eval.get("onset_at")
        cname = course_names.get(final_course_id, "your course") if final_course_id else "your courses"
        summary_text = patterns_cfg[top_p]["summary_template"].replace("{course_name}", cname)
        strength = strength_from_score(top_s, cfg)

    support_list = list(eval_map[final_primary]["support_items"])
    if user_told_us:
        support_list.append(
            {
                "key": "student_self_report",
                "label": user_told_us,
                "match": 1.0,
                "detail": "Self-reported context integrated within the +/-0.20 adjustment cap.",
            }
        )
    contra_list = list(eval_map[final_primary]["contra_items"])

    rivals: list[dict[str, Any]] = []
    for rival_p, rival_s in ranked:
        if rival_p == final_primary:
            continue
        r_eval = eval_map[rival_p]
        why_parts = [item["detail"] for item in r_eval["support_items"] if item["match"] < 0.5]
        why_parts.extend([item["detail"] for item in r_eval["contra_items"] if item["match"] >= 0.5])
        why_lower = why_parts[0] if why_parts else f"Fewer supporting signals matched {patterns_cfg[rival_p]['label']}."
        rivals.append(
            {
                "pattern": rival_p,
                "label": patterns_cfg[rival_p]["label"],
                "strength_label": strength_from_score(rival_s, cfg),
                "why_lower": why_lower,
            }
        )

    what_changes: list[str] = []
    if final_primary == "P1":
        cname = course_names.get(final_course_id, "this course") if final_course_id else "this course"
        what_changes.append(f"Two consecutive assessments inside your usual band in {cname} would clear this change.")
        what_changes.append(f"Falling attendance or missed deadlines across other courses would shift support toward disengagement or workload collision.")
    elif final_primary == "P2":
        what_changes.append("On-time submissions across courses for two consecutive weeks after load eases confirm recovery.")
        what_changes.append("A single course score staying low after load normalizes separates subject difficulty in that course.")
    else:
        what_changes.append("Consistent weekly logins and steady attendance over two weeks clear the drift alarm.")
        what_changes.append("A sudden deadline spike would shift support toward workload collision.")

    f = _upsert_finding(
        db,
        student_id=student_id,
        finding_key="PRIMARY",
        state=state,
        primary_pattern=final_primary,
        secondary_pattern=final_secondary,
        course_id=final_course_id,
        strength_label=strength,
        margin=margin,
        onset_at=onset_at,
        summary_text=summary_text,
        scores=adj_scores,
        evidence_ledger={
            "support": support_list,
            "counter_evidence": contra_list,
            "pass_mark_notes": pass_mark_notes,
            "self_report": user_told_us,
        },
        rivals=rivals,
        what_would_change_this=what_changes,
        now=now,
    )
    if open_question is not None:
        open_question["finding_id"] = f.id
    return [f], pass_mark_notes, open_question


def _upsert_finding(
    db: Session,
    *,
    student_id: str,
    finding_key: str,
    state: str,
    primary_pattern: str | None,
    secondary_pattern: str | None,
    course_id: str | None,
    strength_label: str,
    margin: float,
    onset_at: str | None,
    summary_text: str,
    scores: dict[str, float],
    evidence_ledger: dict[str, Any],
    rivals: list[dict[str, Any]],
    what_would_change_this: list[str],
    now: datetime,
) -> Finding:
    existing = (
        db.query(Finding)
        .filter(Finding.student_id == student_id, Finding.finding_key == finding_key)
        .first()
    )
    if existing:
        was_active = existing.state not in ("HEALTHY", "INSUFFICIENT_EVIDENCE")
        is_now_healthy = state == "HEALTHY"
        existing.state = state
        existing.primary_pattern = primary_pattern
        existing.secondary_pattern = secondary_pattern
        existing.course_id = course_id
        existing.strength_label = strength_label
        existing.margin = margin
        existing.onset_at = onset_at
        existing.summary_text = summary_text
        existing.scores_json = json.dumps(scores)
        existing.evidence_ledger_json = json.dumps(evidence_ledger)
        existing.rivals_json = json.dumps(rivals)
        existing.what_would_change_this_json = json.dumps(what_would_change_this)
        if was_active and is_now_healthy:
            existing.is_resolved = True
            existing.resolved_at = now
        elif not is_now_healthy:
            existing.is_resolved = False
            existing.resolved_at = None
        existing.updated_at = now
        db.flush()
        return existing

    finding = Finding(
        id=f"fnd_{student_id}_{finding_key.lower()}",
        student_id=student_id,
        finding_key=finding_key,
        state=state,
        primary_pattern=primary_pattern,
        secondary_pattern=secondary_pattern,
        course_id=course_id,
        strength_label=strength_label,
        margin=margin,
        onset_at=onset_at,
        summary_text=summary_text,
        scores_json=json.dumps(scores),
        evidence_ledger_json=json.dumps(evidence_ledger),
        rivals_json=json.dumps(rivals),
        what_would_change_this_json=json.dumps(what_would_change_this),
        is_resolved=False,
        updated_at=now,
    )
    db.add(finding)
    db.flush()
    return finding
