"""Where was a vessel at a given moment? Answered from the REAL AIS snapshot, pure code.

No hindsight (D-037): only positions at or before the asked time are used. A position
received after the email cannot change the answer for that email.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

STALE_AFTER = timedelta(hours=3)


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(UTC)


def _local(iso: str, like: datetime) -> str:
    """A UTC time shown in the same UTC offset as the email, e.g. '29 Jun 13:49'."""
    off = like.utcoffset() or timedelta(0)
    label = "ET" if off == timedelta(hours=-4) else f"UTC{like.strftime('%z')}"
    return (_t(iso) + off).strftime("%d %b %H:%M ") + label


def _local_day(iso: str, like: datetime) -> str:
    """The calendar date of a UTC time in the email's own offset, e.g. '2026-06-29'."""
    off = like.utcoffset() or timedelta(0)
    return (_t(iso) + off).date().isoformat()


def _state(p: dict[str, Any], stopped_below: float) -> str:
    """at_berth, at_anchor, moving_in_harbor or underway, for one position report."""
    stopped = (p["sog"] is not None and p["sog"] < stopped_below) or p["nav_status"] in (1, 5)
    if p["zone"] == "harbor":
        return "at_berth" if stopped else "moving_in_harbor"
    if p["zone"] == "anchorage" and stopped:
        return "at_anchor"
    return "underway"


STATE_TEXT = {
    "at_berth": "at berth in the harbor",
    "at_anchor": "at anchor, waiting outside the harbor",
    "moving_in_harbor": "moving inside the harbor",
    "underway": "underway in the port approach",
}


def vessel_status(snapshot: dict[str, Any], imo: str, at: str) -> dict[str, Any]:
    """Status of the vessel with this IMO as known at time `at` (ISO 8601 with offset)."""
    asked_local = datetime.fromisoformat(at)
    asked = asked_local.astimezone(UTC)
    vessel = next((v for v in snapshot["vessels"] if v["imo"] == imo), None)
    base = {
        "tool": "vessel_status",
        "imo": imo,
        "asked_at": asked.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "NOAA AIS (REAL)",
    }
    if vessel is None:
        return {**base, "found": False, "status": "no_ais", "text": "No AIS record."}
    known = [p for p in vessel["positions"] if _t(p["ts"]) <= asked]
    if not known:
        return {
            **base,
            "found": False,
            "vessel_name": vessel["vessel_name"],
            "status": "not_seen_yet",
            "text": f"{vessel['vessel_name']}: no AIS position in the port area yet.",
        }
    stopped_below = snapshot["stopped_below_kn"]
    last = known[-1]
    state = _state(last, stopped_below)
    # Walk back while the state is the same: that is when it started.
    since = last
    for p in reversed(known):
        if _state(p, stopped_below) != state:
            break
        since = p
    # If the state already held at our first report, it began before our data: "at least".
    since_is_lower_bound = since is known[0]
    in_harbor = [p for p in known if p["zone"] == "harbor"]
    # Seen inside the harbor earlier and outside it now: the ship is leaving after its call.
    outbound = state == "underway" and bool(in_harbor) and last["zone"] != "harbor"
    age = asked - _t(last["ts"])
    result = {
        **base,
        "found": True,
        "vessel_name": vessel["vessel_name"],
        "status": state,
        "since": since["ts"],
        "since_local": _local(since["ts"], asked_local),
        "since_local_day": _local_day(since["ts"], asked_local),
        "since_is_lower_bound": since_is_lower_bound,
        "last_position_at": last["ts"],
        "last_position_local": _local(last["ts"], asked_local),
        # First report inside the harbor we have. If the very first report we have is
        # already inside, the ship came in before our data starts: we do not know when.
        "first_in_harbor": in_harbor[0]["ts"]
        if in_harbor and known[0]["zone"] != "harbor"
        else None,
        "first_in_harbor_local": _local(in_harbor[0]["ts"], asked_local)
        if in_harbor and known[0]["zone"] != "harbor"
        else None,
        "first_in_harbor_local_day": _local_day(in_harbor[0]["ts"], asked_local)
        if in_harbor and known[0]["zone"] != "harbor"
        else None,
        "outbound": outbound,
        "lat": last["lat"],
        "lon": last["lon"],
        "sog_kn": last["sog"],
    }
    if age > STALE_AFTER:
        hours = round(age.total_seconds() / 3600, 1)
        result["status"] = "left_or_silent"
        result["text"] = (
            f"{vessel['vessel_name']}: last AIS position in the port area at "
            f"{result['last_position_local']}, {hours} h before this email "
            f"({STATE_TEXT[state]}); nothing newer, so it has most likely left the port."
        )
    elif outbound:
        result["text"] = (
            f"{vessel['vessel_name']}: left the harbor at {result['since_local']} after its "
            f"call, heading out (last AIS position {result['last_position_local']})."
        )
    else:
        result["text"] = (
            f"{vessel['vessel_name']}: {STATE_TEXT[state]} since "
            f"{'at least ' if since_is_lower_bound else ''}{result['since_local']} "
            f"(last AIS position {result['last_position_local']})."
        )
    return result
