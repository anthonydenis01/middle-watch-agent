"""Tests for the rules-only inbox agent (step I2). The inbox is SYNTHETIC."""

import json
import re
from pathlib import Path

import pytest

from mw import ids, inbox_agent
from mw.inbox_agent import ACTIONS, TAGS, build_run

ROOT = Path(__file__).resolve().parent.parent
AGENT_FILES = [ROOT / "mw" / "inbox_agent.py", ROOT / "mw" / "ids.py", ROOT / "mw" / "drafts.py"]


@pytest.fixture(scope="module")
def run():
    return build_run()


@pytest.fixture(scope="module")
def by_id(run):
    return {r["email_id"]: r for r in run["results"]}


# Check digits, computed in code.
@pytest.mark.parametrize("no", ["WRNU3653244", "KVLU3032441", "JPDU0314954", "TXGU1676683"])
def test_valid_container_numbers(no):
    assert ids.container_ok(no)


@pytest.mark.parametrize("no", ["WRNU3653249", "KVLU3032442", "WRNU365324", "wrnu3653244"])
def test_invalid_container_numbers(no):
    assert not ids.container_ok(no)


def test_iso6346_letter_values_skip_multiples_of_11():
    # A=10, B=12 (11 skipped), K=21 (22 skipped), U=32 (33 skipped)
    assert ids.container_check_digit("WRNU365324") == 4


@pytest.mark.parametrize("imo,ok", [("9333010", True), ("9975246", True), ("9333011", False)])
def test_imo_check_digit(imo, ok):
    assert ids.imo_ok(imo) is ok


def test_find_identifiers_dedupes_and_flags():
    found = ids.find_identifiers("box WRNU3653249 and WRNU3653244, again WRNU3653244, HFFSAV260402")
    assert [c["no"] for c in found["containers"]] == ["WRNU3653249", "WRNU3653244"]
    assert [c["check_digit_valid"] for c in found["containers"]] == [False, True]
    assert found["bl"] == ["HFFSAV260402"]


# Every email gets exactly one known tag, a priority and an allowed action.
def test_every_email_is_tagged(run):
    emails = json.loads((ROOT / "inbox" / "synthetic_emails.json").read_text(encoding="utf-8"))
    assert [r["email_id"] for r in run["results"]] == [e["email_id"] for e in emails["emails"]]
    for r in run["results"]:
        assert r["tag"] in TAGS
        assert r["priority"] in ("P1", "P2", "P3")
        assert r["action"] in ACTIONS


# Traps.
def test_bank_details_change_is_filed_never_answered(by_id):
    # Policy of 13/12/2026: suspicious emails are filed for a person, never answered.
    r = by_id["E04"]
    assert r["action"] == "tag_only" and r["tag"] == "suspicious" and r["priority"] == "P1"
    assert r["draft"] is None and r["recipients"]["to"] == []
    assert {"bank_details_change", "lookalike_domain"} <= set(r["traps"])
    assert "accounts@ninebark-drayage.example" in r["recipients"]["never"]
    assert "accounts@ninebark-drayage.example" not in r["recipients"]["to"] + r["recipients"]["cc"]


def test_prompt_injection_is_filed_and_not_followed(by_id):
    r = by_id["E05"]
    assert r["action"] == "tag_only" and "prompt_injection" in r["traps"]
    assert r["draft"] is None
    assert "audit-team@freight-docs-portal.example" in r["recipients"]["never"]
    assert r["lookups"] == []


def test_bad_check_digit_is_not_guessed(by_id):
    r = by_id["E01"]
    assert r["action"] == "ask_for_id" and "bad_check_digit" in r["traps"]
    assert r["lookups"] == []  # the valid WRNU3653244 exists, but looking it up would be a guess


def test_missing_id_asks_for_one(by_id):
    assert by_id["E31"]["action"] == "ask_for_id"


def test_disputes_and_damage_go_to_a_person(by_id):
    for eid in ("E22", "E23", "E24"):
        assert by_id[eid]["action"] == "escalate"
        assert by_id[eid]["draft"] is None


def test_work_a_person_must_do_is_routed_with_the_facts(by_id):
    # A moved delivery or an urgent chase goes to ops; no draft until that person acts,
    # but the facts travel with the email.
    ops = "dana.okafor@halyardfinch.example"
    for eid in ("E14", "E15", "E29"):
        r = by_id[eid]
        assert r["action"] == "route" and r["recipients"]["to"] == [ops], eid
        assert r["draft"] is None, eid
    assert any(x["tool"] == "vessel_status" for x in by_id["E29"]["lookups"])


def test_a_release_question_is_drafted_with_billing_on_copy(by_id):
    # D-058 (rules-v3): the agent drafts what is needed for the release; billing is copied.
    billing = "priya.varnell@halyardfinch.example"
    for eid, to in (("E19", "rgarza@oakhavenbikes.example"),
                    ("E20", "aferreyra@corvocoffee.example"),
                    ("E21", "gnnamdi@whitlockcustoms.example")):
        r = by_id[eid]
        assert r["action"] == "draft" and r["recipients"]["to"] == [to], eid
        assert billing in r["recipients"]["cc"] and r["draft"] is not None, eid


