"""The predictors we grade side by side.

Our detector only means something next to simple rules anyone could write in a minute.
If "eta_slip" does not beat them, it is not adding value, and the accuracy page says so.

Every predictor reads one prediction row (see eval/predictions.py) and the thresholds.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Row = dict[str, Any]
Params = dict[str, Any]


def eta_slip(r: Row, p: Params) -> bool:
    """Ours: the broadcast ETA moved later by more than the threshold since the day before."""
    return r.get("slip_hours") is not None and r["slip_hours"] > p["slip_hours"]


def never_late(r: Row, p: Params) -> bool:
    """Baseline: trust the ship's own ETA. Never calls anything late."""
    return False


def always_late(r: Row, p: Params) -> bool:
    """Baseline: call every ship late. Its precision equals the share of ships that are late
    (the base rate); any useful predictor must beat that."""
    return True


def queue_at_destination(r: Row, p: Params) -> bool:
    """Baseline: call late if the destination port's median anchor wait is long. Needs no
    ETA history at all, only the congestion number."""
    q = r.get("dest_queue_median_h")
    return q is not None and q >= p["queue_min_median_hours"]


PREDICTORS: dict[str, tuple[Callable[[Row, Params], bool], str]] = {
    "eta_slip": (eta_slip, "Our detector: ETA moved later by more than the threshold"),
    "never_late": (never_late, "Baseline: trust the broadcast ETA, never call late"),
    "always_late": (always_late, "Baseline: call every ship late"),
    "queue_at_destination": (queue_at_destination,
                             "Baseline: call late when the destination port has a long queue"),
}
PRIMARY = "eta_slip"
