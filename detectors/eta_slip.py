"""ETA slip: the broadcast ETA moved later than the previous day's last value by more
than `min_slip_hours`.

The AIS ETA is typed in by the crew, so it is noisy: it can be stale, it can jump back,
it can be a placeholder. We compare one value per day (the last broadcast of each day)
to avoid firing on every keystroke.
"""

from __future__ import annotations

from datetime import date

from mw.config import Config
from mw.records import Signal, Static

from . import day_bounds


def detect(day: date, statics_by_mmsi: dict[int, list[Static]], cfg: Config,
           port_of: dict[int, str | None]) -> list[Signal]:
    start, end = day_bounds(day)
    min_slip = float(cfg.t("eta_slip.min_slip_hours", 6))
    out: list[Signal] = []
    for mmsi, sts in statics_by_mmsi.items():
        with_eta = [s for s in sts if s.eta is not None]
        prev = [s for s in with_eta if s.ts < start]
        today = [s for s in with_eta if start <= s.ts < end]
        if not prev or not today:
            continue
        before, now = prev[-1], today[-1]
        assert before.eta is not None and now.eta is not None
        slip_h = (now.eta - before.eta).total_seconds() / 3600.0
        if slip_h <= min_slip:
            continue
        out.append(Signal(
            kind="eta_slip", mmsi=mmsi, port=port_of.get(mmsi),
            magnitude=max(0.0, min(1.0, (slip_h - min_slip) / (4 * min_slip))),
            evidence={
                "eta_previous": before.eta.isoformat(),
                "eta_previous_broadcast_at": before.ts.isoformat(),
                "eta_now": now.eta.isoformat(),
                "eta_now_broadcast_at": now.ts.isoformat(),
                "slip_hours": round(slip_h, 1),
                "destination": now.destination,
            },
            observed_at=now.ts,
        ))
    return out
