"""Cut a small REAL AIS snapshot for the inbox demo's 11 vessels.

Reads the NOAA back-test positions (data/backtest/processed/positions, 27 to 30 June 2026,
built by scripts/noaa_day.py) and writes inbox/vessel_positions.json: for each vessel in
inbox/shipments.json, one position every 15 minutes plus every change of zone or of
moving/stopped, each tagged with the zone it is in (anchorage, harbor, approach) using the
same port polygons as the detectors (config/ports.yml).

The snapshot is committed so the agent and CI run without downloading NOAA data.
Run (only where the back-test data exists):  python scripts/build_vessel_snapshot.py
"""

import json
from datetime import UTC
from pathlib import Path

import duckdb
from shapely.geometry import Point

from mw.config import load_config
from mw.geo import load_ports

ROOT = Path(__file__).resolve().parent.parent
POSITIONS = ROOT / "data" / "backtest" / "processed" / "positions" / "*" / "part.parquet"
VESSELS = ROOT / "data" / "backtest" / "processed" / "vessels.json"
OUT = ROOT / "inbox" / "vessel_positions.json"
STEP_S = 15 * 60
STOPPED_KN = 0.5


def main() -> int:
    ports = load_ports(load_config())
    ships = json.loads((ROOT / "inbox" / "shipments.json").read_text(encoding="utf-8"))
    wanted = {s["imo"]: (s["vessel_name"], s["port"]) for s in ships["shipments"]}
    statics = json.loads(VESSELS.read_text(encoding="utf-8"))
    mmsi_of = {r["imo"]: int(m) for m, r in statics.items() if r.get("imo") in wanted}
    missing = set(wanted) - set(mmsi_of)
    assert not missing, f"no AIS record for IMO {missing}"

    con = duckdb.connect()
    vessels = []
    for imo in sorted(wanted, key=lambda i: wanted[i][0]):
        name, port_id = wanted[imo]
        port = ports[port_id]
        rows = con.execute(
            "select ts, lat, lon, sog, nav_status from read_parquet(?) where mmsi = ? order by ts",
            [str(POSITIONS), mmsi_of[imo]],
        ).fetchall()
        kept: list[dict] = []
        last_key = None
        last_t = None
        for ts, lat, lon, sog, nav in rows:
            p = Point(lon, lat)
            zone = (
                "anchorage"
                if port.anchorage.contains(p)
                else "harbor"
                if port.harbor.contains(p)
                else "approach"
            )
            stopped = sog is not None and sog < STOPPED_KN
            key = (zone, stopped)
            t = ts.astimezone(UTC)
            if last_t is None or key != last_key or (t - last_t).total_seconds() >= STEP_S:
                kept.append(
                    {
                        "ts": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "lat": round(lat, 4),
                        "lon": round(lon, 4),
                        "sog": None if sog is None else round(sog, 1),
                        "nav_status": nav,
                        "zone": zone,
                    }
                )
                last_key, last_t = key, t
        vessels.append(
            {
                "vessel_name": name,
                "imo": imo,
                "mmsi": mmsi_of[imo],
                "port": port_id,
                "positions": kept,
            }
        )
        print(f"  {name:22} {len(rows):5} reports -> {len(kept):4} kept")

    OUT.write_text(
        json.dumps(
            {
                "label": "REAL",
                "source": "NOAA Office for Coastal Management, MarineCadastre.gov AIS, "
                "daily files 27 to 30 June 2026",
                "note": "Positions of the 11 demo vessels inside each port's watch area only "
                "(the back-test keeps nothing outside it). One report every 15 minutes plus "
                "every change of zone or of moving/stopped. Times in UTC. Zones from "
                "config/ports.yml (hand-drawn rectangles, D-012, D-025).",
                "stopped_below_kn": STOPPED_KN,
                "vessels": vessels,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"OK: {len(vessels)} vessels -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
