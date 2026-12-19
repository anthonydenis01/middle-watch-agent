"""Destination change: the broadcast destination changed to a different port.

"USLAX", "US LAX" and "LOS ANGELES" are the same place, so we compare normalised forms
and port ids, not raw strings. A change only fires when the port actually differs.
"""

from __future__ import annotations

import re
from datetime import date

from mw.config import Config
from mw.geo import Port
from mw.records import Signal, Static

from . import day_bounds

_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


def normalize(dest: str | None) -> str:
    if not dest:
        return ""
    return _NON_ALNUM.sub("", dest.upper())


def port_of_destination(dest: str | None, ports: dict[str, Port]) -> str | None:
    """Best effort: match a watched port by UN/LOCODE or alias. AIS destinations are free
    text ("USLAX>CNSHA", "LONG BEACH CA"). For "A>B" forms the part after ">" is the
    destination."""
    if not dest:
        return None
    text = dest.upper()
    if ">" in text:
        text = text.split(">")[-1]
    compact = normalize(text)
    for pid, p in ports.items():
        for code in p.unlocodes:
            if code in compact:
                return pid
        for alias in p.aliases:
            a = normalize(alias)
            # Short aliases ("LA", "NY") only count as the whole destination, otherwise
            # "LA SPEZIA" would become Los Angeles.
            if (len(a) >= 5 and a in compact) or compact == a:
                return pid
    return None


def detect(day: date, statics_by_mmsi: dict[int, list[Static]], ports: dict[str, Port],
           cfg: Config) -> list[Signal]:
    start, end = day_bounds(day)
    out: list[Signal] = []
    for mmsi, sts in statics_by_mmsi.items():
        dests = [s for s in sts if s.destination and s.ts < end]
        today = [s for s in dests if s.ts >= start]
        if not today:
            continue
        earlier = [s for s in dests if s.ts < start]
        before = earlier[-1] if earlier else today[0]
        now = today[-1]
        if normalize(before.destination) == normalize(now.destination):
            continue
        p_from = port_of_destination(before.destination, ports)
        p_to = port_of_destination(now.destination, ports)
        if p_from == p_to and p_from is not None:
            continue  # same port written differently
        if p_from is None and p_to is None:
            continue  # neither end is a port we watch: out of scope
        moved_away = p_from is not None and p_to != p_from
        out.append(Signal(
            kind="destination_change", mmsi=mmsi, port=p_from or p_to,
            magnitude=1.0 if moved_away else 0.5,
            evidence={
                "destination_previous": before.destination,
                "destination_previous_broadcast_at": before.ts.isoformat(),
                "destination_now": now.destination,
                "destination_now_broadcast_at": now.ts.isoformat(),
                "port_previous": p_from, "port_now": p_to,
            },
            observed_at=now.ts,
        ))
    return out
