"""Port polygons and the geometry questions the detectors ask."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from .config import Config


@dataclass(frozen=True)
class Port:
    id: str
    name: str
    short: str
    watch: dict[str, float]
    anchorage: BaseGeometry
    harbor: BaseGeometry
    aliases: tuple[str, ...]
    unlocodes: tuple[str, ...]
    nws_areas: tuple[str, ...]

    def in_watch(self, lat: float, lon: float) -> bool:
        w = self.watch
        return w["lat_min"] <= lat <= w["lat_max"] and w["lon_min"] <= lon <= w["lon_max"]

    def in_anchorage(self, lat: float, lon: float) -> bool:
        return self.anchorage.covers(Point(lon, lat))

    def in_harbor(self, lat: float, lon: float) -> bool:
        return self.harbor.covers(Point(lon, lat))

    @property
    def watch_polygon(self) -> Polygon:
        w = self.watch
        return Polygon([(w["lon_min"], w["lat_min"]), (w["lon_max"], w["lat_min"]),
                        (w["lon_max"], w["lat_max"]), (w["lon_min"], w["lat_max"])])


def _rings(rings: list[list[list[float]]]) -> BaseGeometry:
    return unary_union([Polygon(r) for r in rings])


def load_ports(cfg: Config) -> dict[str, Port]:
    out: dict[str, Port] = {}
    for pid, p in cfg.ports.items():
        out[pid] = Port(
            id=pid,
            name=p["name"],
            short=p.get("short", p["name"]),
            watch=p["watch"],
            anchorage=_rings(p["anchorage"]),
            harbor=_rings(p["port"]),
            aliases=tuple(a.upper() for a in p.get("destination_aliases", [])),
            unlocodes=tuple(p.get("unlocodes", [])),
            nws_areas=tuple(p.get("nws_areas", [])),
        )
    return out


def port_for_position(ports: dict[str, Port], lat: float, lon: float) -> str | None:
    for pid, port in ports.items():
        if port.in_watch(lat, lon):
            return pid
    return None


def projected_track(lat: float, lon: float, sog_kn: float, cog_deg: float,
                    hours: float) -> LineString:
    """Straight line from the ship along its course for `hours` at its current speed.

    Flat-earth approximation, fine at the tens-of-miles scale we care about.
    """
    dist_nm = max(sog_kn, 0.0) * hours
    dlat = dist_nm / 60.0 * math.cos(math.radians(cog_deg))
    coslat = max(math.cos(math.radians(lat)), 1e-6)
    dlon = dist_nm / 60.0 * math.sin(math.radians(cog_deg)) / coslat
    return LineString([(lon, lat), (lon + dlon, lat + dlat)])


def geometry_from_geojson(geom: dict | None) -> BaseGeometry | None:
    if not geom:
        return None
    try:
        return shape(geom)
    except (ValueError, TypeError, KeyError):
        return None
