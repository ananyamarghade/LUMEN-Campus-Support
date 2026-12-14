import json
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from backend.app.engine.signals import parse_iso, week_index_for_dt
from backend.app.models import Finding as AcademicFinding
from backend.app.models import SignalObservation as AcademicSignalObservation
from backend.app.wellbeing.config import (
    load_wellbeing_engine_config,
    load_wellbeing_patterns_config,
)
from backend.app.wellbeing.models import (
    CheckIn,
    SupportRequest,
    WellbeingAccount,
    WellbeingEvidence,
    WellbeingFinding,
)


def _strength_label(score: float, cfg: dict[str, Any]) -> str:
    th = cfg["thresholds"]
    if score >= float(th["strong"]):
        return "strong"
    if score >= float(th["moderate"]):
        return "moderate"
    return "weak"


def compute_wellbeing_series(
    checkins: list[CheckIn],
    signal_name: str,
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    raw = [
        (c.week_start, float(getattr(c, signal_name)), c.source)
        for c in checkins
        if getattr(c, signal_name) is not None
    ]
    if not raw:
        return []

    min_obs = int(cfg["min_obs"])
    mad_scale = float(cfg["mad_scale"])
    floor = float(cfg["sigma_floor"])
    k = float(cfg["cusum"]["k"])
    h = float(cfg["cusum"]["h"])
    clear_zeros = int(cfg["cusum"]["clear_consecutive_zeros"])
    cap = float(cfg["cusum"]["anti_windup_cap"])
    ret_z = float(cfg["cusum"]["baseline_return_z"])
    ret_streak = int(cfg["cusum"]["baseline_clear_streak"])
    alpha = float(cfg["ewma"]["alpha"])
    z_gate = float(cfg["ewma"]["z_gate"])
    bad_dir = int(cfg["bad_directions"][signal_name])

    vals = [r[1] for r in raw]
    init_slice = vals[:min_obs]
    mu = float(np.median(init_slice))
    mad = float(np.median([abs(v - mu) for v in init_slice]))
    sigma = max(mad_scale * mad, floor)

    cusum = 0.0
    in_alarm = False
    consecutive_zeros = 0
    consecutive_baseline_returns = 0
    last_zero_at: str | None = None
    active_onset: str | None = None

    series: list[dict[str, Any]] = []
    for idx, (wk, val, src) in enumerate(raw):
        z = bad_dir * (val - mu) / sigma
        cusum = min(cap, max(0.0, cusum + z - k))

        if cusum == 0.0:
            last_zero_at = wk
            if in_alarm:
                consecutive_zeros += 1
                if consecutive_zeros >= clear_zeros:
                    in_alarm = False
                    active_onset = None
                    consecutive_zeros = 0
        else:
            consecutive_zeros = 0

        if in_alarm and z <= ret_z:
            consecutive_baseline_returns += 1
            if consecutive_baseline_returns >= ret_streak:
                in_alarm = False
                cusum = 0.0
                active_onset = None
                consecutive_baseline_returns = 0
        else:
            consecutive_baseline_returns = 0

        if not in_alarm and cusum > h:
            in_alarm = True
            active_onset = last_zero_at or wk

        point_mu = mu
        if idx >= min_obs and not in_alarm and abs(z) < z_gate:
            mu = (1.0 - alpha) * mu + alpha * val

        series.append(
            {
                "week_start": wk,
                "value": val,
                "baseline_mu": round(point_mu, 4),
                "baseline_sigma": round(sigma, 4),
                "z_score": round(z, 4),
                "cusum": round(cusum, 4),
                "in_alarm": bool(in_alarm),
                "onset_at": active_onset if in_alarm else None,
                "source": src,
            }
        )
    return series


def _has_recent_improvement(series: list[dict[str, Any]], bad_dir: int) -> bool:
    if len(series) < 4:
        return False
    tail = series[-4:]
    peak_bad = max(pt["z_score"] for pt in series[:-2])
    if peak_bad < 1.5:
        return False
    last_two_z = [pt["z_score"] for pt in tail[-2:]]
    diffs = [bad_dir * (tail[i]["value"] - tail[i - 1]["value"]) for i in range(1, len(tail))]
    return all(z <= 0.5 for z in last_two_z) and sum(1 for d in diffs if d <= 0) >= 2


def _count_recent_shifted(series: list[dict[str, Any]]) -> int:
    cnt = 0
    for pt in reversed(series):
        if pt["z_score"] >= 1.0 or pt["in_alarm"]:
            cnt += 1
        else:
            break
    return cnt


def get_adaptive_checkin_form(
    wb_db: Session,
    account: WellbeingAccount,
) -> dict[str, Any]:
    cfg = load_wellbeing_engine_config()
    checkins = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == account.id)
        .order_by(CheckIn.week_start.asc())
        .all()
    )
    finding = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == account.id).first()

    core_deviation = False
    dev_thresh = float(cfg["adaptive_checkin"]["core_deviation_threshold"])
    for sig in ("stress", "connection"):
        vals = [float(getattr(c, sig)) for c in checkins if getattr(c, sig) is not None]
        if len(vals) >= 1:
            med = float(np.median(vals))
            if abs(vals[-1] - med) >= dev_thresh:
                core_deviation = True

    finding_open = bool(finding and finding.state in ("EMERGING", "MULTIPLE_PERSISTENT"))
    periodic_n = int(cfg["adaptive_checkin"]["periodic_every_n_weeks"])
    next_num = len(checkins) + 1
    periodic_due = (next_num % periodic_n == 0)

    show_extra = core_deviation or finding_open or periodic_due
    shown_items = ["stress", "connection"]
    if show_extra:
        shown_items.extend(["overwhelm", "routine"])
        if account.financial_strain_enabled:
            shown_items.append("financial_strain")

    reasons: list[str] = []
    if core_deviation:
        reasons.append("a core check-in shifted by 1 point or more from your usual median")
    if finding_open:
        reasons.append("an emerging pattern is currently open")
    if periodic_due:
        reasons.append("every fourth check-in includes all items")

    return {
        "core_items": ["stress", "connection"],
        "extra_items_shown": show_extra,
        "shown_items": shown_items,
        "financial_strain_enabled": account.financial_strain_enabled,
        "reason": "; ".join(reasons) if reasons else "Core two-item check-in",
        "checkin_number": next_num,
    }


