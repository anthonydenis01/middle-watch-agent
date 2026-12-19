"""Anchor queue: speed under 0.5 kn for 2+ hours inside a port's anchorage polygon.

An "episode" is a run of consecutive reports that are all slow and inside the
anchorage, with no gap longer than `max_gap_hours` between them. The queue for a day is
every ship with an episode that overlaps that day. Hours waited counts from the start
of the episode (which may be days earlier, hence the lookback) to its end or day end.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from mw.config import Config
from mw.geo import Port
from mw.records import Position, Signal

from . import day_bounds


@dataclass
class Episode:
    mmsi: int
    port: str
    start: datetime
    end: datetime
    last: Position

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600.0


def episodes(track: list[tuple[Position, str]], ports: dict[str, Port],
             cfg: Config) -> list[Episode]:
    vmax = float(cfg.t("anchor_queue.max_speed_kn", 0.5))
    gap = timedelta(hours=float(cfg.t("anchor_queue.max_gap_hours", 1.5)))
    min_h = float(cfg.t("anchor_queue.min_hours", 2))
    out: list[Episode] = []
    cur: Episode | None = None
    for p, pid in track:
        port = ports.get(pid)
        at_anchor = (port is not None and p.sog is not None and p.sog < vmax
                     and port.in_anchorage(p.lat, p.lon))
        if at_anchor and cur is not None and cur.port == pid and p.ts - cur.end <= gap:
            cur.end, cur.last = p.ts, p
            continue
        if cur is not None and cur.hours >= min_h:
            out.append(cur)
        cur = Episode(p.mmsi, pid, p.ts, p.ts, p) if at_anchor else None
    if cur is not None and cur.hours >= min_h:
        out.append(cur)
    return out


def detect(day: date, tracks: dict[int, list[tuple[Position, str]]], ports: dict[str, Port],
           cfg: Config) -> tuple[list[Signal], dict[str, dict[str, Any]]]:
    start, end = day_bounds(day)
    min_h = float(cfg.t("anchor_queue.min_hours", 2))
    signals: list[Signal] = []
    per_port: dict[str, list[Episode]] = {pid: [] for pid in ports}
    for _mmsi, track in tracks.items():
        eps = [e for e in episodes(track, ports, cfg) if e.end >= start and e.start < end]
        if not eps:
            continue
        e = max(eps, key=lambda x: x.end)  # the most recent wait that touches the day
        waited = (min(e.end, end) - e.start).total_seconds() / 3600.0
        # If the wait starts with the very first report we hold, it began before our
        # data did: the hours are a lower bound, and we say so.
        lower_bound = e.start <= track[0][0].ts
        per_port[e.port].append(e)
        signals.append(Signal(
            kind="anchor_queue", mmsi=e.mmsi, port=e.port,
            magnitude=max(0.0, min(1.0, (waited - min_h) / (48.0 - min_h))),
            evidence={
                "anchored_since": e.start.isoformat(),
                "last_seen_at_anchor": e.end.isoformat(),
                "hours_waited": round(waited, 1),
                "wait_started_before_data": lower_bound,
                "lat": round(e.last.lat, 4), "lon": round(e.last.lon, 4),
                "sog_kn": e.last.sog,
                "still_waiting_at_day_end": e.end >= end - timedelta(hours=2),
            },
            observed_at=e.end,
        ))
    stats: dict[str, dict[str, Any]] = {}
    for pid, eps in per_port.items():
        waits = sorted(round((min(e.end, end) - e.start).total_seconds() / 3600.0, 1)
                       for e in eps)
        at_end = [e for e in eps if e.end >= end - timedelta(hours=2)]
        stats[pid] = {
            "vessels_waited": len(eps),
            "at_anchor_at_day_end": len(at_end),
            "median_wait_hours": round(statistics.median(waits), 1) if waits else None,
            "max_wait_hours": max(waits) if waits else None,
        }
    return signals, stats
