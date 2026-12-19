"""Keep cargo ships in a watched area, drop everything else.

aisstream sends ship type only in ShipStaticData (every ~6 minutes per ship), so a
position is kept if its MMSI has EVER been seen with a cargo type, in this window or in
the vessel registry we keep from earlier days. NOAA has the type on every row.
"""

from __future__ import annotations

from collections.abc import Iterable

from mw.config import Config
from mw.geo import Port, port_for_position
from mw.records import Position, Static


def cargo_mmsis(statics: Iterable[Static], cfg: Config,
                known: dict[int, dict] | None = None) -> set[int]:
    types = set(cfg.t("ships.types", []))
    min_len = float(cfg.t("ships.min_length_m", 0) or 0)
    latest: dict[int, Static] = {}
    for s in statics:
        if s.ship_type is None:
            continue
        cur = latest.get(s.mmsi)
        if cur is None or s.ts >= cur.ts:
            latest[s.mmsi] = s
    keep: set[int] = set()
    for mmsi, s in latest.items():
        if s.ship_type in types and (s.length_m is None or s.length_m >= min_len):
            keep.add(mmsi)
    for mmsi, v in (known or {}).items():
        if mmsi in latest:
            continue
        if v.get("ship_type") in types and (not v.get("length_m") or v["length_m"] >= min_len):
            keep.add(mmsi)
    return keep


def tag_positions(positions: Iterable[Position], keep: set[int],
                  ports: dict[str, Port]) -> list[tuple[Position, str]]:
    out = []
    for p in positions:
        if p.mmsi not in keep:
            continue
        pid = port_for_position(ports, p.lat, p.lon)
        if pid:
            out.append((p, pid))
    return out
