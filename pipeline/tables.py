"""Daily tables in Parquet, read back with DuckDB.

Layout (local `data/processed/`, same keys under `processed/` in S3):

    positions/day=2026-06-29/part.parquet   cargo ships inside a watch box
    statics/day=2026-06-29/part.parquet     name, type, destination, ETA, draught
    vessels.json                            registry: last known type/name per MMSI

Why Parquet + DuckDB and not a database: see docs/DECISIONS.md D-004.
"""

from __future__ import annotations

import csv
import json
import tempfile
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from mw.aistime import parse_ts
from mw.records import Position, Static

POS_COLS = ["mmsi", "ts", "lat", "lon", "sog", "cog", "heading", "nav_status", "port", "source"]
POS_TYPES = {"mmsi": "BIGINT", "ts": "TIMESTAMPTZ", "lat": "DOUBLE", "lon": "DOUBLE",
             "sog": "DOUBLE", "cog": "DOUBLE", "heading": "DOUBLE", "nav_status": "INTEGER",
             "port": "VARCHAR", "source": "VARCHAR"}
ST_COLS = ["mmsi", "ts", "name", "imo", "ship_type", "destination", "eta", "draught",
           "length_m", "source"]
ST_TYPES = {"mmsi": "BIGINT", "ts": "TIMESTAMPTZ", "name": "VARCHAR", "imo": "VARCHAR",
            "ship_type": "INTEGER", "destination": "VARCHAR", "eta": "TIMESTAMPTZ",
            "draught": "DOUBLE", "length_m": "DOUBLE", "source": "VARCHAR"}


def _fmt(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.isoformat()
    return v


def _write_parquet(rows: Iterable[list[Any]], cols: list[str], types: dict[str, str],
                   dest: Path) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="",
                                     encoding="utf-8") as tmp:
        w = csv.writer(tmp)
        w.writerow(cols)
        for r in rows:
            w.writerow([_fmt(v) for v in r])
            n += 1
        tmp_path = tmp.name
    con = duckdb.connect()
    try:
        col_spec = "{" + ", ".join(f"'{c}': '{types[c]}'" for c in cols) + "}"
        con.execute(
            f"COPY (SELECT * FROM read_csv('{tmp_path}', header=true, columns={col_spec}, "
            f"nullstr='') ORDER BY mmsi, ts) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)"
        )
    finally:
        con.close()
        Path(tmp_path).unlink(missing_ok=True)
    return n


def day_dir(root: Path, table: str, day: date) -> Path:
    return root / table / f"day={day.isoformat()}" / "part.parquet"


def write_day(root: Path, day: date, positions: list[tuple[Position, str]],
              statics: list[Static]) -> dict[str, int]:
    pos_rows = ([p.mmsi, p.ts, p.lat, p.lon, p.sog, p.cog, p.heading, p.nav_status, port,
                 p.source] for p, port in positions)
    st_rows = ([s.mmsi, s.ts, s.name, s.imo, s.ship_type, s.destination, s.eta, s.draught,
                s.length_m, s.source] for s in statics)
    return {
        "positions": _write_parquet(pos_rows, POS_COLS, POS_TYPES,
                                    day_dir(root, "positions", day)),
        "statics": _write_parquet(st_rows, ST_COLS, ST_TYPES, day_dir(root, "statics", day)),
    }


def _existing(root: Path, table: str, days: list[date]) -> list[str]:
    return [str(day_dir(root, table, d)) for d in days if day_dir(root, table, d).exists()]


def _ts(v: Any) -> datetime | None:
    """Timestamps come back from DuckDB as epoch microseconds (see _select)."""
    if v is None:
        return None
    if isinstance(v, int):
        return datetime.fromtimestamp(v / 1_000_000, tz=UTC)
    return parse_ts(str(v))


def _select(cols: list[str], types: dict[str, str]) -> str:
    # Reading TIMESTAMPTZ straight into Python makes DuckDB import pytz; epoch_us avoids it.
    return ", ".join(f"epoch_us({c})" if types[c] == "TIMESTAMPTZ" else c for c in cols)


def load_positions(root: Path, days: list[date]) -> list[tuple[Position, str]]:
    files = _existing(root, "positions", days)
    if not files:
        return []
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    rows = con.execute(f"SELECT {_select(POS_COLS, POS_TYPES)} FROM read_parquet({files!r}) "
                       "ORDER BY mmsi, ts").fetchall()
    con.close()
    out = []
    for r in rows:
        ts = _ts(r[1])
        assert ts is not None
        out.append((Position(mmsi=int(r[0]), ts=ts, lat=r[2], lon=r[3], sog=r[4], cog=r[5],
                             heading=r[6], nav_status=r[7], source=r[9]), r[8]))
    return out


def load_statics(root: Path, days: list[date]) -> list[Static]:
    files = _existing(root, "statics", days)
    if not files:
        return []
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    rows = con.execute(f"SELECT {_select(ST_COLS, ST_TYPES)} FROM read_parquet({files!r}) "
                       "ORDER BY mmsi, ts").fetchall()
    con.close()
    out = []
    for r in rows:
        ts = _ts(r[1])
        assert ts is not None
        out.append(Static(mmsi=int(r[0]), ts=ts, name=r[2], imo=r[3], ship_type=r[4],
                          destination=r[5], eta=_ts(r[6]), draught=r[7], length_m=r[8],
                          source=r[9]))
    return out


def days_back(day: date, n: int) -> list[date]:
    return [day - timedelta(days=i) for i in range(n, -1, -1)]


def update_registry(root: Path, statics: Iterable[Static]) -> dict[int, dict[str, Any]]:
    path = root / "vessels.json"
    reg: dict[int, dict[str, Any]] = {}
    if path.exists():
        reg = {int(k): v for k, v in json.loads(path.read_text()).items()}
    for s in statics:
        cur = reg.get(s.mmsi, {})
        if cur.get("last_seen") and cur["last_seen"] > s.ts.isoformat():
            continue
        reg[s.mmsi] = {
            "name": s.name or cur.get("name"),
            "imo": s.imo or cur.get("imo"),
            "ship_type": s.ship_type if s.ship_type is not None else cur.get("ship_type"),
            "length_m": s.length_m or cur.get("length_m"),
            "last_seen": s.ts.isoformat(),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({str(k): v for k, v in sorted(reg.items())}, indent=0))
    return reg


def load_registry(root: Path) -> dict[int, dict[str, Any]]:
    path = root / "vessels.json"
    if not path.exists():
        return {}
    return {int(k): v for k, v in json.loads(path.read_text()).items()}
