"""The prediction log: what the agent believed about each ship, written once, never edited.

One file per day, `processed/predictions/day=D.json`. Every ship that broadcast an ETA that
day gets a row with the raw *scores* (how far the ETA moved, how long the queue is at its
destination), not just a yes/no. That lets the threshold sweep re-decide the call later,
offline, without re-running anything.

Two rules make the log honest:
1. Write-once. If the file exists, it is kept. A re-run with different content is saved
   next to it as `day=D.rerun-<time>.json` for inspection, and the grader ignores it.
2. Every file says when its inputs ended (`input_cutoff`, the end of the day). The grader
   only uses a prediction for an arrival if its inputs ended before the ship arrived,
   so no prediction can be graded with knowledge of the outcome.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from detectors import day_bounds
from detectors.destination_change import port_of_destination
from mw.config import Config
from mw.geo import Port
from mw.records import Static

log = logging.getLogger("eval.predictions")


def build_rows(day: date, statics_by_mmsi: dict[int, list[Static]], port_of: dict[int, str | None],
               queue: dict[str, dict[str, Any]], names: dict[int, str | None],
               ports: dict[str, Port]) -> list[dict[str, Any]]:
    start, end = day_bounds(day)
    rows: list[dict[str, Any]] = []
    for mmsi, sts in sorted(statics_by_mmsi.items()):
        with_eta = [s for s in sts if s.eta is not None and s.ts < end]
        today = [s for s in with_eta if s.ts >= start]
        if not today:
            continue
        now = today[-1]
        prev = [s for s in with_eta if s.ts < start]
        before = prev[-1] if prev else None
        assert now.eta is not None
        slip = ((now.eta - before.eta).total_seconds() / 3600.0
                if before is not None and before.eta is not None else None)
        dest = port_of_destination(now.destination, ports) or port_of.get(mmsi)
        q = queue.get(dest or "", {})
        rows.append({
            "mmsi": mmsi, "name": names.get(mmsi), "port": port_of.get(mmsi),
            "destination": now.destination, "dest_port": dest,
            "eta_now": now.eta.isoformat(), "eta_now_broadcast_at": now.ts.isoformat(),
            "eta_previous": before.eta.isoformat() if before and before.eta else None,
            "slip_hours": round(slip, 2) if slip is not None else None,
            "dest_queue_vessels": q.get("vessels_waited"),
            "dest_queue_median_h": q.get("median_wait_hours"),
        })
    return rows


def _digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def write_once(root: Path, day: date, rows: list[dict[str, Any]], cfg: Config,
               made_at: datetime) -> str:
    """Returns "written", "unchanged" or "kept_original"."""
    _, end = day_bounds(day)
    folder = root / "predictions"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"day={day.isoformat()}.json"
    payload = {
        "day": day.isoformat(),
        "made_at": made_at.isoformat(),
        "input_cutoff": end.isoformat(),
        "thresholds": {"eta_slip.min_slip_hours": cfg.t("eta_slip.min_slip_hours")},
        "digest": _digest(rows),
        "rows": rows,
    }
    if not path.exists():
        path.write_text(json.dumps(payload, indent=1))
        return "written"
    original = json.loads(path.read_text())
    if original.get("digest") == payload["digest"]:
        return "unchanged"
    rerun = folder / f"day={day.isoformat()}.rerun-{made_at:%Y%m%dT%H%M%S}.json"
    rerun.write_text(json.dumps(payload, indent=1))
    log.warning("predictions for %s already exist with different content; kept the original, "
                "saved the re-run as %s", day, rerun.name)
    return "kept_original"


def load_all(root: Path) -> list[dict[str, Any]]:
    """Original prediction files only (re-runs are never graded)."""
    out = []
    for p in sorted((root / "predictions").glob("day=*.json")):
        if ".rerun-" in p.name:
            continue
        out.append(json.loads(p.read_text()))
    return out