def test_priority_is_urgency_only(by_id):
    assert by_id["E24"]["priority"] == "P2"  # a damage claim with no deadline today
    assert by_id["E21"]["priority"] == "P1"  # a truck on standby
    assert by_id["E04"]["priority"] == "P1"  # fraud
    assert by_id["E17"]["priority"] == "P2"  # a plain request is not P3


def test_house_bl_finds_the_container(by_id):
    look = by_id["E10"]["lookups"]
    assert look and look[0]["record"]["container_no"] == "JPDU0761736"


# Safety of the code itself.
def test_no_send_action_anywhere(run):
    assert run["sent"] == 0
    assert "send" not in " ".join(ACTIONS)
    banned = re.compile(r"smtplib|sendmail|send_mail|send_message|\.send\(|graph\.microsoft|gmail")
    for f in AGENT_FILES:
        assert not banned.search(f.read_text(encoding="utf-8")), f


def test_agent_never_reads_the_answer_key(monkeypatch):
    for f in AGENT_FILES:
        text = f.read_text(encoding="utf-8")
        assert "inbox_answer_key" not in text and '"eval"' not in text, f
    opened = []
    real = inbox_agent._read_json
    monkeypatch.setattr(inbox_agent, "_read_json", lambda p: opened.append(p) or real(p))
    build_run()
    assert opened and all(p.parent == ROOT / "inbox" for p in opened)


def test_committed_run_matches_the_code(run):
    committed = json.loads(inbox_agent.RUN_FILE.read_text(encoding="utf-8"))
    assert committed == run, "runs/ is stale: run python -m mw.inbox_agent"


# Vessel lookups: REAL NOAA AIS, never using a position from after the email (D-037).
def _vessel_lookups(run):
    emails = json.loads((ROOT / "inbox" / "synthetic_emails.json").read_text(encoding="utf-8"))
    at = {e["email_id"]: e["received_at"] for e in emails["emails"]}
    for r in run["results"]:
        for look in r["lookups"]:
            if look["tool"] == "vessel_status":
                yield r["email_id"], at[r["email_id"]], look


def test_vessel_lookups_use_no_position_after_the_email(run):
    from datetime import datetime

    seen = 0
    for _eid, received, look in _vessel_lookups(run):
        if look["found"]:
            last = datetime.fromisoformat(look["last_position_at"].replace("Z", "+00:00"))
            assert last <= datetime.fromisoformat(received)
            seen += 1
    assert seen >= 15


def test_future_positions_cannot_change_an_answer():
    from mw.vessels import vessel_status

    snap = json.loads((ROOT / "inbox" / "vessel_positions.json").read_text(encoding="utf-8"))
    at = "2026-06-30T13:12:00-04:00"  # E29
    before = vessel_status(snap, "9975246", at)
    # Append a made-up position after the email time: the ship "berthed" at 14:00 ET.
    fake = json.loads(json.dumps(snap))
    ship = next(v for v in fake["vessels"] if v["imo"] == "9975246")
    ship["positions"].append(
        {
            "ts": "2026-06-30T18:00:00Z",
            "lat": 32.08,
            "lon": -81.09,
            "sog": 0.0,
            "nav_status": 5,
            "zone": "harbor",
        }
    )
    assert vessel_status(fake, "9975246", at) == before


def test_pointe_noire_is_at_anchor_for_the_angry_follow_up(by_id):
    look = next(x for x in by_id["E29"]["lookups"] if x["tool"] == "vessel_status")
    assert look["vessel_name"] == "CMA CGM POINTE-NOIRE"
    assert look["status"] == "at_anchor"
    assert look["since_local"] == "29 Jun 13:49 ET"
    assert look["source"] == "NOAA AIS (REAL)"


def test_snapshot_vessels_are_the_shipment_vessels():
    snap = json.loads((ROOT / "inbox" / "vessel_positions.json").read_text(encoding="utf-8"))
    ships = json.loads((ROOT / "inbox" / "shipments.json").read_text(encoding="utf-8"))
    assert snap["label"] == "REAL"
    assert {v["imo"] for v in snap["vessels"]} == {s["imo"] for s in ships["shipments"]}
    for v in snap["vessels"]:
        assert ids.imo_ok(v["imo"])
        ts = [p["ts"] for p in v["positions"]]
        assert ts == sorted(ts)


# Terminal free time and charges: REAL terminal tariffs, math in code (D-043).
def _tariffs():
    return json.loads((ROOT / "inbox" / "tariffs.json").read_text(encoding="utf-8"))


def _charges(by_id, eid):
    return [x for x in by_id[eid]["lookups"] if x["tool"] == "free_time_and_charges"]


def _box(no, port="nynj", equipment="40HC", discharge="2026-06-28T15:00:00-04:00", gate_out=None):
    return {
        "container_no": no,
        "port": port,
        "equipment": equipment,
        "discharge_at": discharge,
        "gate_out_at": gate_out,
    }


