"""The five rules. Rules detect, the model only explains.

Every detector is a pure function: records and config in, Signals out. No network, no
clock, no model. That is what makes them testable on recorded data.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta

from mw.records import Position, Static

KINDS = ("eta_slip", "anchor_queue", "destination_change", "weather", "arrival")


def by_mmsi_positions(tagged: Iterable[tuple[Position, str]]
                      ) -> dict[int, list[tuple[Position, str]]]:
    out: dict[int, list[tuple[Position, str]]] = defaultdict(list)
    for p, port in tagged:
        out[p.mmsi].append((p, port))
    for v in out.values():
        v.sort(key=lambda x: x[0].ts)
    return out


def by_mmsi_statics(statics: Iterable[Static]) -> dict[int, list[Static]]:
    out: dict[int, list[Static]] = defaultdict(list)
    for s in statics:
        out[s.mmsi].append(s)
    for v in out.values():
        v.sort(key=lambda s: s.ts)
    return out


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0), tzinfo=UTC)
    return start, start + timedelta(days=1)
