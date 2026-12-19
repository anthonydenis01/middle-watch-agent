"""Grade the agent, and simple baselines, against what actually happened.

Definitions (thresholds in config/thresholds.yml, `grading`):

- Ground truth "late": the ship entered the port polygon more than
  `late_threshold_hours` after the ETA it was broadcasting `eta_lead_hours` (72 h) before
  arrival (the last ETA broadcast in the 24 h before that mark).
- A predictor "called late" if it fired on any of that ship's prediction rows from the
  day before the 72 h mark up to the arrival, using only rows whose inputs ended BEFORE the
  arrival (`input_cutoff`). That last rule stops hindsight from leaking into the grade.

Each arrival with a usable 72 h ETA is one graded case. Arrivals without one are counted
as ungradeable, with the reason, never dropped silently (coverage). Results are reported
for our detector and for every baseline in eval/predictors.py, plus a threshold sweep.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from mw.config import Config
from mw.privacy import excluded_prefixes, shown_name
from mw.records import Static

from . import predictions as plog
from .predictors import PREDICTORS, PRIMARY
from .sweep import confusion, sweep


def _read_days(root: Path, table: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in sorted((root / table).glob("day=*.json")):
        out.extend(json.loads(p.read_text()))
    return out


def write_day_list(root: Path, table: str, day: date, rows: list[dict[str, Any]]) -> None:
    p = root / table / f"day={day.isoformat()}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rows, indent=1, default=str))


def _params(cfg: Config) -> dict[str, Any]:
    return {"slip_hours": float(cfg.t("eta_slip.min_slip_hours", 6)),
            "queue_min_median_hours": float(cfg.t("grading.baselines.queue_min_median_hours", 12))}


def grade(root: Path, statics: list[Static], cfg: Config, as_of: datetime) -> dict[str, Any]:
    lead = timedelta(hours=float(cfg.t("grading.eta_lead_hours", 72)))
    late_h = float(cfg.t("grading.late_threshold_hours", 12))
    min_slip = float(cfg.t("eta_slip.min_slip_hours", 6))
    close_after = timedelta(days=float(cfg.t("grading.close_after_days", 5)))
    min_cases = int(cfg.t("grading.min_cases_for_rates", 10))
    params = _params(cfg)

    arrivals = _read_days(root, "arrivals")
    rows_by: dict[int, list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for f in plog.load_all(root):
        cutoff = datetime.fromisoformat(f["input_cutoff"])
        for r in f["rows"]:
            rows_by[int(r["mmsi"])].append((cutoff, {**r, "day": f["day"]}))
    etas_by: dict[int, list[Static]] = defaultdict(list)
    for s in statics:
        if s.eta is not None:
            etas_by[s.mmsi].append(s)
    for v in etas_by.values():
        v.sort(key=lambda s: s.ts)

    cases: list[dict[str, Any]] = []
    ungradeable: Counter[str] = Counter()
    per_port: dict[str, Counter[str]] = defaultdict(Counter)
    used_rows: set[tuple[int, str]] = set()
    for a in arrivals:
        mmsi, port = int(a["mmsi"]), a["port"]
        arrived = datetime.fromisoformat(a["arrived_at"])
        per_port[port]["arrivals"] += 1
        ref_time = arrived - lead
        window = [s for s in etas_by.get(mmsi, [])
                  if ref_time - timedelta(hours=24) <= s.ts <= ref_time]
        if not window:
            reason = ("never broadcast an ETA while we watched" if not etas_by.get(mmsi)
                      else "no ETA broadcast in the 24 h before the 72 h mark")
            ungradeable[reason] += 1
            continue
        per_port[port]["gradeable"] += 1
        eta_ref = window[-1].eta
        assert eta_ref is not None
        delay = (arrived - eta_ref).total_seconds() / 3600.0
        first_day = (ref_time - timedelta(hours=24)).date().isoformat()
        rows = [r for cutoff, r in rows_by.get(mmsi, [])
                if first_day <= r["day"] and cutoff <= arrived]  # no hindsight
        for r in rows:
            used_rows.add((mmsi, r["day"]))
        slips = [r["slip_hours"] for r in rows if r.get("slip_hours") is not None]
        cases.append({
            "mmsi": mmsi, "name": shown_name(a.get("name"), excluded_prefixes()), "port": port,
            "arrived_at": arrived.isoformat(), "eta_72h": eta_ref.isoformat(),
            "delay_hours": round(delay, 1), "late": delay > late_h,
            "max_slip": max(slips) if slips else None,
            # A ship with no prediction row is judged on an empty row, so "always late"
            # still fires for it: a baseline must not depend on what we happened to log.
            "fired": {name: any(fn(r, params) for r in (rows or [{}]))
                      for name, (fn, _) in PREDICTORS.items()},
            "_seen": [s for s in etas_by.get(mmsi, []) if ref_time <= s.ts <= arrived],
        })

    results = {}
    for name, (_, desc) in PREDICTORS.items():
        results[name] = {"description": desc,
                         **confusion([(c["fired"][name], c["late"]) for c in cases])}
    primary = results[PRIMARY]
    late_n = sum(1 for c in cases if c["late"])

    for c in cases:
        c["outcome"] = (("tp" if c["late"] else "fp") if c["fired"][PRIMARY]
                        else ("fn" if c["late"] else "tn"))
        seen = c.pop("_seen")
        if c["outcome"] == "fn":
            c["reason"] = _miss_reason(seen, min_slip)
        elif c["outcome"] == "fp":
            c["reason"] = (f"arrived {c['delay_hours']:.1f} h after the 72 h ETA, inside the "
                           f"{late_h:.0f} h tolerance")

    open_calls = calls_without_arrival = 0
    for mmsi, items in rows_by.items():
        for _, r in items:
            if (mmsi, r["day"]) in used_rows or not PREDICTORS[PRIMARY][0](r, params):
                continue
            eta_now = datetime.fromisoformat(r["eta_now"])
            if as_of - eta_now > close_after:
                calls_without_arrival += 1
            else:
                open_calls += 1

    gradeable = len(cases)
    return {
        "as_of": as_of.astimezone(UTC).isoformat(),
        "definitions": {
            "late": f"arrival more than {late_h:.0f} h after the ETA broadcast "
                    f"{lead.total_seconds() / 3600:.0f} h before arrival",
            "called_late": f"an ETA slip of more than {min_slip:.0f} h flagged before arrival, "
                           "using only data available before the arrival",
        },
        "graded": gradeable,
        "enough_data": gradeable >= min_cases,
        "min_cases_for_rates": min_cases,
        "base_rate_late": round(late_n / gradeable, 3) if gradeable else None,
        "counts": {k: primary[k] for k in ("tp", "fp", "fn", "tn")},
        "precision": primary["precision"],
        "recall": primary["recall"],
        "f1": primary["f1"],
        "predictors": results,
        "sweep": sweep(cases, [float(x) for x in cfg.t("grading.sweep.slip_hours", [])],
                       float(cfg.t("grading.sweep.tune_fraction", 0.6)), min_cases),
        "coverage": {
            "arrivals_seen": len(arrivals),
            "gradeable": gradeable,
            "share_gradeable": round(gradeable / len(arrivals), 3) if arrivals else None,
            "ungradeable_reasons": dict(ungradeable),
            "by_port": {p: {"arrivals": c["arrivals"], "gradeable": c["gradeable"],
                            "share_gradeable": round(c["gradeable"] / c["arrivals"], 3)}
                        for p, c in sorted(per_port.items())},
        },
        "arrivals_seen": len(arrivals),
        "ungradeable_arrivals": sum(ungradeable.values()),
        "open_calls": open_calls,
        "calls_without_arrival": calls_without_arrival,
        "ground_truth_checks": _ground_truth(root),
        "misses": [c for c in cases if c["outcome"] == "fn"],
        "false_alarms": [c for c in cases if c["outcome"] == "fp"],
        "cases": cases,
    }


def _miss_reason(seen: list[Static], min_slip: float) -> str:
    if len(seen) < 2 or all(s.eta == seen[0].eta for s in seen):
        return "the crew never updated the broadcast ETA before arrival"
    moves = [(b.eta - a.eta).total_seconds() / 3600.0  # type: ignore[operator]
             for a, b in zip(seen, seen[1:], strict=False)]
    biggest = max(moves, default=0.0)
    if biggest <= min_slip:
        return (f"the ETA moved at most {biggest:.1f} h in one step, below the "
                f"{min_slip:.0f} h threshold")
    return "unknown"


def _ground_truth(root: Path) -> dict[str, Any]:
    """Sum the daily cross-checks written by eval/groundtruth.py."""
    total: Counter[str] = Counter()
    days = 0
    for p in sorted((root / "checks").glob("day=*.json")):
        total.update(json.loads(p.read_text())["counts"])
        days += 1
    from .groundtruth import summarize

    return summarize(total, days)
