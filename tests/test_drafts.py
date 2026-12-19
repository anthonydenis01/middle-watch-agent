"""Template drafts (step I2b part 3, D-044): only facts the lookups returned, never sent."""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from mw.inbox_agent import build_run

ROOT = Path(__file__).resolve().parent.parent
MONTHS = {"June": 6, "July": 7}


@pytest.fixture(scope="module")
def run():
    return build_run()


@pytest.fixture(scope="module")
def emails():
    data = json.loads((ROOT / "inbox" / "synthetic_emails.json").read_text(encoding="utf-8"))
    return {e["email_id"]: e for e in data["emails"]}


def _drafted(run):
    return [r for r in run["results"] if r["draft"]]


def test_a_draft_exactly_where_a_person_may_answer(run):
    for r in run["results"]:
        assert (r["draft"] is not None) == (r["action"] in ("draft", "ask_for_id")), r["email_id"]
    # rules-v3: routed, escalated and suspicious emails get no draft; a release question
    # is drafted (D-058).
    assert len(_drafted(run)) == 18


def test_every_amount_in_a_draft_was_returned_by_a_lookup(run):
    seen = 0
    for r in _drafted(run):
        allowed = set()
        for look in r["lookups"]:
            for key in ("total_usd",):
                if key in look:
                    allowed.add(Decimal(look[key]))
            for b in look.get("breakdown", []):
                allowed |= {Decimal(b["rate_usd"]), Decimal(b["amount_usd"])}
        for amount in re.findall(r"\$([\d,]+\.\d\d)", r["draft"]["body"]):
            assert Decimal(amount.replace(",", "")) in allowed, (r["email_id"], amount)
            seen += 1
    assert seen >= 2  # E11's total and rate


def test_every_date_and_time_in_a_draft_comes_from_a_lookup_or_the_email(run, emails):
    for r in _drafted(run):
        body = r["draft"]["body"]
        facts = json.dumps(r["lookups"])
        email = emails[r["email_id"]]
        for mon, day in re.findall(r"\b(June|July) (\d{1,2})\b", body):
            iso = f"2026-{MONTHS[mon]:02d}-{int(day):02d}"
            assert iso in facts or day in email["body"], (r["email_id"], mon, day)


def test_drafts_give_dates_not_clock_times(run):
    # Anthony, 08/12/2026: straight to the point, no times.
    for r in _drafted(run):
        assert not re.search(r"\b\d\d:\d\d\b", r["draft"]["body"]), r["email_id"]


def test_greeting_uses_the_first_name_or_the_team(run):
    hello = {r["email_id"]: r["draft"]["body"].split("\n")[0] for r in _drafted(run)}
    assert hello["E30"] == "Good day Ana Lucia,"  # 15:45, after noon; two given names kept
    assert hello["E01"] == "Good morning Tomasz,"  # 07:42
    assert hello["E02"] == "Good morning Ana Lucia,"  # two given names kept
    # E03 comes from the trucker but the reply goes to the customer: greet the customer's team.
    assert hello["E03"] == "Good morning Pinecrest Tile Imports team,"
    assert not any(h.startswith("Hello") for h in hello.values())


def test_no_berth_date_is_given_while_at_anchor(run):
    # AIS shows the ship waiting; nothing in our data says when it will berth.
    for r in _drafted(run):
        for line in r["draft"]["body"].split("\n"):
            if "at anchor" in line:
                assert "berth on" not in line and "should berth" not in line


def test_no_draft_names_an_address_it_must_never_write_to(run):
    for r in _drafted(run):
        for addr in r["recipients"]["never"]:
            assert addr not in r["draft"]["body"]


def test_bad_check_digit_asks_and_does_not_guess(run):
    d = next(r for r in run["results"] if r["email_id"] == "E01")["draft"]
    assert "does not pass the check digit" in d["body"]
    assert "WRNU3653244" not in d["body"]  # the valid number nearby would be a guess
    assert not re.search(r"\b(June|July) \d{1,2}\b", d["body"])  # no status, no date


