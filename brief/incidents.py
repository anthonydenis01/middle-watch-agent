"""Group signals into one incident per vessel per day, root cause first.

Same idea as v1's severity.py: the weather explains the anchor wait, the anchor wait
explains the ETA slip, so the incident is filed under the earliest cause in
`incidents.primary_order` and the others ride along as correlated signals.

    severity = base(primary) + magnitude bonus + correlated-signal bonus, capped at 100
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from mw.config import Config
from mw.records import Incident, Signal


def build_incidents(day: date, signals: list[Signal], names: dict[int, str | None],
                    cfg: Config) -> list[Incident]:
    order: list[str] = list(cfg.t("incidents.primary_order", []))
    sev = cfg.t("incidents.severity", {}) or {}
    grouped: dict[int, list[Signal]] = defaultdict(list)
    for s in signals:
        if s.kind == "arrival":
            continue  # arrivals are ground truth, not problems
        grouped[s.mmsi].append(s)
    out: list[Incident] = []
    for mmsi, sigs in grouped.items():
        sigs.sort(key=lambda s: (order.index(s.kind) if s.kind in order else 99, -s.magnitude))
        primary = sigs[0]
        drivers: list[str] = []
        score = float(sev.get(primary.kind, 50))
        bonus = float(sev.get("magnitude_bonus_max", 20)) * primary.magnitude
        score += bonus
        if bonus >= 10:
            drivers.append(f"{primary.kind} well past threshold")
        if len(sigs) > 1:
            score += float(sev.get("correlated_signal_bonus", 8)) * (len(sigs) - 1)
            drivers.append(f"{len(sigs)} correlated signals")
        port = next((s.port for s in sigs if s.port), None)
        out.append(Incident(day=day.isoformat(), mmsi=mmsi, name=names.get(mmsi), port=port,
                            primary=primary.kind, signals=sigs,
                            severity=int(min(100, round(score))), drivers=drivers))
    out.sort(key=lambda i: (-i.severity, i.mmsi))
    return out
