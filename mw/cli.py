"""Command line entry points.

    python -m mw.cli build   --day 2026-10-26                 # collector files -> tables
    python -m mw.cli run     --day 2026-10-26 [--weather]     # tables -> brief + grade
    python -m mw.cli daily   --day 2026-10-26                 # both, plus live NWS alerts
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from mw.config import DATA_DIR, load_config
from mw.geo import load_ports


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mw")
    ap.add_argument("command", choices=["build", "run", "daily"])
    ap.add_argument("--day", type=date.fromisoformat,
                    default=(datetime.now(UTC) - timedelta(days=1)).date())
    ap.add_argument("--data", type=Path, default=DATA_DIR)
    ap.add_argument("--weather", action="store_true", help="fetch live NWS alerts")
    ap.add_argument("--mode", default="live")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    cfg = load_config()
    ports = load_ports(cfg)
    processed, site = args.data / "processed", args.data / "site"
    if args.command in ("build", "daily"):
        from pipeline.build import build_from_collector

        counts = build_from_collector(args.day, args.data / "raw", processed, cfg, ports)
        print(json.dumps({"built": args.day.isoformat(), **counts}))
    if args.command in ("run", "daily"):
        from detectors.nws import fetch_alerts
        from mw.run import run_day

        alerts = fetch_alerts(cfg, ports) if (args.weather or args.command == "daily") else None
        brief = run_day(args.day, processed, site, cfg, ports, data_mode=args.mode,
                        alerts=alerts)
        print(brief["headline"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
