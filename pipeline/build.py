"""Build one day's tables from collector files or from a NOAA day file."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from mw.config import Config
from mw.geo import Port, port_for_position
from mw.records import Position, Static

from . import decode, tables
from .filter import cargo_mmsis, tag_positions


def _in_day(ts: datetime, day: date) -> bool:
    return ts.astimezone(UTC).date() == day


def build_from_collector(day: date, raw_dir: Path, out: Path, cfg: Config,
                         ports: dict[str, Port]) -> dict[str, int]:
    """Decode every hourly file of `day` (and the hour files either side, since a message
    received at 00:00:01 may carry a 23:59:59 timestamp)."""
    files = sorted((raw_dir / day.isoformat()).glob("*.jsonl*"))
    horizon = int(cfg.t("eta_slip.max_eta_horizon_days", 60))
    positions: list[Position] = []
    statics: list[Static] = []
    for obj in decode.read_collector_files(files):
        rec = decode.decode_aisstream(obj, horizon)
        if rec is None or not _in_day(rec.ts, day):
            continue
        (positions if isinstance(rec, Position) else statics).append(rec)  # type: ignore[arg-type]
    return _finish(day, positions, statics, out, cfg, ports, raw_messages=len(files))


def build_from_noaa(day: date, noaa_file: Path, out: Path, cfg: Config,
                    ports: dict[str, Port], only_ports: Iterable[str] | None = None,
                    ) -> dict[str, int]:
    wanted = {pid: p for pid, p in ports.items() if not only_ports or pid in set(only_ports)}
    types = set(cfg.t("ships.types", []))
    positions: list[Position] = []
    last_static: dict[int, Static] = {}
    statics: list[Static] = []
    for row in decode.open_noaa_csv(noaa_file):
        try:  # cheap pre-filter on the raw strings before building records
            vt = int(row.get("vessel_type") or 0)
        except ValueError:
            continue
        if vt not in types:
            continue
        pos, st = decode.decode_noaa_row(row)
        if pos is None or not port_for_position(wanted, pos.lat, pos.lon):
            continue
        positions.append(pos)
        # NOAA repeats static fields on every row; keep one per ship per hour.
        if st is not None:
            prev = last_static.get(st.mmsi)
            if prev is None or (st.ts - prev.ts).total_seconds() >= 3600:
                statics.append(st)
                last_static[st.mmsi] = st
    return _finish(day, positions, statics, out, cfg, wanted)


def _finish(day: date, positions: list[Position], statics: list[Static], out: Path,
            cfg: Config, ports: dict[str, Port], raw_messages: int = 0) -> dict[str, int]:
    registry = tables.update_registry(out, statics)
    keep = cargo_mmsis(statics, cfg, registry)
    tagged = tag_positions(positions, keep, ports)
    kept_statics = [s for s in statics if s.mmsi in keep]
    counts = tables.write_day(out, day, tagged, kept_statics)
    counts["vessels"] = len({p.mmsi for p, _ in tagged})
    counts["decoded_positions"] = len(positions)
    counts["decoded_statics"] = len(statics)
    if raw_messages:
        counts["raw_files"] = raw_messages
    return counts
