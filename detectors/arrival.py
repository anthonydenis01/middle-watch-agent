"""Arrival: the ship enters the port polygon. This is the ground truth for grading.

A ship already inside the port when we start watching has not "arrived": we need a
report outside the polygon shortly before the first report inside it. A ship that
steps out of the polygon while shifting between terminals has not arrived again either:
it must have been outside for at least `min_hours_outside` first. And a ship that clips a
corner of the polygon on its way out to sea has not arrived: it must stay inside for
`min_dwell_hours` (if we have reports that long after entry).
"""

from __future__ import annotations

from datetime import date, timedelta

from mw.config import Config
from mw.geo import Port
from mw.records import Position, Signal

from . import day_bounds


def detect(day: date, tracks: dict[int, list[tuple[Position, str]]], ports: dict[str, Port],
           cfg: Config) -> list[Signal]:
    start, end = day_bounds(day)
    max_gap = timedelta(hours=float(cfg.t("arrival.max_prior_gap_hours", 12)))
    min_out = timedelta(hours=float(cfg.t("arrival.min_hours_outside", 6)))
    dwell = timedelta(hours=float(cfg.t("arrival.min_dwell_hours", 1)))
    out: list[Signal] = []
    for mmsi, track in tracks.items():
        prev_outside: tuple[Position, str] | None = None
        last_inside: dict[str, Position] = {}
        for i, (p, pid) in enumerate(track):
            port = ports.get(pid)
            inside = port is not None and port.in_harbor(p.lat, p.lon)
            if not inside:
                prev_outside = (p, pid)
                continue
            was_inside = last_inside.get(pid)
            last_inside[pid] = p
            if prev_outside is None or prev_outside[1] != pid:
                continue
            last_out = prev_outside[0]
            prev_outside = None
            if p.ts - last_out.ts > max_gap or not (start <= p.ts < end):
                continue
            if was_inside is not None and p.ts - was_inside.ts < min_out:
                continue  # shifting berth, not a new arrival
            assert port is not None  # inside is only True when port exists
            if any(q_pid == pid and not port.in_harbor(q.lat, q.lon)
                   for q, q_pid in track[i + 1:] if q.ts - p.ts <= dwell):
                continue  # in and out again within the dwell time: passing through
            out.append(Signal(
                kind="arrival", mmsi=mmsi, port=pid, magnitude=0.0,
                evidence={
                    "arrived_at": p.ts.isoformat(),
                    "last_outside_at": last_out.ts.isoformat(),
                    "lat": round(p.lat, 4), "lon": round(p.lon, 4),
                },
                observed_at=p.ts,
            ))
    return out