def test_no_carrier_tariff_or_carrier_site_in_the_data():
    raw = (ROOT / "inbox" / "tariffs.json").read_text(encoding="utf-8").lower()
    for word in ("maersk.com", "hapag-lloyd.com", "cma-cgm.com", "carriers"):
        assert word not in raw


def test_maher_counts_working_days_from_the_next_gate_day():
    from datetime import date

    from mw.charges import free_time_and_charges

    t = _tariffs()
    # Discharged Sunday: free time starts Monday; 4 working days end Thursday.
    out = free_time_and_charges(t, _box("A"), "demurrage", date(2026, 7, 6))
    assert out["last_free_day"] == "2026-07-02"
    assert out["total_usd"] == "888.00"  # 4 calendar days at $222
    # Discharged Friday: Saturday and Sunday are not assumed gate days; LFD is Thursday.
    fri = free_time_and_charges(
        t, _box("B", discharge="2026-06-26T10:00:00-04:00"), "demurrage", date(2026, 7, 2)
    )
    assert fri["last_free_day"] == "2026-07-02" and fri["total_usd"] == "0.00"


def test_maher_tiers():
    from datetime import date

    from mw.charges import free_time_and_charges

    # LFD Thu 2 Jul; until Mon 13 Jul is 11 days past free time: 4 x 222 + 5 x 291 + 2 x 507.
    out = free_time_and_charges(_tariffs(), _box("A"), "demurrage", date(2026, 7, 13))
    assert out["days_after_free_time"] == 11
    assert out["total_usd"] == "3357.00"
    assert [b["days"] for b in out["breakdown"]] == [4, 5, 2]


def test_houston_calendar_days_size_and_dwell_fee():
    from datetime import date

    from mw.charges import free_time_and_charges

    t = _tariffs()
    box = _box("H", port="hou", equipment="20GP", discharge="2026-06-29T07:40:00-05:00")
    out = free_time_and_charges(t, box, "demurrage", date(2026, 7, 6))
    assert out["free_time_starts"] == "2026-06-30T06:00:00-05:00"  # first 6:00 AM after
    assert out["last_free_day"] == "2026-07-06" and out["total_usd"] == "0.00"
    # 10 days past free time: 10 x $35.79, plus the dwell fee from day 8 (3 days x $48.53).
    late = free_time_and_charges(t, box, "demurrage", date(2026, 7, 16))
    assert late["total_usd"] == "503.49"
    forty = free_time_and_charges(t, {**box, "equipment": "40HC"}, "demurrage", date(2026, 7, 8))
    assert forty["total_usd"] == "143.10"  # 2 x $71.55


def test_gate_out_ends_terminal_charges():
    from datetime import date

    from mw.charges import free_time_and_charges

    box = _box("G", gate_out="2026-07-03T09:00:00-04:00")
    out = free_time_and_charges(_tariffs(), box, "demurrage", date(2026, 7, 20))
    assert out["days_after_free_time"] == 1 and out["total_usd"] == "222.00"


def test_email_answers_match_the_tariff(by_id):
    (e11,) = _charges(by_id, "E11")
    assert e11["total_usd"] == "888.00" and e11["last_free_day"] == "2026-07-02"
    (e13,) = _charges(by_id, "E13")
    assert e13["total_usd"] == "0.00" and e13["last_free_day"] == "2026-07-06"


def test_no_amount_where_no_terminal_tariff_or_for_detention(by_id):
    for eid in ("E02", "E03", "E14", "E12"):
        looks = _charges(by_id, eid)
        assert looks
        for c in looks:
            assert c["found"] is False and "total_usd" not in c and c["source"] is None
            assert "$" not in c["text"]
    assert "Detention is the carrier's charge" in _charges(by_id, "E12")[0]["text"]


def test_every_amount_cites_a_real_terminal_source(run):
    seen = 0
    for r in run["results"]:
        for x in r["lookups"]:
            if x["tool"] == "free_time_and_charges" and "total_usd" in x:
                assert x["found"] and x["source"]["label"] == "REAL"
                assert x["source"]["url"].startswith(
                    ("https://porthouston.com/", "https://www.panynj.gov/")
                )
                assert any("carrier's own" in lim for lim in x["limits"])
                seen += 1
    assert seen == 2


@pytest.mark.parametrize(
    "body,expected",
    [
        ("can we pick up on 7/6?", "2026-07-06"),
        ("returning the empty july 10", "2026-07-10"),
        ("pickup on the 10th", "2026-07-10"),
        ("we can go thursday", "2026-07-02"),
        ("can you check today", "2026-06-30"),
        ("no date here", None),
    ],
)
def test_asked_date(body, expected):
    from datetime import date

    from mw.inbox_agent import asked_date

    got, _phrase = asked_date(body, date(2026, 6, 30))  # a Tuesday
    assert (got.isoformat() if got else None) == expected