def _compute_academic_context(
    academic_db: Session | None,
    student_id: str,
    w1_onset: str | None,
) -> tuple[str | None, str | None]:
    if academic_db is None:
        return None, None
    obs = (
        academic_db.query(AcademicSignalObservation)
        .filter(AcademicSignalObservation.student_id == student_id)
        .order_by(AcademicSignalObservation.observed_at.asc())
        .all()
    )
    if not obs:
        return None, None

    grade_att_alarms = [
        o for o in obs if o.signal_name in ("score_ratio", "attendance_rate") and o.in_alarm
    ]
    academic_text = (
        "Your grades and attendance have stayed steady."
        if not grade_att_alarms
        else None
    )

    context_link: str | None = None
    if w1_onset:
        ac_finding = (
            academic_db.query(AcademicFinding)
            .filter(AcademicFinding.student_id == student_id, AcademicFinding.finding_key == "PRIMARY")
            .first()
        )
        load_obs = [o for o in obs if o.course_id == "__ALL__" and o.signal_name == "load_index"]
        med_load = float(np.median([o.value for o in load_obs])) if load_obs else 0.0
        cfg = load_wellbeing_engine_config()
        load_mult = float(cfg["cusum"]["load_elevated_multiplier"])
        wk_win = int(cfg["cusum"]["context_link_week_window"])
        peak_load_weeks = [
            o.week_index for o in load_obs if med_load > 0 and o.value >= med_load * load_mult
        ]
        p2_present = bool(
            ac_finding and (ac_finding.primary_pattern == "P2" or ac_finding.secondary_pattern == "P2")
        )
        if p2_present and peak_load_weeks:
            w1_dt = parse_iso(w1_onset if "T" in w1_onset else f"{w1_onset}T00:00:00Z")
            w1_wk = week_index_for_dt(w1_dt)
            if any(abs(w1_wk - pw) <= wk_win for pw in peak_load_weeks):
                context_link = "These happened in the same weeks."

    return academic_text, context_link


