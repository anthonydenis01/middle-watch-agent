"""Evaluation machinery on constructed inputs (NOT real observations): the prediction log,
the hindsight guard, baselines, the threshold sweep and coverage. Real ETA data does not
exist yet (NOAA history has none), so these pin down the logic until it does."""

import json
from datetime import UTC, date, datetime, timedelta

from eval import predictions
from eval.grade import grade, write_day_list
from eval.sweep import confusion, sweep
from mw.records import Position, Static

ETA = datetime(2026, 10, 20, 0, tzinfo=UTC)


def st(mmsi, ts, eta=ETA):
    return Static(mmsi, ts, None, None, 70, "USLAX", eta, None, 300, "test")


def row(mmsi, slip=None, queue=None):
    return {"mmsi": mmsi, "name": None, "port": "lalb", "destination": "USLAX",
            "dest_port": "lalb", "eta_now": "2026-10-20T00:00:00+00:00",
            "eta_now_broadcast_at": "x", "eta_previous": None, "slip_hours": slip,
            "dest_queue_vessels": None, "dest_queue_median_h": queue}


def build(tmp_path, cfg):
    """Ship 1: late 30 h, called (TP). Ship 2: late 20 h, never called (FN).
    Ship 3: 2 h late, called (FP). Ship 4: no ETA at all (ungradeable).
    Ship 5: late 26 h; the only call comes from the arrival day itself, after the arrival,
    so the hindsight guard must ignore it (FN, not TP)."""
    statics = [st(1, datetime(2026, 10, 18, 5, tzinfo=UTC)),
               st(2, datetime(2026, 10, 17, 19, tzinfo=UTC)),
               st(3, datetime(2026, 10, 17, 1, tzinfo=UTC)),
               st(5, datetime(2026, 10, 17, 1, tzinfo=UTC),
                  eta=datetime(2026, 10, 19, 0, tzinfo=UTC))]
    write_day_list(tmp_path, "arrivals", date(2026, 10, 20), [
        {"mmsi": 1, "port": "lalb", "arrived_at": "2026-10-21T06:00:00+00:00"},
        {"mmsi": 2, "port": "lalb", "arrived_at": "2026-10-20T20:00:00+00:00"},
        {"mmsi": 3, "port": "lalb", "arrived_at": "2026-10-20T02:00:00+00:00"},
        {"mmsi": 4, "port": "sav", "arrived_at": "2026-10-20T02:00:00+00:00"},
        {"mmsi": 5, "port": "lalb", "arrived_at": "2026-10-20T02:00:00+00:00"}])
    made = datetime(2026, 10, 21, 11, tzinfo=UTC)
    predictions.write_once(tmp_path, date(2026, 10, 17), [row(3, slip=10, queue=20)], cfg, made)
    predictions.write_once(tmp_path, date(2026, 10, 18), [row(1, slip=30, queue=2)], cfg, made)
    predictions.write_once(tmp_path, date(2026, 10, 20), [row(5, slip=40)], cfg, made)
    return grade(tmp_path, statics, cfg, datetime(2026, 10, 26, tzinfo=UTC))


def test_primary_counts_and_hindsight_guard(tmp_path, cfg):
    r = build(tmp_path, cfg)
    assert r["counts"] == {"tp": 1, "fp": 1, "fn": 2, "tn": 0}
    assert r["precision"] == 0.5 and r["recall"] == 0.333
    ship5 = next(c for c in r["cases"] if c["mmsi"] == 5)
    assert ship5["late"] and ship5["outcome"] == "fn"   # the after-arrival call was ignored
    assert r["enough_data"] is False                     # 4 graded < 10


def test_baselines(tmp_path, cfg):
    p = build(tmp_path, cfg)["predictors"]
    assert p["never_late"]["recall"] == 0.0 and p["never_late"]["precision"] is None
    assert p["always_late"]["precision"] == 0.75         # = base rate: 3 of 4 graded were late
    assert (p["queue_at_destination"]["tp"], p["queue_at_destination"]["fp"]) == (0, 1)


