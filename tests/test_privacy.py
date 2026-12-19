"""Ship names that are never shown (D-032). The real list is private; tests use made-up ones."""

import json
from datetime import date

import pytest

from mw import privacy
from mw.privacy import NAME_NOT_SHOWN, excluded_prefixes, is_excluded, shown_name
from mw.run import run_day
from pipeline.build import build_from_noaa
from tests.conftest import FIXTURES, ROOT
from tests.test_detectors_real import DAYS, _split_day


def test_prefix_matches_whole_first_words_any_case():
    p = excluded_prefixes("zz, Ab Cd ,")
    assert p == ("ZZ", "AB CD")
    assert is_excluded("ZZ ALPHA", p) and is_excluded("zz  alpha", p) and is_excluded("ZZ", p)
    assert is_excluded("AB CD SEVEN", p)
    assert not is_excluded("ZZTOP", p)  # a longer first word is another name
    assert not is_excluded("ALPHA ZZ", p)
    assert not is_excluded(None, p)
    assert shown_name("ZZ ALPHA", p) == NAME_NOT_SHOWN and shown_name("ALPHA", p) == "ALPHA"


def test_empty_list_hides_nothing():
    assert excluded_prefixes("") == ()
    assert shown_name("ANY SHIP", ()) == "ANY SHIP"


def test_environment_wins_over_dotenv(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("SOME_API_KEY=secret\nMW_EXCLUDED_VESSEL_PREFIXES=QQ,RR\n", encoding="utf-8")
    monkeypatch.setattr(privacy, "DOTENV", env)
    monkeypatch.delenv(privacy.VAR, raising=False)
    assert excluded_prefixes() == ("QQ", "RR")  # read from .env when the variable is unset
    monkeypatch.setenv(privacy.VAR, "")
    assert excluded_prefixes() == ()  # set, even empty: the environment wins


@pytest.fixture(scope="module")
def hidden_backtest(tmp_path_factory, cfg, ports):
    """The real Houston NOAA slice, run with a made-up prefix that matches HMM NABI."""
    root = tmp_path_factory.mktemp("hidden")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv(privacy.VAR, "HMM")
        for d in DAYS:
            _split_day(FIXTURES / "noaa_houston_2026-06-27_30.csv", d, root / f"{d}.csv")
            build_from_noaa(d, root / f"{d}.csv", root / "processed", cfg, ports, ["hou"])
        briefs = {
            d: run_day(
                d,
                root / "processed",
                root / "site",
                cfg,
                {"hou": ports["hou"]},
                data_mode="historical replay: NOAA MarineCadastre AIS",
                alerts=None,
            )
            for d in DAYS
        }
    return root, briefs


def test_hidden_ship_keeps_its_numbers_but_not_its_name(hidden_backtest):
    root, briefs = hidden_backtest
    day = briefs[date(2026, 6, 30)]
    text = (root / "site" / "latest.json").read_text()
    assert "HMM" not in text
    inc = [i for i in day["incidents"] if i["name"] == NAME_NOT_SHOWN]
    assert inc, "the hidden ship is still in the brief, under the neutral name"
    assert inc[0]["sentence"].startswith(NAME_NOT_SHOWN + " has waited")
    assert "MMSI" not in inc[0]["sentence"]  # no fallback that would identify it
    assert 40 <= inc[0]["signals"][0]["evidence"]["hours_waited"] <= 72  # same numbers
    queue = day["ports"][0]["at_anchor"]
    assert NAME_NOT_SHOWN in [r["name"] for r in queue]


def test_counts_do_not_change_when_a_name_is_hidden(hidden_backtest, tmp_path, cfg, ports):
    _, hidden = hidden_backtest
    for d in DAYS:
        _split_day(FIXTURES / "noaa_houston_2026-06-27_30.csv", d, tmp_path / f"{d}.csv")
        build_from_noaa(d, tmp_path / f"{d}.csv", tmp_path / "processed", cfg, ports, ["hou"])
    plain = {
        d: run_day(
            d,
            tmp_path / "processed",
            tmp_path / "site",
            cfg,
            {"hou": ports["hou"]},
            data_mode="historical replay: NOAA MarineCadastre AIS",
            alerts=None,
        )
        for d in DAYS
    }
    for d in DAYS:
        assert hidden[d]["summary"] == plain[d]["summary"]
        for a, b in zip(hidden[d]["ports"], plain[d]["ports"], strict=True):
            assert {k: v for k, v in a.items() if k != "at_anchor"} == {
                k: v for k, v in b.items() if k != "at_anchor"
            }


def test_committed_sample_data_has_no_mmsi_fallback_sentence():
    """A hidden ship must read as the neutral name, never as its MMSI number."""
    latest = json.loads((ROOT / "site" / "sample-data" / "latest.json").read_text())
    assert not [i for i in latest["incidents"] if i["sentence"].startswith("MMSI ")]
