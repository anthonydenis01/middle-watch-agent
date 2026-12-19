"""AWS Lambda entry point for the daily job.

1. Pull from S3 what the run needs into /tmp (raw hours of the day, a few days of tables,
   the grading history, previous briefs).
2. Run exactly the same code as locally: build the day, run the detectors, write the brief,
   grade.
3. Push new tables and site JSON back to S3, email the brief.
Any exception propagates, so Lambda marks the run as failed and the alarm fires.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from mw import logs

log = logging.getLogger("mw.lambda")
TMP = Path("/tmp/mw")  # noqa: S108 - Lambda's only writable path


def _s3():
    import boto3

    return boto3.client("s3")


def _download_prefix(s3, bucket: str, prefix: str, dest: Path) -> int:
    n = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            target = dest / obj["Key"][len(prefix):].lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, obj["Key"], str(target))
            n += 1
    return n


def _upload_dir(s3, src: Path, bucket: str, prefix: str, content_type: str | None = None,
                cache: str | None = None) -> int:
    n = 0
    for p in src.rglob("*"):
        if p.is_file():
            extra: dict[str, str] = {}
            if content_type:
                extra["ContentType"] = content_type
            if cache:
                extra["CacheControl"] = cache
            s3.upload_file(str(p), bucket, f"{prefix}{p.relative_to(src).as_posix()}",
                           ExtraArgs=extra or None)
            n += 1
    return n


def handler(event: dict[str, Any] | None = None, context: Any = None) -> dict[str, Any]:
    logs.setup()
    from detectors.nws import fetch_alerts
    from mw.config import load_config
    from mw.geo import load_ports
    from mw.run import run_day
    from pipeline.build import build_from_collector

    event = event or {}
    day = date.fromisoformat(event["day"]) if event.get("day") else \
        (datetime.now(UTC) - timedelta(days=1)).date()
    data_bucket, site_bucket = os.environ["MW_DATA_BUCKET"], os.environ["MW_SITE_BUCKET"]
    s3 = _s3()
    cfg = load_config()
    ports = load_ports(cfg)
    raw, processed, site = TMP / "raw", TMP / "processed", TMP / "site"

    got = _download_prefix(s3, data_bucket, f"raw/{day:%Y/%m/%d}/", raw / day.isoformat())
    for d in [day - timedelta(days=i) for i in range(1, int(cfg.t("anchor_queue.lookback_days",
                                                                       3)) + 1)]:
        for table in ("positions", "statics"):
            _download_prefix(s3, data_bucket, f"processed/{table}/day={d}/",
                             processed / table / f"day={d}")
    for small in ("statics/", "predictions/", "arrivals/", "checks/", "vessels.json"):
        _download_prefix(s3, data_bucket, f"processed/{small}", processed / small)
    _download_prefix(s3, site_bucket, "data/briefs/", site / "briefs")
    log.info("downloaded", extra={"fields": {"day": str(day), "raw_files": got}})

    counts = build_from_collector(day, raw, processed, cfg, ports)
    alerts = fetch_alerts(cfg, ports)
    brief = run_day(day, processed, site, cfg, ports, data_mode="live", alerts=alerts)
    log.info("brief", extra={"fields": {"day": str(day), "headline": brief["headline"],
                                        "incidents": brief["summary"]["incidents_total"],
                                        **counts}})

    _upload_dir(s3, processed, data_bucket, "processed/")
    _upload_dir(s3, site, site_bucket, "data/", "application/json", "max-age=300")
    _email(brief)
    return {"day": str(day), "headline": brief["headline"]}


def _email(brief: dict[str, Any]) -> None:
    sender, to = os.environ.get("MW_EMAIL_FROM"), os.environ.get("MW_EMAIL_TO")
    if not sender or not to:
        return
    import boto3

    lines = [brief["headline"], "", f"Data as of {brief.get('data_as_of')}", ""]
    lines += [f"- {i['sentence']}" for i in brief["incidents"][:10]]
    lines += ["", os.environ.get("MW_SITE_URL", ""), "", brief["credit"]]
    boto3.client("ses").send_email(
        Source=sender, Destination={"ToAddresses": [to]},
        Message={"Subject": {"Data": f"MiddleWatch {brief['day']}: {brief['headline']}"},
                 "Body": {"Text": {"Data": "\n".join(lines)}}})
