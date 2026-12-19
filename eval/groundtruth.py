"""Check the ground truth itself.

The grade is only as good as the arrivals it is graded against, and the queue number is
only as good as the anchor detector. Neither has a perfect referee, but AIS gives us a
free second opinion: each ship reports its own navigation status (1 = at anchor,
5 = moored). The crew sets it by hand and often forgets, so it is a cross-check, not the
truth. Disagreements are where to look; `scripts/label_arrivals.py` is how to look.

Per day we count (on positions of that day only):
- anchor agreement: of our "at anchor" reports, how many say status 1 themselves
- anchor coverage: of slow ships saying status 1 in a watch box, how many we count, and how
  many sit outside every polygon we draw (a sign our anchorage rectangle is wrong)
- arrival confirmation: of arrivals with 12 h of data after them, how many are seen
  stopped inside the harbor (berthed), and how many report status 5 (moored)
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from detectors import day_bounds
from detectors.anchor_queue import episodes
from mw.config import Config
from mw.geo import Port
from mw.records import Position, Signal

AT_ANCHOR, MOORED = 1, 5


def check_day(day: date, tracks: dict[int, list[tuple[Position, str]]], arrivals: list[Signal],
              ports: dict[str, Port], cfg: Config) -> Counter[str]:
    start, end = day_bounds(day)
    vmax = float(cfg.t("anchor_queue.max_speed_kn", 0.5))
    c: Counter[str] = Counter()

    def add(port: str, key: str, n: int = 1) -> None:
        c[key] += n
        c[f"{port}.{key}"] += n

    for track in tracks.values():
        eps = episodes(track, ports, cfg)
        for p, pid in track:
            if not (start <= p.ts < end):
                continue
            port = ports[pid]
            in_ep = any(e.port == pid and e.start <= p.ts <= e.end for e in eps)
            if in_ep:
                add(pid, "anchor_pos")
                if p.nav_status is not None:
                    add(pid, "anchor_pos_status_known")
                    if p.nav_status == AT_ANCHOR:
                        add(pid, "anchor_pos_says_anchor")
            if p.nav_status == AT_ANCHOR and p.sog is not None and p.sog < vmax:
                add(pid, "selfreport_anchor_pos")
                if in_ep:
                    add(pid, "selfreport_anchor_pos_counted")
                elif port.in_harbor(p.lat, p.lon):
                    add(pid, "selfreport_anchor_pos_in_harbor")
                elif not port.in_anchorage(p.lat, p.lon):
                    add(pid, "selfreport_anchor_pos_outside_polygons")

    by_mmsi = {m: t for m, t in tracks.items()}
    after = timedelta(hours=12)
    for a in arrivals:
        arrived = a.observed_at
        if arrived + after > end:
            continue  # not enough data after it in this window to confirm
        track = by_mmsi.get(a.mmsi, [])
        later = [p for p, pid in track if pid == a.port and arrived <= p.ts <= arrived + after]
        add(a.port or "?", "arrivals_checkable")
        port = ports[a.port or ""]
        if any(port.in_harbor(p.lat, p.lon) and p.sog is not None and p.sog < vmax
               for p in later):
            add(a.port or "?", "arrivals_berthed_12h")
        if any(p.nav_status == MOORED for p in later):
            add(a.port or "?", "arrivals_status_moored_12h")
    return c


def write_day(root: Path, day: date, counts: Counter[str]) -> None:
    p = root / "checks" / f"day={day.isoformat()}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"day": day.isoformat(), "counts": dict(counts)}, indent=1))


def _share(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def _rates(c: Counter[str], prefix: str = "") -> dict[str, Any]:
    g = lambda k: c.get(prefix + k, 0)  # noqa: E731
    return {
        "anchor_agreement": {
            "share": _share(g("anchor_pos_says_anchor"), g("anchor_pos_status_known")),
            "of_reports": g("anchor_pos_status_known"),
            "meaning": "of reports we count as at anchor, share where the ship says 'at anchor'",
        },
        "anchor_coverage": {
            "share": _share(g("selfreport_anchor_pos_counted"), g("selfreport_anchor_pos")),
            "of_reports": g("selfreport_anchor_pos"),
            "outside_our_polygons": _share(g("selfreport_anchor_pos_outside_polygons"),
                                           g("selfreport_anchor_pos")),
            "inside_harbor": _share(g("selfreport_anchor_pos_in_harbor"),
                                    g("selfreport_anchor_pos")),
            "meaning": "of stopped ships saying 'at anchor', share our anchor detector counts",
        },
        "arrival_confirmation": {
            "berthed_within_12h": _share(g("arrivals_berthed_12h"), g("arrivals_checkable")),
            "says_moored_within_12h": _share(g("arrivals_status_moored_12h"),
                                             g("arrivals_checkable")),
            "of_arrivals": g("arrivals_checkable"),
            "meaning": "of detected arrivals, share seen stopped in the harbor within 12 h",
        },
    }


def summarize(c: Counter[str], days: int) -> dict[str, Any]:
    ports = sorted({k.split(".", 1)[0] for k in c if "." in k})
    return {"days": days, **_rates(c),
            "by_port": {p: _rates(c, p + ".") for p in ports}}
