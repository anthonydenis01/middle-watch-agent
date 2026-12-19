"""Run the collector.

    python -m collector                    # until Ctrl+C, files in data/raw/
    python -m collector --minutes 10       # a 10-minute sample
    python -m collector --s3-bucket NAME   # production: closed hours go to S3

The API key comes from the environment (AISSTREAM_API_KEY), or from a local .env file.
It is never printed or logged.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from mw.config import DATA_DIR, ROOT, load_config
from mw.geo import load_ports

from .health import Health
from .sink import HourlyFileSink, compress_leftovers
from .stream import run


def load_dotenv(path: Path) -> None:
    """Tiny .env reader so we need no extra dependency. Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def s3_publishers(bucket: str, site_bucket: str | None):
    import boto3  # only needed in production

    s3 = boto3.client("s3")

    def upload_hour(path: Path) -> None:
        day, hour = path.parent.name, path.name.split(".")[0]
        key = f"raw/{day.replace('-', '/')}/{hour}.jsonl.gz"
        s3.upload_file(str(path), bucket, key)
        logging.getLogger("collector").info("uploaded s3://%s/%s", bucket, key)

    def upload_health(path: Path) -> None:
        if site_bucket:
            s3.upload_file(str(path), site_bucket, "health.json",
                           ExtraArgs={"ContentType": "application/json",
                                      "CacheControl": "max-age=30"})

    return upload_hour, upload_health


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="collector")
    ap.add_argument("--minutes", type=float, default=0, help="stop after N minutes (0 = run)")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "raw")
    ap.add_argument("--s3-bucket", default=os.environ.get("MW_RAW_BUCKET"))
    ap.add_argument("--site-bucket", default=os.environ.get("MW_SITE_BUCKET"))
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv(ROOT / ".env")
    key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not key:
        print("AISSTREAM_API_KEY is not set. Put it in .env (see .env.example).",
              file=sys.stderr)
        return 2

    cfg = load_config()
    ports = load_ports(cfg)
    upload_hour = upload_health = None
    if args.s3_bucket:
        upload_hour, upload_health = s3_publishers(args.s3_bucket, args.site_bucket)
    for leftover in compress_leftovers(args.out):
        if upload_hour:
            upload_hour(leftover)
    sink = HourlyFileSink(args.out, on_closed=upload_hour)
    health = Health(path=args.out.parent / "health.json", publish=upload_health)

    async def _main() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):  # SIGTERM = ECS / Spot stopping us
            loop.add_signal_handler(sig, stop.set)
        if args.minutes:
            loop.call_later(args.minutes * 60, stop.set)
        await run(key, cfg, ports, sink, health, stop=stop)

    asyncio.run(_main())
    print(f"done: {sink.lines_written} messages written under {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
