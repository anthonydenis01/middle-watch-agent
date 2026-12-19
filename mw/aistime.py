"""AIS time quirks.

The AIS ETA field is month, day, hour, minute. No year, and 0 / 24 / 60 mean "not
available". We pick the year that puts the ETA closest to when it was broadcast,
then reject anything absurdly far away.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_FRACTION = re.compile(r"\.(\d+)")


def resolve_eta(month: int | None, day: int | None, hour: int | None, minute: int | None,
                observed: datetime, max_horizon_days: int = 60) -> datetime | None:
    if not month or not day or month > 12 or day > 31:
        return None
    if hour is None or hour >= 24:
        hour = 0
    if minute is None or minute >= 60:
        minute = 0
    best: datetime | None = None
    for year in (observed.year - 1, observed.year, observed.year + 1):
        try:
            cand = datetime(year, month, day, hour, minute, tzinfo=UTC)
        except ValueError:
            continue
        if best is None or abs(cand - observed) < abs(best - observed):
            best = cand
    if best is None:
        return None
    # An ETA a little in the past is normal (ship arrived, crew did not update).
    if best < observed - timedelta(days=7) or best > observed + timedelta(days=max_horizon_days):
        return None
    return best


def parse_ts(value: str) -> datetime:
    """Parse the timestamp formats our two sources use, always returning UTC.

    aisstream: "2026-10-26 23:51:02.123456789 +0000 UTC"
    NOAA:      "2026-06-28 00:00:01" or "2026-06-28T00:00:01"
    our files: ISO 8601 with offset
    """
    v = value.strip()
    if v.endswith(" UTC"):
        v = v[:-4]
    if " +0000" in v:
        v = v.replace(" +0000", "+00:00")
    m = _FRACTION.search(v)
    if m:  # Python accepts at most 6 fractional digits, aisstream sends 9
        v = v[: m.start()] + "." + m.group(1)[:6] + v[m.end():]
    v = v.replace(" ", "T", 1)
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)
