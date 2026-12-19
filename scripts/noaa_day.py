#!/usr/bin/env python3
"""Download NOAA MarineCadastre AIS day(s) for one port and run the detectors on them.

    python scripts/noaa_day.py --day 2026-06-29 --port lalb
    python scripts/noaa_day.py --day 2026-06-27 --days 4 --port all   # 4-day back-test

NOAA publishes one national file per day (about 200 to 320 MB compressed, months behind
real time). There is no way to download only one area, so we stream the file once,
keep only cargo ships inside the chosen port's watch box, and (unless --keep) delete the
download afterwards. Files land in data/noaa/ (gitignored).

NOAA rows have no destination and no ETA, so on history only the anchor-queue and
arrival detectors can run. See docs/DECISIONS.md D-011.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from mw.config import DATA_DIR, load_config  # noqa: E402
from mw.geo import load_ports  # noqa: E402


def noaa_url(base: str, day: date) -> str:
    return f"{base}/csv{day.year}/ais-{day.isoformat()}.csv.zst"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"using cached {dest}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    for attempt in range(4):
        try:
            with httpx.stream("GET", url, timeout=60, follow_redirects=True) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", 0))
                got = 0
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
                        got += len(chunk)
                print(f"downloaded {got / 1e6:.0f} MB of {total / 1e6:.0f} MB")
            tmp.rename(dest)
            return dest
        except httpx.HTTPError as exc:
            wait = 2 ** (attempt + 1)
            print(f"download failed ({exc}), retry in {wait}s")
            time.sleep(wait)
    raise SystemExit(f"could not download {url}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=date.fromisoformat, required=True)
    ap.add_argument("--days", type=int, default=1, help="consecutive days from --day")
    ap.add_argument("--port", default="lalb", help="port id from config/ports.yml, or all")
    ap.add_argument("--data", type=Path, default=DATA_DIR / "backtest")
    ap.add_argument("--noaa-dir", type=Path, default=DATA_DIR / "noaa")
    ap.add_argument("--keep", action="store_true", help="keep the downloaded .zst files")
    args = ap.parse_args(argv)

    from mw.run import run_day
    from pipeline.build import build_from_noaa

    cfg = load_config()
    ports = load_ports(cfg)
    only = None if args.port == "all" else [args.port]
    if only and args.port not in ports:
        raise SystemExit(f"unknown port {args.port}; choose from {', '.join(ports)} or all")
    run_ports = ports if only is None else {args.port: ports[args.port]}
    processed, site = args.data / "processed", args.data / "site"

    days = [args.day + timedelta(days=i) for i in range(args.days)]
    for d in days:
        f = download(noaa_url(cfg.sources["noaa"]["base_url"], d),
                     args.noaa_dir / f"ais-{d.isoformat()}.csv.zst")
        t0 = time.perf_counter()
        counts = build_from_noaa(d, f, processed, cfg, run_ports, only)
        print(json.dumps({"day": d.isoformat(), **counts,
                          "seconds": round(time.perf_counter() - t0, 1)}))
        if not args.keep:
            f.unlink()

    for d in days:
        brief = run_day(d, processed, site, cfg, run_ports,
                        data_mode="historical replay: NOAA MarineCadastre AIS",
                        alerts=None, now=datetime.now(UTC))
        print(f"{d}: {brief['headline']}")
        for p in brief["ports"]:
            print(f"   {p['short']:<10} seen={p['vessels_seen']:<3} waited={p['vessels_waited']:<3}"
                  f" median_h={p['median_wait_hours']} max_h={p['max_wait_hours']}"
                  f" arrivals={p['arrivals']}")
    print(f"site JSON in {site}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