def test_spanish_email_gets_a_spanish_reply():
    # E19 is routed under rules-v2, so a Spanish status question is built from it here.
    from mw.inbox_agent import Directory, triage

    def load(name):
        return json.loads((ROOT / "inbox" / name).read_text(encoding="utf-8"))

    e19 = next(e for e in load("synthetic_emails.json")["emails"] if e["email_id"] == "E19")
    email = {
        **e19,
        "subject": "Contenedor JPDU4839529",
        "body": (
            "Buenos días,\n¿En qué estado está el contenedor JPDU4839529?\nGracias,\nRosa Elena"
        ),
    }
    ships = {s["container_no"]: s for s in load("shipments.json")["shipments"]}
    r = triage(
        email,
        Directory(load("directory.json")),
        ships,
        load("vessel_positions.json"),
        load("tariffs.json"),
    )
    d = r["draft"]
    assert r["action"] == "draft"
    assert d["language"] == "es" and "JPDU4839529" in d["body"]
    assert d["body"].startswith("Buenos días Rosa Elena,")
    assert d["body"].endswith("Departamento de importación\nHalyard & Finch")
    # The fact sentences have no Spanish template yet: marked for the reviewer to translate.
    assert "[TO DO: traducir" in d["body"] and any("Spanish" in t for t in d["todo"])


def test_no_promise_of_a_delivery_or_berth_date(run):
    banned = re.compile(r"will (be )?(deliver|berth|arrive)\w* on|confirmed for|guarantee", re.I)
    for r in _drafted(run):
        assert not banned.search(r["draft"]["body"]), r["email_id"]


def test_unfilled_parts_are_marked_and_listed(run):
    for r in _drafted(run):
        d = r["draft"]
        if "[TO DO" in d["body"]:
            assert d["todo"], r["email_id"]
    attach = [r for r in _drafted(run) if r["tag"] == "documents_request"]
    assert attach and all(any("Attach" in t for t in r["draft"]["todo"]) for r in attach)


def test_money_answers_say_the_carrier_is_separate(run):
    for r in _drafted(run):
        if "$" in r["draft"]["body"] or "terminal free time" in r["draft"]["body"]:
            assert "carrier's own free time and demurrage are separate" in r["draft"]["body"]


def test_drafts_are_deterministic(run):
    # Building twice gives the same drafts: no clock, no randomness.
    again = build_run()
    assert [r["draft"] for r in again["results"]] == [r["draft"] for r in run["results"]]


def test_vessel_dates_are_the_emails_local_day_not_utc():
    # 02:00 UTC on June 30 is 22:00 ET on June 29: the draft must say June 29.
    from mw.drafts import _vessel_sentence
    from mw.vessels import vessel_status

    pos = {"zone": "anchorage", "sog": 0.1, "nav_status": 1, "lat": 32.0, "lon": -80.8}
    snap = {
        "stopped_below_kn": 0.5,
        "vessels": [
            {
                "imo": "1234567",
                "vessel_name": "TEST SHIP",
                "positions": [
                    {
                        **pos,
                        "ts": "2026-06-29T20:00:00Z",
                        "zone": "approach",
                        "sog": 12.0,
                        "nav_status": 0,
                    },
                    {**pos, "ts": "2026-06-30T02:00:00Z"},
                    {**pos, "ts": "2026-06-30T03:00:00Z"},
                ],
            }
        ],
    }
    look = vessel_status(snap, "1234567", "2026-06-30T00:30:00-04:00")
    assert look["status"] == "at_anchor" and look["since_local_day"] == "2026-06-29"
    assert "on June 29 and is waiting at anchor" in _vessel_sentence(look, "sav")


def test_a_ship_leaving_after_its_call_is_not_called_approaching(run):
    # M2 finding: MAERSK KANSAS was 18.7 then 33.3 nm off Galveston, moving away, after two
    # days in the harbor. "underway in the approach" read as arriving.
    from mw.drafts import _vessel_sentence
    from mw.vessels import vessel_status

    look = next(
        x
        for r in run["results"]
        if r["email_id"] == "E19"
        for x in r["lookups"]
        if x["tool"] == "vessel_status"
    )
    assert look["outbound"] and "left the harbor" in look["text"]
    assert _vessel_sentence(look, "hou") == "MAERSK KANSAS has left Houston after its call."

    # A ship never seen in the harbor is still arriving.
    pos = {"zone": "approach", "sog": 12.0, "nav_status": 0, "lat": 29.0, "lon": -94.5}
    snap = {
        "stopped_below_kn": 0.5,
        "vessels": [
            {
                "imo": "1234567",
                "vessel_name": "TEST SHIP",
                "positions": [{**pos, "ts": "2026-06-30T12:00:00Z"}],
            }
        ],
    }
    arriving = vessel_status(snap, "1234567", "2026-06-30T08:30:00-04:00")
    assert not arriving["outbound"]
    assert _vessel_sentence(arriving, "hou") == "TEST SHIP is approaching Houston."
