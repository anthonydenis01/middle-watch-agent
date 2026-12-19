"""Threshold sweep with an honest tune / test split.

The question: how big must an ETA move be before we call a ship late? A small threshold
catches more late ships (recall up) and raises more false alarms (precision down).

The trap: try ten thresholds on the same arrivals and report the best one, and you have
graded yourself on the data you tuned on. So arrivals are split by date: the earlier part
(`tune`) picks the threshold, the later part (`test`) reports how that choice does on
arrivals it never saw. The test row is the number to quote.
"""

from __future__ import annotations

from typing import Any


def confusion(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    """pairs of (called, late) -> counts and rates. Rates are None when undefined."""
    tp = sum(1 for c, late in pairs if c and late)
    fp = sum(1 for c, late in pairs if c and not late)
    fn = sum(1 for c, late in pairs if not c and late)
    tn = sum(1 for c, late in pairs if not c and not late)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision is not None and recall is not None and precision + recall else None)
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": _r(precision), "recall": _r(recall), "f1": _r(f1)}


def _r(v: float | None) -> float | None:
    return round(v, 3) if v is not None else None


def sweep(cases: list[dict[str, Any]], thresholds: list[float], tune_fraction: float,
          min_cases: int) -> dict[str, Any]:
    """`cases` need: arrived_at (ISO), late (bool), max_slip (float or None)."""
    days = sorted({c["arrived_at"][:10] for c in cases})
    if len(days) < 2:
        split_day = None
        tune, test = cases, []
    else:
        split_day = days[max(1, int(len(days) * tune_fraction))]
        tune = [c for c in cases if c["arrived_at"][:10] < split_day]
        test = [c for c in cases if c["arrived_at"][:10] >= split_day]

    def at(t: float, subset: list[dict[str, Any]]) -> dict[str, Any]:
        return confusion([(c["max_slip"] is not None and c["max_slip"] > t, c["late"])
                          for c in subset])

    rows: list[dict[str, Any]] = [{"threshold_hours": t, "tune": at(t, tune),
                                   "test": at(t, test), "all": at(t, cases)}
                                  for t in thresholds]
    out: dict[str, Any] = {
        "split_day": split_day, "tune_cases": len(tune), "test_cases": len(test),
        "objective": "f1 on tune (ties: higher precision, then higher threshold)",
        "rows": rows, "chosen_threshold_hours": None, "test_at_chosen": None,
    }
    if len(tune) < min_cases or len(test) < min_cases:
        out["note"] = (f"not enough graded arrivals to tune and test (need {min_cases} in "
                       f"each part, have {len(tune)} and {len(test)}); the threshold stays "
                       "as configured")
        return out
    best = max(rows, key=lambda r: (r["tune"]["f1"] or -1, r["tune"]["precision"] or -1,
                                    r["threshold_hours"]))
    out["chosen_threshold_hours"] = best["threshold_hours"]
    out["test_at_chosen"] = best["test"]
    return out