def test_coverage(tmp_path, cfg):
    cov = build(tmp_path, cfg)["coverage"]
    assert (cov["arrivals_seen"], cov["gradeable"], cov["share_gradeable"]) == (5, 4, 0.8)
    assert cov["ungradeable_reasons"] == {"never broadcast an ETA while we watched": 1}
    assert cov["by_port"]["sav"]["share_gradeable"] == 0.0


def test_prediction_log_is_write_once(tmp_path, cfg):
    d, t = date(2026, 10, 18), datetime(2026, 10, 19, 11, tzinfo=UTC)
    assert predictions.write_once(tmp_path, d, [row(1, slip=30)], cfg, t) == "written"
    assert predictions.write_once(tmp_path, d, [row(1, slip=30)], cfg, t) == "unchanged"
    later = t + timedelta(days=3)
    assert predictions.write_once(tmp_path, d, [row(1, slip=99)], cfg, later) == "kept_original"
    files = sorted(p.name for p in (tmp_path / "predictions").iterdir())
    assert len(files) == 2 and any(".rerun-" in f for f in files)
    logged = predictions.load_all(tmp_path)
    assert len(logged) == 1 and logged[0]["rows"][0]["slip_hours"] == 30
    assert logged[0]["input_cutoff"] == "2026-10-19T00:00:00+00:00"


def test_confusion_rates():
    c = confusion([(True, True), (True, False), (False, True), (False, False)])
    assert (c["precision"], c["recall"], c["f1"]) == (0.5, 0.5, 0.5)
    assert confusion([])["precision"] is None


def test_sweep_tunes_on_early_reports_on_late():
    # 20 days, one arrival per day. Ships with a slip of 8 h or more are late.
    cases = []
    for i in range(20):
        slip = [2, 5, 8, 12][i % 4]
        cases.append({"arrived_at": f"2026-10-{i + 1:02d}T12:00:00+00:00",
                      "late": slip >= 8, "max_slip": float(slip)})
    r = sweep(cases, [1, 4, 6, 9, 12], 0.6, min_cases=5)
    assert r["split_day"] == "2026-10-13" and (r["tune_cases"], r["test_cases"]) == (12, 8)
    assert r["chosen_threshold_hours"] == 6               # 6 separates 5 from 8 perfectly
    assert r["test_at_chosen"]["precision"] == 1.0 and r["test_at_chosen"]["recall"] == 1.0
    small = sweep(cases[:4], [6], 0.6, min_cases=5)
    assert small["chosen_threshold_hours"] is None and "not enough" in small["note"]


def test_arrival_needs_dwell(cfg, ports):
    from detectors import arrival

    t0 = datetime(2026, 10, 26, 8, tzinfo=UTC)

    def p(minutes, lat, lon):
        return (Position(9, t0 + timedelta(minutes=minutes), lat, lon, 10.0, 0, None, 0, "t"),
                "lalb")

    # Constructed: clips the harbor corner for 5 minutes on the way out to sea.
    clip = [p(0, 33.72, -118.20), p(10, 33.735, -118.20), p(15, 33.72, -118.19),
            p(90, 33.65, -118.20)]
    # Constructed: enters and stays.
    stay = [p(0, 33.72, -118.20), p(10, 33.735, -118.20), p(70, 33.75, -118.21),
            p(130, 33.76, -118.21)]
    assert arrival.detect(t0.date(), {9: clip}, ports, cfg) == []
    assert len(arrival.detect(t0.date(), {9: stay}, ports, cfg)) == 1


def test_accuracy_json_shape(tmp_path, cfg):
    r = build(tmp_path, cfg)
    json.dumps(r)  # serialisable for the site
    assert {"predictors", "sweep", "coverage", "ground_truth_checks", "base_rate_late"} <= set(r)
