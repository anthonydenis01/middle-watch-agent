"""Weather exposure: ship inside, or within N hours on its course of, an active NWS
marine alert.

Alerts come from api.weather.gov (see detectors/nws.py for the fetch). Many marine
alerts have no polygon of their own, only a list of forecast zones; the fetcher resolves
those zone shapes, so here every alert has a geometry or is skipped.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from mw.config import Config
from mw.geo import geometry_from_geojson, projected_track
from mw.records import Position, Signal


def detect(day: date, tracks: dict[int, list[tuple[Position, str]]],
           alerts: list[dict[str, Any]], cfg: Config) -> list[Signal]:
    hours = float(cfg.t("weather.lookahead_hours", 6))
    events = set(cfg.t("weather.events", []))
    shapes = []
    for a in alerts:
        props = a.get("properties", {})
        if events and props.get("event") not in events:
            continue
        g = geometry_from_geojson(a.get("geometry"))
        if g is not None and not g.is_empty:
            shapes.append((a, g))
    if not shapes:
        return []
    out: list[Signal] = []
    for mmsi, track in tracks.items():
        p, pid = track[-1]  # latest known position
        from shapely.geometry import Point

        here = Point(p.lon, p.lat)
        line = None
        if p.sog and p.sog > 0.5 and p.cog is not None:
            line = projected_track(p.lat, p.lon, p.sog, p.cog, hours)
        for a, g in shapes:
            inside = g.covers(here)
            ahead = (not inside) and line is not None and line.intersects(g)
            if not (inside or ahead):
                continue
            props = a.get("properties", {})
            out.append(Signal(
                kind="weather", mmsi=mmsi, port=pid,
                magnitude=1.0 if inside else 0.6,
                evidence={
                    "event": props.get("event"),
                    "headline": props.get("headline"),
                    "alert_id": props.get("id") or a.get("id"),
                    "onset": props.get("onset"), "ends": props.get("ends"),
                    "inside_alert_area": inside,
                    "lookahead_hours": None if inside else hours,
                    "position_at": p.ts.isoformat(),
                    "lat": round(p.lat, 4), "lon": round(p.lon, 4),
                    "sog_kn": p.sog, "cog_deg": p.cog,
                },
                observed_at=p.ts,
            ))
            break  # one weather signal per ship is enough
    return out
