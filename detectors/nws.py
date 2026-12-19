"""Fetch active NWS alerts for the port areas.

api.weather.gov rules (checked 26/10/2026): no key, a User-Agent that identifies us,
unpublished rate limit, so on 429/5xx we wait ~5 s and retry a few times. Open data.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from mw.config import Config
from mw.geo import Port


def _get(client: httpx.Client, url: str, retries: int, wait: float) -> dict[str, Any] | None:
    for attempt in range(retries + 1):
        try:
            r = client.get(url)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code == 200:
            return r.json()
        if r is not None and r.status_code == 404:
            return None
        if attempt < retries:
            time.sleep(wait * (attempt + 1))
    return None


def fetch_alerts(cfg: Config, ports: dict[str, Port]) -> list[dict[str, Any]]:
    src = cfg.sources["nws"]
    headers = {"User-Agent": src["user_agent"], "Accept": "application/geo+json"}
    areas = sorted({a for p in ports.values() for a in p.nws_areas})
    out: dict[str, dict[str, Any]] = {}
    zone_cache: dict[str, dict | None] = {}
    with httpx.Client(base_url=src["base_url"], headers=headers, timeout=20) as c:
        data = _get(c, f"/alerts/active?area={','.join(areas)}", src["max_retries"],
                    src["retry_after_seconds"]) or {}
        for feat in data.get("features", []):
            if feat.get("geometry") is None:
                feat["geometry"] = _zones_geometry(c, feat, zone_cache, src)
            if feat.get("geometry") is None:
                continue
            fid = feat.get("id") or feat.get("properties", {}).get("id")
            out[str(fid)] = feat
    # Keep only alerts that touch a watch box: the rest of the coast is not our business.
    from mw.geo import geometry_from_geojson

    keep = []
    for feat in out.values():
        g = geometry_from_geojson(feat["geometry"])
        if g is not None and any(g.intersects(p.watch_polygon) for p in ports.values()):
            keep.append(feat)
    return keep


def _zones_geometry(c: httpx.Client, feat: dict[str, Any], cache: dict[str, dict | None],
                    src: dict[str, Any]) -> dict[str, Any] | None:
    from shapely.geometry import mapping
    from shapely.ops import unary_union

    from mw.geo import geometry_from_geojson

    shapes = []
    for url in feat.get("properties", {}).get("affectedZones", [])[:20]:
        if url not in cache:
            z = _get(c, url, src["max_retries"], src["retry_after_seconds"])
            cache[url] = (z or {}).get("geometry")
        g = geometry_from_geojson(cache[url])
        if g is not None:
            shapes.append(g)
    if not shapes:
        return None
    return dict(mapping(unary_union(shapes)))
