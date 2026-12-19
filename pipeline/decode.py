"""Turn raw messages from either source into Position / Static records.

aisstream.io JSON: {"MessageType": ..., "MetaData": {...}, "Message": {<type>: {...}}}
NOAA MarineCadastre CSV: one row per position, ship type and size on every row,
but no destination and no ETA (so ETA slip and destination change cannot run on it).

AIS "not available" sentinels are turned into None here, once, so no detector has to
know that 102.3 knots or heading 511 means "unknown".
"""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from mw.aistime import parse_ts, resolve_eta
from mw.records import Position, Static

SOG_NA = 102.3
COG_NA = 360.0
HEADING_NA = 511


def _clean_str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).replace("@", " ").strip()
    return " ".join(s.split()) or None


def _sog(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f >= SOG_NA or f < 0 else f


def _cog(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f >= COG_NA or f < 0 else f


def _heading(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f >= HEADING_NA or f >= 360 or f < 0 else f


def _int(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _valid_latlon(lat: float | None, lon: float | None) -> bool:
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 \
        and not (lat == 0 and lon == 0)


# ---------------------------------------------------------------- aisstream.io

def decode_aisstream(line_obj: dict[str, Any],
                     max_horizon_days: int = 60) -> Position | Static | None:
    """Decode one line written by the collector ({"rx": ..., "m": message})."""
    m = line_obj.get("m")
    if not isinstance(m, dict):
        return None
    mtype = m.get("MessageType")
    meta = m.get("MetaData") or {}
    body = (m.get("Message") or {}).get(mtype) or {}
    mmsi = _int(meta.get("MMSI") or body.get("UserID"))
    if not mmsi:
        return None
    ts_raw = meta.get("time_utc") or line_obj.get("rx")
    try:
        ts = parse_ts(str(ts_raw))
    except ValueError:
        return None

    if mtype == "PositionReport":
        if body.get("Valid") is False:
            return None
        lat = body.get("Latitude", meta.get("latitude"))
        lon = body.get("Longitude", meta.get("longitude"))
        try:
            lat, lon = float(lat), float(lon)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        if not _valid_latlon(lat, lon):
            return None
        return Position(mmsi=mmsi, ts=ts, lat=lat, lon=lon, sog=_sog(body.get("Sog")),
                        cog=_cog(body.get("Cog")), heading=_heading(body.get("TrueHeading")),
                        nav_status=_int(body.get("NavigationalStatus")), source="aisstream")

    if mtype == "ShipStaticData":
        eta_obj = body.get("Eta") or {}
        eta = resolve_eta(_int(eta_obj.get("Month")), _int(eta_obj.get("Day")),
                          _int(eta_obj.get("Hour")), _int(eta_obj.get("Minute")),
                          ts, max_horizon_days)
        dim = body.get("Dimension") or {}
        a, b = _int(dim.get("A")), _int(dim.get("B"))
        length = float(a + b) if a is not None and b is not None and a + b > 0 else None
        draught = body.get("MaximumStaticDraught")
        if draught in ("", 0):
            draught = None
        imo = _int(body.get("ImoNumber"))
        return Static(mmsi=mmsi, ts=ts, name=_clean_str(body.get("Name") or meta.get("ShipName")),
                      imo=str(imo) if imo else None, ship_type=_int(body.get("Type")),
                      destination=_clean_str(body.get("Destination")), eta=eta,
                      draught=float(draught) if draught is not None else None,
                      length_m=length, source="aisstream")
    return None


def read_collector_files(paths: Iterable[Path]) -> Iterator[dict[str, Any]]:
    for p in paths:
        opener = gzip.open if p.suffix == ".gz" else open
        with opener(p, "rt", encoding="utf-8") as f:  # type: ignore[operator]
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


# ---------------------------------------------------------------- NOAA

NOAA_COLUMNS = ("mmsi", "base_date_time", "longitude", "latitude", "sog", "cog", "heading",
                "vessel_name", "imo", "call_sign", "vessel_type", "status", "length", "width",
                "draft", "cargo", "transceiver")


def decode_noaa_row(row: dict[str, str]) -> tuple[Position | None, Static | None]:
    mmsi = _int(row.get("mmsi"))
    if not mmsi:
        return None, None
    try:
        ts = parse_ts(row["base_date_time"])
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except (KeyError, ValueError):
        return None, None
    if not _valid_latlon(lat, lon):
        return None, None
    pos = Position(mmsi=mmsi, ts=ts, lat=lat, lon=lon, sog=_sog(row.get("sog")),
                   cog=_cog(row.get("cog")), heading=_heading(row.get("heading")),
                   nav_status=_int(row.get("status")), source="noaa")
    imo = (row.get("imo") or "").replace("IMO", "").strip() or None
    length = _int(row.get("length"))
    draft = row.get("draft")
    st = Static(mmsi=mmsi, ts=ts, name=_clean_str(row.get("vessel_name")), imo=imo,
                ship_type=_int(row.get("vessel_type")), destination=None, eta=None,
                draught=float(draft) if draft is not None and draft != "" else None,
                length_m=float(length) if length else None, source="noaa")
    return pos, st


def open_noaa_csv(path: Path) -> Iterator[dict[str, str]]:
    """Stream a NOAA day file (.csv.zst or .csv) row by row without unpacking to disk."""
    import csv

    if path.suffix == ".zst":
        import zstandard

        fh = open(path, "rb")  # noqa: SIM115
        text: io.TextIOBase = io.TextIOWrapper(
            zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8", newline="")
    else:
        text = open(path, encoding="utf-8", newline="")  # noqa: SIM115
    try:
        yield from csv.DictReader(text)
    finally:
        text.close()


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None