def recompute_wellbeing_for_student(
    wb_db: Session,
    student_id: str,
    academic_db: Session | None = None,
    ref_now: datetime | None = None,
) -> WellbeingFinding:
    cfg = load_wellbeing_engine_config()
    pat_cfg = load_wellbeing_patterns_config()
    now = ref_now or datetime.now(timezone.utc)

    checkins = (
        wb_db.query(CheckIn)
        .filter(CheckIn.student_id == student_id)
        .order_by(CheckIn.week_start.asc())
        .all()
    )
    requests = (
        wb_db.query(SupportRequest)
        .filter(SupportRequest.student_id == student_id)
        .order_by(SupportRequest.created_at.asc())
        .all()
    )

    min_obs = int(cfg["min_obs"])
    signal_names = ("stress", "overwhelm", "connection", "routine", "financial_strain")
    series_map = {sig: compute_wellbeing_series(checkins, sig, cfg) for sig in signal_names}

    core_count = max(len(series_map["stress"]), len(series_map["connection"]))

    min_signals = int(cfg["thresholds"]["min_signals_changed"])
    min_consec = int(cfg["thresholds"]["min_consecutive_checkins"])
    req_min = float(cfg["thresholds"]["required_min_match"])
    mod_thresh = float(cfg["thresholds"]["moderate"])
    watch_z = float(cfg["cusum"]["watching_z_threshold"])

    alarm_signals = [sig for sig in signal_names if series_map[sig] and series_map[sig][-1]["in_alarm"]]
    shifted_2plus = [
        sig
        for sig in signal_names
        if series_map[sig] and series_map[sig][-1]["in_alarm"] and _count_recent_shifted(series_map[sig]) >= min_consec
    ]

    resp_days_thresh = float(cfg["process_signals"]["first_response_days_threshold"])
    redir_thresh = int(cfg["process_signals"]["redirect_threshold"])

    w3_open_late = False
    w3_redirected = False
    w3_onset: str | None = None
    w3_resolved = False
    for req in requests:
        c_at = req.created_at.replace(tzinfo=timezone.utc) if req.created_at.tzinfo is None else req.created_at
        if req.status != "resolved":
            days_open = (now - c_at).total_seconds() / 86400.0
            if req.first_response_at is None and days_open > resp_days_thresh:
                w3_open_late = True
                w3_onset = w3_onset or c_at.strftime("%Y-%m-%d")
            if req.redirected_count >= redir_thresh:
                w3_redirected = True
                w3_onset = w3_onset or c_at.strftime("%Y-%m-%d")
        else:
            w3_resolved = True

    any_improving = any(
        _has_recent_improvement(series_map[sig], int(cfg["bad_directions"][sig]))
        for sig in ("stress", "overwhelm", "connection", "routine")
    )

    existing = wb_db.query(WellbeingFinding).filter(WellbeingFinding.student_id == student_id).first()

    if core_count < min_obs and not (w3_open_late or w3_redirected):
        return _save_wellbeing_finding(
            wb_db,
            existing=existing,
            student_id=student_id,
            state="INSUFFICIENT_EVIDENCE",
            primary_pattern=None,
            patterns=[],
            watching_notes=[],
            strength_label="weak",
            onset_at=None,
            summary_text="Collecting your first three check-ins before comparing against your usual range.",
            statements=[],
            context_link_text=None,
            academic_context_text=None,
            scores={},
            trend_status=None,
            evidence_rows=[],
            now=now,
            academic_db=academic_db,
        )

    watching_notes: list[str] = []
    if len(alarm_signals) == 1 and not (w3_open_late or w3_redirected):
        sig = alarm_signals[0]
        watching_notes.append(
            f"Watching note: your reported {sig.replace('_', ' ')} shifted once; two or more signals over consecutive check-ins are needed for a pattern."
        )
    elif not alarm_signals:
        for sig in ("stress", "overwhelm", "connection", "routine"):
            s = series_map[sig]
            if s and s[-1]["z_score"] >= watch_z and len(s) >= min_obs:
                watching_notes.append(
                    f"Watching note: one recent check-in showed higher {sig.replace('_', ' ')} than your median; keeping an eye on the next check-in."
                )
                break

    def _weights(pcode: str, group: str) -> dict[str, float]:
        return {item["key"]: float(item["weight"]) for item in pat_cfg["patterns"][pcode][group]}

    w1_sup = _weights("W1", "support")
    w1_con = _weights("W1", "contra")
    w1_req = 1.0 if ("stress" in shifted_2plus and "overwhelm" in shifted_2plus and len(shifted_2plus) >= min_signals) else 0.0
    w1_routine = 1.0 if "routine" in alarm_signals else 0.0
    w1_fin = 1.0 if "financial_strain" in alarm_signals else 0.0
    w1_impr = 1.0 if (_has_recent_improvement(series_map["stress"], int(cfg["bad_directions"]["stress"])) or _has_recent_improvement(series_map["overwhelm"], int(cfg["bad_directions"]["overwhelm"]))) else 0.0
    if w1_req < req_min:
        w1_score = 0.0
    else:
        w1_score = max(
            0.0,
            min(
                1.0,
                w1_sup["routine_supporting"] * w1_routine
                + w1_sup["financial_strain_supporting"] * w1_fin
                + mod_thresh
                - w1_con["recent_improvement"] * w1_impr,
            ),
        )

    w2_sup = _weights("W2", "support")
    w2_con = _weights("W2", "contra")
    w2_req = 1.0 if ("connection" in shifted_2plus and "routine" in shifted_2plus and len(shifted_2plus) >= min_signals) else 0.0
    w2_multi = 1.0 if (w2_req > 0 and min(_count_recent_shifted(series_map["connection"]), _count_recent_shifted(series_map["routine"])) >= min_obs) else 0.5
    w2_stress = 1.0 if "stress" in alarm_signals else 0.0
    w2_impr = 1.0 if (_has_recent_improvement(series_map["connection"], int(cfg["bad_directions"]["connection"])) or _has_recent_improvement(series_map["routine"], int(cfg["bad_directions"]["routine"]))) else 0.0
    if w2_req < req_min:
        w2_score = 0.0
    else:
        w2_score = max(
            0.0,
            min(
                1.0,
                w2_sup["multi_week_drift"] * w2_multi
                + w2_sup["stress_accompanying"] * w2_stress
                - w2_con["recent_improvement"] * w2_impr,
            ),
        )

    w3_sup = _weights("W3", "support")
    w3_req = 1.0 if (w3_open_late or w3_redirected) else 0.0
    if w3_req < req_min:
        w3_score = 0.0
    else:
        w3_score = max(
            0.0,
            min(
                1.0,
                w3_sup["open_past_threshold"] * (1.0 if w3_open_late else 0.0)
                + w3_sup["redirected_multiple"] * (1.0 if w3_redirected else 0.0)
                + 0.20,
            ),
        )

    scores = {"W1": round(w1_score, 4), "W2": round(w2_score, 4), "W3": round(w3_score, 4)}
    active_list: list[tuple[str, str, float]] = []

    if w1_score >= mod_thresh:
        onsets = [series_map[s][-1]["onset_at"] or series_map[s][-1]["week_start"] for s in ("stress", "overwhelm") if series_map[s][-1]["onset_at"]]
        w1_onset = max(onsets) if onsets else series_map["stress"][-1]["week_start"]
        active_list.append(("W1", w1_onset, w1_score))
    else:
        w1_onset = None

    if w2_score >= mod_thresh:
        onsets = [series_map[s][-1]["onset_at"] or series_map[s][-1]["week_start"] for s in ("connection", "routine") if series_map[s][-1]["onset_at"]]
        w2_onset = min(onsets) if onsets else series_map["connection"][-1]["week_start"]
        active_list.append(("W2", w2_onset, w2_score))

    if w3_score >= mod_thresh:
        active_list.append(("W3", w3_onset or now.strftime("%Y-%m-%d"), w3_score))

    academic_text, context_link = _compute_academic_context(academic_db, student_id, w1_onset)

    if not active_list:
        trend_status = "RECOVERING" if (any_improving or (w3_resolved and not alarm_signals)) else None
        summary = (
            "Recent check-ins are moving back inside your usual range."
            if trend_status == "RECOVERING"
            else "Your reported check-in responses remain inside your usual range."
        )
        return _save_wellbeing_finding(
            wb_db,
            existing=existing,
            student_id=student_id,
            state="NO_CHANGE",
            primary_pattern=None,
            patterns=[],
            watching_notes=watching_notes,
            strength_label="weak",
            onset_at=None,
            summary_text=summary,
            statements=[academic_text] if academic_text else [],
            context_link_text=None,
            academic_context_text=academic_text,
            scores=scores,
            trend_status=trend_status,
            evidence_rows=[],
            now=now,
            academic_db=academic_db,
        )

    active_list.sort(key=lambda x: (x[1], x[0]))
    ordered_codes = [item[0] for item in active_list]
    primary = ordered_codes[0]
    earliest_onset = active_list[0][1]
    top_score = max(item[2] for item in active_list)
    state = "MULTIPLE_PERSISTENT" if len(ordered_codes) >= 2 else "EMERGING"

    statements: list[str] = []
    if "stress" in shifted_2plus:
        cnt = _count_recent_shifted(series_map["stress"])
        statements.append(f"Your reported stress has gone up over {cnt} check-ins.")
    if "overwhelm" in shifted_2plus:
        statements.append("Your reported overwhelm has stayed above your usual range.")
    if "connection" in shifted_2plus:
        statements.append("You reported feeling less connected.")
    if "routine" in shifted_2plus:
        statements.append("Your daily routine score shifted below your usual range.")
    if w3_open_late:
        statements.append("Your support request has remained open beyond 7 days with no first reply.")
    if w3_redirected:
        statements.append("Your support request was redirected two or more times across campus desks.")
    if academic_text:
        statements.append(academic_text)

    connection_steady = (
        "connection" not in shifted_2plus
        and bool(series_map.get("connection"))
        and not series_map["connection"][-1]["in_alarm"]
    )
    if w1_score >= mod_thresh and connection_steady:
        statements.append("You still feel connected to people on campus.")

    if state == "MULTIPLE_PERSISTENT":
        labels = [pat_cfg["patterns"][c]["label"] for c in ordered_codes]
        summary_text = f"Multiple patterns emerged ({', '.join(labels)}), ordered by when each began."
    else:
        summary_text = pat_cfg["patterns"][primary]["summary_template"]

    evidence_rows: list[dict[str, Any]] = []
    for code in ordered_codes:
        evidence_rows.append(
            {
                "kind": "support",
                "key": f"pattern_{code}",
                "label": pat_cfg["patterns"][code]["label"],
                "match_value": scores[code],
                "detail": pat_cfg["patterns"][code]["summary_template"],
            }
        )
    if w1_score >= mod_thresh and connection_steady:
        evidence_rows.append(
            {
                "kind": "counter_evidence",
                "key": "connection_steady",
                "label": "Social connection",
                "match_value": 1.0,
                "detail": "You still feel connected to people on campus.",
            }
        )
    if academic_text:
        evidence_rows.append(
            {
                "kind": "counter_evidence",
                "key": "academic_steady",
                "label": "Academic context",
                "match_value": 1.0,
                "detail": academic_text,
            }
        )

    return _save_wellbeing_finding(
        wb_db,
        existing=existing,
        student_id=student_id,
        state=state,
        primary_pattern=primary,
        patterns=ordered_codes,
        watching_notes=watching_notes,
        strength_label=_strength_label(top_score, cfg),
        onset_at=earliest_onset,
        summary_text=summary_text,
        statements=statements,
        context_link_text=context_link,
        academic_context_text=academic_text,
        scores=scores,
        trend_status=None,
        evidence_rows=evidence_rows,
        now=now,
        academic_db=academic_db,
    )


