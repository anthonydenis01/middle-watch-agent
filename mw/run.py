"""The daily job: tables -> detectors -> incidents -> brief -> grade -> site JSON.

Same code locally and in Lambda. Locally it reads and writes data/; in AWS the Lambda
handler (infra/lambda_handler.py) syncs S3 to /tmp first and back after.
"""

from __future__ import annotations

import json
import logging
import statistics
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from brief import model as brief_model, template
from brief.incidents import build_incidents
from detectors import (
    anchor_queue,
    arrival,
    by_mmsi_positions,
    by_mmsi_statics,
    day_bounds,
    destination_change,
    eta_slip,
    weather,
)
from detectors.destination_change import port_of_destination
from eval import groundtruth, predictions
from eval.grade import grade, write_day_list
from mw.config import Config
from mw.geo import Port
from mw.privacy import excluded_prefixes, shown_name
from pipeline import tables

log = logging.getLogger("mw.run")

CREDIT = ("Vessel data: AISStream.io. Weather: NOAA National Weather Service. "
          "Historical AIS: MarineCadastre.gov.")


def run_day(day: date, processed: Path, site: Path, cfg: Config, ports: dict[str, Port],
            *, data_mode: str, alerts: list[dict[str, Any]] | None,
            now: datetime | None = None, model_client: Any = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    start, end = day_bounds(day)
    lookback = int(cfg.t("anchor_queue.lookback_days", 3))
    window = tables.days_back(day, lookback)
    positions = tables.load_positions(processed, window)
    statics = tables.load_statics(processed, window)
    registry = tables.load_registry(processed)

    tracks_all = by_mmsi_positions(positions)
    # Only ships seen on the day itself are in today's brief.
    tracks = {m: [x for x in t if x[0].ts < end] for m, t in tracks_all.items()
              if any(start <= x[0].ts < end for x in t)}
    st_by = by_mmsi_statics(s for s in statics if s.mmsi in tracks or s.ts >= start)
    names: dict[int, str | None] = {m: (registry.get(m) or {}).get("name") for m in tracks}
    for m, sts in st_by.items():
        for s in reversed(sts):
            if s.name:
                names[m] = s.name
                break
    # D-032: some ship names are never shown. Replaced here, before any sentence, table or
    # model call uses them; counts and grades use the MMSI and do not change.
    hidden = excluded_prefixes()
    names = {m: shown_name(n, hidden) for m, n in names.items()}
    port_of: dict[int, str | None] = {}
    for m, t in tracks.items():
        port_of[m] = t[-1][1]
    for m, sts in st_by.items():
        if m not in port_of and sts and sts[-1].destination:
            port_of[m] = port_of_destination(sts[-1].destination, ports)

    anchor_signals, queue = anchor_queue.detect(day, tracks, ports, cfg)
    signals = [
        *eta_slip.detect(day, st_by, cfg, port_of),
        *anchor_signals,
        *destination_change.detect(day, st_by, ports, cfg),
        *(weather.detect(day, tracks, alerts, cfg) if alerts else []),
    ]
    arrivals = arrival.detect(day, tracks, ports, cfg)
    incidents = build_incidents(day, signals, names, cfg)

    port_names = {pid: p.short for pid, p in ports.items()}
    templates = {i.mmsi: template.sentence(i, port_names) for i in incidents}
    max_n = int(cfg.t("incidents.max_in_brief", 25))
    rewritten: dict[int, tuple[str, str]] = {}
    if cfg.model_enabled:
        rewritten = brief_model.rewrite(incidents[:max_n], templates, cfg, model_client)
    for i in incidents:
        i.sentence, i.sentence_source = rewritten.get(i.mmsi, (templates[i.mmsi], "template"))

    # Persist what the grader needs, then grade everything so far:
    # the prediction log (write-once, scores for every ship with an ETA), the arrivals
    # (ground truth), and the daily cross-checks of that ground truth.
    pred_rows = predictions.build_rows(day, st_by, port_of, queue, names, ports)
    pred_status = predictions.write_once(processed, day, pred_rows, cfg, now)
    groundtruth.write_day(processed, day,
                          groundtruth.check_day(day, tracks, arrivals, ports, cfg))
    write_day_list(processed, "arrivals", day, [
        {"mmsi": a.mmsi, "name": names.get(a.mmsi), "port": a.port, **a.evidence}
        for a in arrivals])
    grade_statics = tables.load_statics(processed, sorted(_all_days(processed)))
    accuracy = grade(processed, grade_statics, cfg, now)

    last_msg = max((p.ts for p, _ in positions if p.ts < end), default=None)
    brief = _brief_json(day, incidents[:max_n], len(incidents), queue, arrivals, tracks,
                        ports, names, data_mode, alerts, last_msg, now, cfg)
    brief["changes"] = _changes(site, day, brief)
    brief["summary"]["vessels_with_eta"] = len(pred_rows)
    brief["predictions_log"] = pred_status
    _write_site(site, day, brief, accuracy, ports)
    return brief


def _all_days(processed: Path) -> set[date]:
    out = set()
    for p in (processed / "statics").glob("day=*"):
        out.add(date.fromisoformat(p.name.split("=", 1)[1]))
    return out


def _brief_json(day: date, incidents: list, total_incidents: int, queue: dict, arrivals: list,
                tracks: dict, ports: dict[str, Port], names: dict, data_mode: str,
                alerts: list | None, last_msg: datetime | None, now: datetime,
                cfg: Config) -> dict[str, Any]:
    start, end = day_bounds(day)
    slipping = sum(1 for i in incidents if any(s.kind == "eta_slip" for s in i.signals))
    port_rows = []
    for pid, p in ports.items():
        q = queue.get(pid, {})
        at_anchor = []
        for i in incidents:
            for s in i.signals:
                if s.kind == "anchor_queue" and s.port == pid:
                    at_anchor.append({"mmsi": i.mmsi, "name": i.name, "lat": s.evidence["lat"],
                                      "lon": s.evidence["lon"],
                                      "hours_waited": s.evidence["hours_waited"]})
        seen = [m for m, t in tracks.items() if any(x[1] == pid and start <= x[0].ts < end
                                                    for x in t)]
        in_port = [m for m in seen if any(ports[pid].in_harbor(x[0].lat, x[0].lon)
                                          for x in tracks[m][-1:])]
        port_rows.append({
            "id": pid, "name": p.name, "short": p.short,
            "vessels_seen": len(seen),
            "in_port_at_last_report": len(in_port),
            "arrivals": sum(1 for a in arrivals if a.port == pid),
            **q,
            "at_anchor": sorted(at_anchor, key=lambda x: -x["hours_waited"]),
            "anchorage": [list(map(list, poly.exterior.coords)) for poly in
                          getattr(p.anchorage, "geoms", [p.anchorage])],
            "harbor": [list(map(list, poly.exterior.coords)) for poly in
                       getattr(p.harbor, "geoms", [p.harbor])],
            "watch": p.watch,
        })
    busiest = max(port_rows, key=lambda r: (r.get("vessels_waited") or 0), default=None)
    has_eta = not data_mode.startswith("historical")
    headline = (f"{slipping} vessel{'s' if slipping != 1 else ''} slipping" if has_eta
                else "ETA slips n/a in NOAA history")
    if busiest and busiest.get("vessels_waited"):
        headline += (f", {busiest['short']} queue {busiest['vessels_waited']} ships, "
                     f"{busiest['median_wait_hours']:.0f} h median wait")
    waits = [r["median_wait_hours"] for r in port_rows if r.get("median_wait_hours")]
    return {
        "day": day.isoformat(),
        "generated_at": now.isoformat(),
        "data_as_of": last_msg.isoformat() if last_msg else None,
        "data_mode": data_mode,
        "headline": headline,
        "summary": {
            "vessels_slipping": slipping if has_eta else None,
            "incidents_total": total_incidents,
            "vessels_tracked": len(tracks),
            "arrivals": len(arrivals),
            "median_of_port_median_waits_hours": round(statistics.median(waits), 1)
            if waits else None,
        },
        "weather": {"checked": alerts is not None,
                    "alerts_active": len(alerts) if alerts is not None else None,
                    "note": None if alerts is not None else
                    "NWS alerts are only checked live; historical days have no weather check."},
        "ports": port_rows,
        "incidents": [i.to_dict() for i in incidents],
        "arrivals": [{"mmsi": a.mmsi, "name": names.get(a.mmsi), "port": a.port,
                      "arrived_at": a.evidence["arrived_at"]} for a in arrivals],
        "model": {"enabled": cfg.model_enabled, "model_id": cfg.model.get("model_id"),
                  "sentences_by_model": sum(1 for i in incidents
                                            if i.sentence_source != "template")},
        "credit": CREDIT,
    }


def _changes(site: Path, day: date, brief: dict[str, Any]) -> dict[str, Any]:
    prev_path = site / "briefs" / f"{(day - timedelta(days=1)).isoformat()}.json"
    if not prev_path.exists():
        return {"previous_day": None, "note": "first day on record, nothing to compare"}
    prev = json.loads(prev_path.read_text())
    prev_ports = {p["id"]: p for p in prev.get("ports", [])}
    prev_mmsi = {i["mmsi"] for i in prev.get("incidents", [])}
    now_mmsi = {i["mmsi"] for i in brief["incidents"]}
    ports = []
    for p in brief["ports"]:
        q = prev_ports.get(p["id"], {})
        queue_delta = (p.get("vessels_waited") or 0) - (q.get("vessels_waited") or 0)
        ports.append({"id": p["id"], "queue_delta": queue_delta,
                      "median_wait_delta_hours": _delta(p.get("median_wait_hours"),
                                                        q.get("median_wait_hours"))})
    return {"previous_day": prev["day"], "ports": ports,
            "new_incidents": sorted(now_mmsi - prev_mmsi),
            "continuing_incidents": sorted(now_mmsi & prev_mmsi),
            "resolved_incidents": sorted(prev_mmsi - now_mmsi)}


def _delta(a: float | None, b: float | None) -> float | None:
    return round(a - b, 1) if a is not None and b is not None else None


def _write_site(site: Path, day: date, brief: dict[str, Any], accuracy: dict[str, Any],
                ports: dict[str, Port]) -> None:
    (site / "briefs").mkdir(parents=True, exist_ok=True)
    (site / "briefs" / f"{day.isoformat()}.json").write_text(json.dumps(brief, indent=1))
    latest = site / "latest.json"
    cur = json.loads(latest.read_text()).get("day") if latest.exists() else None
    if cur is None or cur <= day.isoformat():
        latest.write_text(json.dumps(brief, indent=1))
    # Port trends: one row per day per port, rebuilt from every stored brief.
    trend: dict[str, list[dict[str, Any]]] = {pid: [] for pid in ports}
    days = []
    for p in sorted((site / "briefs").glob("*.json")):
        b = json.loads(p.read_text())
        days.append(b["day"])
        for row in b["ports"]:
            trend.setdefault(row["id"], []).append({
                "day": b["day"], "vessels_waited": row.get("vessels_waited"),
                "median_wait_hours": row.get("median_wait_hours"),
                "max_wait_hours": row.get("max_wait_hours"), "arrivals": row.get("arrivals"),
                "data_mode": b.get("data_mode")})
    (site / "ports.json").write_text(json.dumps({
        "generated_at": brief["generated_at"], "days": days,
        "ports": [{"id": pid, "name": p.name, "short": p.short, "trend": trend.get(pid, [])}
                  for pid, p in ports.items()]}, indent=1))
    (site / "accuracy.json").write_text(json.dumps(accuracy, indent=1))
    (site / "index.json").write_text(json.dumps({"days": days, "latest": max(days)}, indent=1))
