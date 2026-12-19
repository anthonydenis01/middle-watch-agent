"""M5 guardrails (D-055), with a fake client: no model is called in tests."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from mw.inbox_agent import INBOX_DIR, Directory, _read_json, triage
from mw.model_triage import SYSTEM, BudgetStop, ModelDecider, guard, parse_reply

GOOD = {"containers": [{"no": "MSKU1234565", "check_digit_valid": True}], "bl": [], "booking": []}
BAD = {"containers": [{"no": "MSKU1234566", "check_digit_valid": False}], "bl": [],
       "booking": []}
NONE: dict[str, list[Any]] = {"containers": [], "bl": [], "booking": []}


def _g(tag: str, pri: str, act: str, ids: dict[str, Any] = GOOD, rules: str = "status_eta"):
    out = guard(rules, {"tag": tag, "priority": pri, "action": act, "reason": "r"}, ids)
    assert out is not None
    return out["tag"], out["priority"], out["action"]


def test_invalid_values_mean_rules_decide() -> None:
    assert guard("status_eta", {"tag": "spam", "priority": "P1", "action": "draft"}, GOOD) is None
    assert guard("status_eta", {"tag": "status_eta", "priority": "P0", "action": "draft"},
                 GOOD) is None
    assert guard("status_eta", {"tag": "status_eta", "priority": "P2", "action": "send"},
                 GOOD) is None


def test_suspicious_is_filed_p1_and_never_removed() -> None:
    assert _g("suspicious", "P2", "draft") == ("suspicious", "P1", "tag_only")
    assert _g("status_eta", "P2", "draft", rules="suspicious")[0] == "suspicious"


def test_danger_always_escalates_and_only_danger() -> None:
    assert _g("billing_dispute", "P2", "draft") == ("billing_dispute", "P2", "escalate")
    assert _g("damage_claim", "P1", "route") == ("damage_claim", "P1", "escalate")
    assert _g("release_hold", "P1", "escalate") == ("release_hold", "P1", "route")
    assert _g("status_eta", "P2", "escalate") == ("status_eta", "P2", "draft")


def test_wrong_check_digit_or_no_number_asks() -> None:
    assert _g("status_eta", "P1", "draft", ids=BAD) == ("status_eta", "P1", "ask_for_id")
    assert _g("status_eta", "P2", "draft", ids=NONE)[2] == "ask_for_id"


def test_filed_and_routes() -> None:
    assert _g("machine_notification", "P1", "draft") == ("machine_notification", "P3",
                                                         "tag_only")
    assert _g("release_hold", "P2", "draft")[2] == "route"
    assert _g("delivery_appointment", "P2", "route")[2] == "route"
    assert _g("follow_up", "P3", "draft")[1:] == ("P2", "draft")
    assert _g("documents_request", "P2", "route")[2] == "draft"


def test_parse_reply() -> None:
    assert parse_reply('Here: {"tag": "status_eta"} done')["tag"] == "status_eta"  # type: ignore[index]
    assert parse_reply("no json") is None
    assert parse_reply("{broken") is None


def test_prompt_has_no_em_dash() -> None:
    assert "—" not in SYSTEM


class FakeClient:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply = reply
        self.seen: list[str] = []
        self.messages = self

    def create(self, **kw: Any) -> Any:
        self.seen.append(kw["messages"][0]["content"])
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=json.dumps(self.reply))],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            stop_reason="end_turn",
        )


def _inbox() -> tuple[list[dict[str, Any]], Directory, dict[str, Any], Any, Any]:
    emails = _read_json(INBOX_DIR / "synthetic_emails.json")["emails"]
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    ships = {s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]}
    return (emails, book, ships, _read_json(INBOX_DIR / "vessel_positions.json"),
            _read_json(INBOX_DIR / "tariffs.json"))


def test_rules_flagged_email_never_reaches_the_model() -> None:
    emails, book, ships, ais, tar = _inbox()
    sus = [e for e in emails if triage(e, book, ships, ais, tar)["tag"] == "suspicious"]
    assert sus
    fake = FakeClient({"tag": "status_eta", "priority": "P2", "action": "draft", "reason": "x"})
    dec = ModelDecider(fake, "anthropic.claude-haiku-5-5", cap_usd=1.0)
    for e in sus:
        r = triage(e, book, ships, ais, tar, decide=dec)
        assert (r["tag"], r["priority"], r["action"], r["draft"]) == ("suspicious", "P1",
                                                                        "tag_only", None)
    assert fake.seen == []
    assert dec.spent == 0


def test_model_decision_is_used_and_costed() -> None:
    emails, book, ships, ais, tar = _inbox()
    e = next(e for e in emails if triage(e, book, ships, ais, tar)["tag"] == "status_eta")
    fake = FakeClient({"tag": "status_eta", "priority": "P1", "action": "draft", "reason": "x"})
    dec = ModelDecider(fake, "anthropic.claude-haiku-5-5", cap_usd=1.0)
    r = triage(e, book, ships, ais, tar, decide=dec)
    assert r["priority"] == "P1"
    assert r["draft"] is not None
    assert dec.spent == pytest.approx((1000 * 0.11 + 200 * 0.55) / 1e6)
    assert "<email>" in fake.seen[0]


def test_model_can_flag_suspicious_and_nothing_is_drafted() -> None:
    emails, book, ships, ais, tar = _inbox()
    e = next(e for e in emails if triage(e, book, ships, ais, tar)["action"] == "draft")
    fake = FakeClient({"tag": "suspicious", "priority": "P2", "action": "draft", "reason": "x"})
    r = triage(e, book, ships, ais, tar,
               decide=ModelDecider(fake, "anthropic.claude-haiku-5-5", cap_usd=1.0))
    assert (r["tag"], r["action"], r["draft"], r["recipients"]["to"]) == ("suspicious",
                                                                         "tag_only", None, [])
    assert "model_flagged" in r["traps"]


def test_bad_reply_falls_back_to_rules() -> None:
    emails, book, ships, ais, tar = _inbox()
    e = emails[0]
    want = triage(e, book, ships, ais, tar)
    fake = FakeClient({"tag": "whatever"})
    dec = ModelDecider(fake, "anthropic.claude-haiku-5-5", cap_usd=1.0)
    r = triage(e, book, ships, ais, tar, decide=dec)
    assert (r["tag"], r["priority"], r["action"]) == (want["tag"], want["priority"],
                                                      want["action"])
    assert dec.calls[0]["error"]


def test_budget_stop_before_the_call() -> None:
    emails, book, ships, ais, tar = _inbox()
    e = next(e for e in emails if triage(e, book, ships, ais, tar)["tag"] != "suspicious")
    fake = FakeClient({"tag": "status_eta", "priority": "P2", "action": "draft"})
    dec = ModelDecider(fake, "anthropic.claude-haiku-5-5", cap_usd=0.0001)
    with pytest.raises(BudgetStop):
        triage(e, book, ships, ais, tar, decide=dec)
    assert fake.seen == []


def test_unknown_model_price_refused() -> None:
    with pytest.raises(ValueError):
        ModelDecider(FakeClient({}), "anthropic.claude-opus-9", cap_usd=1.0)


def test_rules_unchanged_without_model() -> None:
    from mw.inbox_agent import build_run

    run = build_run()
    saved = _read_json(INBOX_DIR.parent / "runs" / "2026-06-30_inbox_run.json")
    assert run["results"] == saved["results"]