def _save_wellbeing_finding(
    wb_db: Session,
    *,
    existing: WellbeingFinding | None,
    student_id: str,
    state: str,
    primary_pattern: str | None,
    patterns: list[str],
    watching_notes: list[str],
    strength_label: str,
    onset_at: str | None,
    summary_text: str,
    statements: list[str],
    context_link_text: str | None,
    academic_context_text: str | None,
    scores: dict[str, float],
    trend_status: str | None,
    evidence_rows: list[dict[str, Any]],
    now: datetime,
    academic_db: Session | None = None,
) -> WellbeingFinding:
    if existing:
        was_active = existing.state in ("EMERGING", "MULTIPLE_PERSISTENT")
        existing.state = state
        existing.primary_pattern = primary_pattern
        existing.patterns_json = json.dumps(patterns)
        existing.watching_notes_json = json.dumps(watching_notes)
        existing.strength_label = strength_label
        existing.onset_at = onset_at
        existing.summary_text = summary_text
        existing.statements_json = json.dumps(statements)
        existing.context_link_text = context_link_text
        existing.academic_context_text = academic_context_text
        existing.scores_json = json.dumps(scores)
        existing.trend_status = trend_status
        if was_active and state == "NO_CHANGE":
            existing.is_resolved = True
            existing.resolved_at = now
        elif state in ("EMERGING", "MULTIPLE_PERSISTENT"):
            existing.is_resolved = False
            existing.resolved_at = None
        existing.updated_at = now
        finding = existing
    else:
        finding = WellbeingFinding(
            id=f"wbf_{student_id}",
            student_id=student_id,
            state=state,
            primary_pattern=primary_pattern,
            patterns_json=json.dumps(patterns),
            watching_notes_json=json.dumps(watching_notes),
            strength_label=strength_label,
            onset_at=onset_at,
            summary_text=summary_text,
            statements_json=json.dumps(statements),
            context_link_text=context_link_text,
            academic_context_text=academic_context_text,
            scores_json=json.dumps(scores),
            trend_status=trend_status,
            is_resolved=False,
            updated_at=now,
        )
        wb_db.add(finding)

    wb_db.flush()
    wb_db.query(WellbeingEvidence).filter(WellbeingEvidence.finding_id == finding.id).delete()
    for row in evidence_rows:
        wb_db.add(
            WellbeingEvidence(
                finding_id=finding.id,
                student_id=student_id,
                kind=row["kind"],
                key=row["key"],
                label=row["label"],
                match_value=row["match_value"],
                detail=row["detail"],
            )
        )
    wb_db.commit()
    if academic_db is not None:
        from backend.app.engine.pipeline import recompute_student_pipeline
        from backend.app.models import Student

        if academic_db.query(Student.id).filter(Student.id == student_id).first():
            recompute_student_pipeline(academic_db, student_id)
    return finding
