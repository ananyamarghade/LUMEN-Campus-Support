import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from backend.app.config_loader import load_engine_config
from backend.app.models import CanonicalEvent, SignalObservation

SEMESTER_START = datetime(2026, 10, 12, 0, 0, 0, tzinfo=timezone.utc)


def parse_iso(ts: str) -> datetime:
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def week_index_for_dt(dt: datetime, origin: datetime = SEMESTER_START) -> int:
    delta_days = (dt - origin).total_seconds() / 86400.0
    return max(1, int(math.floor(delta_days / 7.0)) + 1)


def compute_series_metrics(
    raw_points: list[dict[str, Any]],
    signal_name: str,
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    if not raw_points:
        return []

    floors = cfg["floors"]
    bad_dirs = cfg["bad_directions"]
    floor = float(floors[signal_name])
    bad_dir = int(bad_dirs[signal_name])
    min_obs = int(cfg["baseline_min_observations"])
    mad_scale = float(cfg["mad_scale"])
    k = float(cfg["cusum"]["k"])
    h = float(cfg["cusum"]["h"])
    clear_zeros = int(cfg["cusum"]["clear_consecutive_zeros"])
    alpha = float(cfg["ewma"]["alpha"])
    z_gate = float(cfg["ewma"]["z_gate"])

    values = [float(p["value"]) for p in raw_points]
    init_slice = values[:min_obs]
    mu = float(np.median(init_slice))
    mad = float(np.median([abs(v - mu) for v in init_slice]))
    sigma = max(mad_scale * mad, floor)

    cusum = 0.0
    in_alarm = False
    consecutive_zeros = 0
    last_zero_at: str | None = None
    active_onset_at: str | None = None

    results: list[dict[str, Any]] = []
    for idx, pt in enumerate(raw_points):
        x = float(pt["value"])
        obs_at = str(pt["observed_at"])
        z = bad_dir * (x - mu) / sigma
        cusum = max(0.0, cusum + z - k)

        if cusum == 0.0:
            last_zero_at = obs_at
            if in_alarm:
                consecutive_zeros += 1
                if consecutive_zeros >= clear_zeros:
                    in_alarm = False
                    active_onset_at = None
                    consecutive_zeros = 0
        else:
            consecutive_zeros = 0

        if not in_alarm and cusum > h:
            in_alarm = True
            active_onset_at = last_zero_at or obs_at

        point_mu = mu
        point_sigma = sigma

        if idx >= min_obs and not in_alarm and abs(z) < z_gate:
            mu = (1.0 - alpha) * mu + alpha * x

        results.append(
            {
                "observed_at": obs_at,
                "week_index": int(pt["week_index"]),
                "value": round(x, 6),
                "baseline_mu": round(point_mu, 6),
                "baseline_sigma": round(point_sigma, 6),
                "z_score": round(z, 6),
                "cusum": round(cusum, 6),
                "in_alarm": bool(in_alarm),
                "onset_at": active_onset_at if in_alarm else None,
                "meta": pt.get("meta", {}),
            }
        )
    return results


def rebuild_student_signals(db: Session, student_id: str) -> dict[tuple[str, str], list[dict[str, Any]]]:
    cfg = load_engine_config()
    events = (
        db.query(CanonicalEvent)
        .filter(CanonicalEvent.student_id == student_id)
        .order_by(CanonicalEvent.occurred_at.asc(), CanonicalEvent.idempotency_key.asc())
        .all()
    )

    db.query(SignalObservation).filter(SignalObservation.student_id == student_id).delete()

    if not events:
        db.flush()
        return {}

    assessments: dict[str, dict[str, Any]] = {}
    score_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sub_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    att_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    act_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    earliest_dt: datetime | None = None

    for ev in events:
        payload = json.loads(ev.payload_json)
        if ev.event_type == "course_enrolled" and payload.get("enrolled_at"):
            dt = parse_iso(payload["enrolled_at"])
            if earliest_dt is None or dt < earliest_dt:
                earliest_dt = dt
        elif ev.event_type == "assessment_published":
            assessments[str(payload["assessment_id"])] = payload
        elif ev.event_type == "submission_recorded":
            sub_events[str(payload["course_id"])].append(payload)
        elif ev.event_type == "score_posted":
            score_events[str(payload["course_id"])].append(payload)
        elif ev.event_type == "attendance_recorded":
            att_events[str(payload["course_id"])].append(payload)
        elif ev.event_type == "activity_recorded":
            act_events[str(payload["course_id"])].append(payload)

    origin = earliest_dt.replace(hour=0, minute=0, second=0, microsecond=0) if earliest_dt else SEMESTER_START
    series_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
    max_observed_week = 1

    for cid, items in score_events.items():
        dedup: dict[str, dict[str, Any]] = {}
        for item in items:
            aid = str(item["assessment_id"])
            dedup[aid] = item
        ordered = []
        for aid, item in dedup.items():
            assess = assessments.get(aid, {})
            due_str = assess.get("due_at") or item.get("graded_at") or item.get("submitted_at")
            sort_dt = parse_iso(due_str) if due_str else origin
            obs_str = item.get("graded_at") or due_str or origin.strftime("%Y-%m-%dT%H:%M:%SZ")
            obs_dt = parse_iso(obs_str)
            w_idx = week_index_for_dt(sort_dt, origin)
            max_observed_week = max(max_observed_week, w_idx)
            ordered.append(
                {
                    "sort_key": (sort_dt, aid),
                    "observed_at": obs_str,
                    "week_index": w_idx,
                    "value": float(item["score"]) / float(item["max_score"]),
                    "meta": {
                        "assessment_id": aid,
                        "assessment_title": assess.get("title", aid),
                        "weight_pct": float(assess.get("weight_pct", 10.0)),
                        "topic_tags": assess.get("topic_tags", []),
                        "obs_dt": obs_dt.isoformat(),
                    },
                }
            )
        ordered.sort(key=lambda x: x["sort_key"])
        series_map[(cid, "score_ratio")] = compute_series_metrics(ordered, "score_ratio", cfg)

    for cid, items in sub_events.items():
        dedup_sub: dict[str, dict[str, Any]] = {}
        for item in items:
            aid = str(item["assessment_id"])
            dedup_sub[aid] = item
        ordered = []
        for aid, item in dedup_sub.items():
            assess = assessments.get(aid, {})
            due_str = item.get("due_at") or assess.get("due_at")
            sub_str = item.get("submitted_at")
            if not due_str or not sub_str:
                continue
            due_dt = parse_iso(due_str)
            sub_dt = parse_iso(sub_str)
            lateness_h = (sub_dt - due_dt).total_seconds() / 3600.0
            w_idx = week_index_for_dt(due_dt, origin)
            max_observed_week = max(max_observed_week, w_idx)
            ordered.append(
                {
                    "sort_key": (due_dt, aid),
                    "observed_at": sub_str,
                    "week_index": w_idx,
                    "value": lateness_h,
                    "meta": {
                        "assessment_id": aid,
                        "assessment_title": assess.get("title", aid),
                        "due_at": due_str,
                    },
                }
            )
        ordered.sort(key=lambda x: x["sort_key"])
        series_map[(cid, "lateness_h")] = compute_series_metrics(ordered, "lateness_h", cfg)

    for cid, items in act_events.items():
        dedup_act: dict[int, dict[str, Any]] = {}
        for item in items:
            w_idx = int(item["week_index"])
            dedup_act[w_idx] = item
            max_observed_week = max(max_observed_week, w_idx)
        ordered = []
        for w_idx in sorted(dedup_act.keys()):
            item = dedup_act[w_idx]
            w_start = item.get("week_start") or (origin + timedelta(days=(w_idx - 1) * 7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cnt = int(item["event_count"])
            ordered.append(
                {
                    "observed_at": w_start,
                    "week_index": w_idx,
                    "value": math.log1p(cnt),
                    "meta": {"event_count": cnt},
                }
            )
        series_map[(cid, "activity_log")] = compute_series_metrics(ordered, "activity_log", cfg)

    att_window = int(cfg["attendance_rolling_window"])
    status_val = {"present": 1.0, "excused": 1.0, "late": 0.5, "absent": 0.0}
    for cid, items in att_events.items():
        dedup_att: dict[str, dict[str, Any]] = {}
        for item in items:
            dedup_att[str(item["session_id"])] = item
        sessions = []
        for sid, item in dedup_att.items():
            sdt = parse_iso(item["session_at"])
            w_idx = week_index_for_dt(sdt, origin)
            max_observed_week = max(max_observed_week, w_idx)
            sessions.append(
                {
                    "sort_key": (sdt, sid),
                    "observed_at": item["session_at"],
                    "week_index": w_idx,
                    "score": status_val.get(str(item["status"]).lower(), 1.0),
                }
            )
        sessions.sort(key=lambda x: x["sort_key"])
        weekly_last: dict[int, dict[str, Any]] = {}
        rolling_scores: list[float] = []
        for sess in sessions:
            rolling_scores.append(float(sess["score"]))
            window_slice = rolling_scores[-att_window:]
            rate = sum(window_slice) / len(window_slice)
            weekly_last[sess["week_index"]] = {
                "observed_at": sess["observed_at"],
                "week_index": sess["week_index"],
                "value": rate,
                "meta": {"sessions_in_window": len(window_slice)},
            }
        ordered = [weekly_last[w] for w in sorted(weekly_last.keys())]
        series_map[(cid, "attendance_rate")] = compute_series_metrics(ordered, "attendance_rate", cfg)

    weekly_load: dict[int, float] = {w: 0.0 for w in range(1, max_observed_week + 1)}
    for _aid, assess in assessments.items():
        due_dt = parse_iso(assess["due_at"])
        w_idx = week_index_for_dt(due_dt, origin)
        if 1 <= w_idx <= max_observed_week:
            weekly_load[w_idx] += float(assess["weight_pct"])

    load_points = []
    for w in range(1, max_observed_week + 1):
        w_dt = origin + timedelta(days=(w - 1) * 7)
        load_points.append(
            {
                "observed_at": w_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "week_index": w,
                "value": weekly_load[w],
                "meta": {"weight_pct_total": weekly_load[w]},
            }
        )
    series_map[("__ALL__", "load_index")] = compute_series_metrics(load_points, "load_index", cfg)

    for (cid, sig_name), points in series_map.items():
        for pt in points:
            db.add(
                SignalObservation(
                    student_id=student_id,
                    course_id=cid,
                    signal_name=sig_name,
                    observed_at=pt["observed_at"],
                    week_index=pt["week_index"],
                    value=pt["value"],
                    baseline_mu=pt["baseline_mu"],
                    baseline_sigma=pt["baseline_sigma"],
                    z_score=pt["z_score"],
                    cusum=pt["cusum"],
                    in_alarm=pt["in_alarm"],
                    onset_at=pt["onset_at"],
                    meta_json=json.dumps(pt["meta"]),
                )
            )
    db.flush()
    return series_map
