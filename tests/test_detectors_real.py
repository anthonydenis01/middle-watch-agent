"""Detectors on a small recorded slice of real NOAA AIS (see fixtures/README.md)."""

import json
from datetime import date

import pytest

from mw.run import run_day
from pipeline.build import build_from_noaa
from tests.conftest import FIXTURES

DAYS = [date(2026, 6, d) for d in (27, 28, 29, 30)]


@pytest.fixture(scope="module")
def backtest(tmp_path_factory, cfg, ports):
    root = tmp_path_factory.mktemp("bt")
    for d in DAYS:  # the fixture spans 4 days; build_from_noaa keeps only rows of day d
        _split_day(FIXTURES / "noaa_houston_2026-06-27_30.csv", d, root / f"{d}.csv")
        build_from_noaa(d, root / f"{d}.csv", root / "processed", cfg, ports, ["hou"])
    briefs = {d: run_day(d, root / "processed", root / "site", cfg, {"hou": ports["hou"]},
                         data_mode="historical replay: NOAA MarineCadastre AIS", alerts=None)
              for d in DAYS}
    return root, briefs


def _split_day(src, d, dest):
    lines = src.read_text().splitlines()
    dest.write_text("\n".join([lines[0]] + [x for x in lines[1:]
                                             if x.split(",")[1].startswith(d.isoformat())]))


def test_anchor_wait_hmm_nabi(backtest):
    _, briefs = backtest
    inc = [i for i in briefs[date(2026, 6, 30)]["incidents"] if i["name"] == "HMM NABI"]
    assert inc, "HMM NABI should be in the Houston anchor queue on 30 June"
    ev = inc[0]["signals"][0]["evidence"]
    assert inc[0]["primary"] == "anchor_queue"
    assert 40 <= ev["hours_waited"] <= 72
    assert ev["wait_started_before_data"] is False


def test_arrivals_detected_once(backtest):
    root, briefs = backtest
    names = [a["name"] for a in briefs[date(2026, 6, 30)]["arrivals"]]
    assert "UBC SALERNO" in names
    all_arrivals = [a["mmsi"] for d in DAYS
                    for a in json.loads((root / "processed" / "arrivals" /
                                         f"day={d}.json").read_text())]
    assert len(all_arrivals) == len(set(all_arrivals)), "one arrival per ship per call"


def test_site_json_written(backtest):
    root, _ = backtest
    latest = json.loads((root / "site" / "latest.json").read_text())
    assert latest["day"] == "2026-06-30"
    assert latest["data_mode"].startswith("historical")
    assert latest["summary"]["vessels_slipping"] is None  # NOAA has no ETA, never fake it
    ports_json = json.loads((root / "site" / "ports.json").read_text())
    assert len(ports_json["ports"][0]["trend"]) == 4
    assert "previous_day" in latest["changes"]


def test_ground_truth_checks_on_real_data(backtest):
    root, _ = backtest
    g = json.loads((root / "site" / "accuracy.json").read_text())["ground_truth_checks"]
    assert g["days"] == 4
    agree = g["anchor_agreement"]
    assert agree["of_reports"] > 100 and 0 <= agree["share"] <= 1
    assert g["arrival_confirmation"]["of_arrivals"] >= 1
    assert g["arrival_confirmation"]["berthed_within_12h"] == 1.0
