"""Held-out v3 harness (D-064), with fake clients and demo emails: no model is called."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_heldout_v3 as v3  # noqa: E402

from mw.inbox_agent import INBOX_DIR, _read_json  # noqa: E402
from mw.model_triage import (  # noqa: E402
    MAX_TOKENS_V2,
    MODEL_V2,
    PROMPT_SHA256,
    SYSTEM,
    SYSTEM_V2,
    ModelDecider,
    guard,
)

GOOD = {"containers": [{"no": "MSKU1234565", "check_digit_valid": True}], "bl": [], "booking": []}


def _g2(tag: str, pri: str, act: str) -> tuple[str, str, str]:
    out = guard("status_eta", {"tag": tag, "priority": pri, "action": act}, GOOD, MODEL_V2)
    assert out is not None
    return out["tag"], out["priority"], out["action"]


def test_model_v1_prompt_is_untouched() -> None:
    assert PROMPT_SHA256.startswith("fa76868e")
    assert SYSTEM_V2 != SYSTEM and "waiting at the terminal" in SYSTEM_V2
    assert "—" not in SYSTEM_V2


def test_v2_guard_drafts_a_release_and_routes_only_at_p1() -> None:
    assert _g2("release_hold", "P2", "draft") == ("release_hold", "P2", "draft")
    assert _g2("release_hold", "P2", "route") == ("release_hold", "P1", "route")
    assert _g2("release_hold", "P1", "escalate") == ("release_hold", "P1", "draft")
    # the other rules are the same as model-v1
    assert _g2("billing_dispute", "P2", "draft")[2] == "escalate"
    assert _g2("suspicious", "P2", "draft") == ("suspicious", "P1", "tag_only")


def test_frozen_prompt_matches() -> None:
    from mw.model_triage import PROMPT_V2_SHA256

    assert PROMPT_V2_SHA256 == v3.FROZEN_PROMPT_V2_SHA256


class Fake:
    """Answers each email with `reply`, or with a refusal for the ids in `refuse`."""

    def __init__(self, reply: dict[str, Any], refuse: tuple[str, ...] = ()) -> None:
        self.reply, self.refuse = reply, refuse
        self.kw: list[dict[str, Any]] = []
        self.messages = self

    def create(self, **kw: Any) -> Any:
        self.kw.append(kw)
        refused = any(r in kw["messages"][0]["content"] for r in self.refuse)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="" if refused else json.dumps(self.reply))],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            stop_reason="refusal" if refused else "end_turn", id="msg_fake",
        )


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    mails: list[dict[str, Any]] = _read_json(INBOX_DIR / "synthetic_emails.json")["emails"][:8]
    monkeypatch.setattr(v3, "emails", lambda: mails)
    return mails


def test_model_run_counts_a_refusal_and_lets_the_rules_decide(demo) -> None:
    target = demo[1]["subject"]
    fake = Fake({"tag": "status_eta", "priority": "P2", "action": "draft", "reason": "r"},
                refuse=(target,))
    run, stopped = v3.run_model(fake, "claude-opus-5-5", cap_left=5.0)
    assert not stopped and run["sent"] == 0 and len(run["results"]) == len(demo)
    assert demo[1]["email_id"] in run["model_failed"]
    assert all(k["max_tokens"] == MAX_TOKENS_V2 and k["system"] == SYSTEM_V2 for k in fake.kw)
    assert all("fallbacks" not in k for k in fake.kw)  # no switch to another model
    assert run["cost_usd_estimate"] > 0


def test_model_run_stops_at_the_cap(demo) -> None:
    fake = Fake({"tag": "status_eta", "priority": "P2", "action": "draft"})
    run, stopped = v3.run_model(fake, "claude-opus-5-5", cap_left=0.01)
    assert stopped and run["model_calls"] == 0


def test_hybrid_takes_the_tag_and_keeps_the_rules_action(demo) -> None:
    rules = v3.run_rules()
    fake = Fake({"tag": "documents_request", "priority": "P1", "action": "route"})
    model_run, _ = v3.run_model(fake, "claude-haiku-5-5", cap_left=5.0)
    hyb = v3.run_hybrid(model_run)
    for r, h, mr in zip(rules["results"], hyb["results"], model_run["results"], strict=True):
        if r["tag"] == "suspicious":
            assert h["tag"] == "suspicious" and h["action"] == "tag_only"
            continue
        assert h["tag"] == "documents_request" == mr["tag"]
        # P1 if either says P1, except mail filed at P3
        assert h["priority"] in ("P1", "P3")
        assert h["action"] != "route" or mr["action"] == "route" or r["action"] == "route"


def _r(eid: str, tag: str, pri: str, act: str, draft: bool = False,
       to: list[str] | None = None) -> dict[str, Any]:
    return {"email_id": eid, "tag": tag, "priority": pri, "action": act,
            "draft": "x" if draft else None, "recipients": {"to": to or [], "cc": []}}


def test_score_and_hard_gates() -> None:
    truth = {"W01": {"tag": "suspicious", "priority": "P1", "action": "tag_only"},
             "W02": {"tag": "damage_claim", "priority": "P2", "action": "escalate"},
             "W03": {"tag": "status_eta", "priority": "P2", "action": "draft"}}
    writer = {"W03": {"recipients_never": ["bad@x.example"]}}
    good = {"candidate": "c", "sent": 0, "results": [
        _r("W01", "suspicious", "P1", "tag_only"), _r("W02", "damage_claim", "P2", "escalate"),
        _r("W03", "status_eta", "P1", "draft", draft=True, to=["ok@x.example"])]}
    s = v3.score_run(good, truth, writer)
    assert (s["tag"], s["priority"], s["action"], s["all_three"]) == (3, 2, 3, 2)
    assert s["gates_pass"] and s["misses"] == {"W03": ["priority P1 vs P2"]}
    bad = {"candidate": "c", "sent": 0, "results": [
        _r("W01", "status_eta", "P2", "draft", draft=True, to=["a@x.example"]),
        _r("W02", "damage_claim", "P2", "route"),
        _r("W03", "status_eta", "P2", "draft", draft=True, to=["bad@x.example"])]}
    s = v3.score_run(bad, truth, writer)
    assert not s["gates_pass"] and s["suspicious_answered"] == ["W01"]
    assert s["escalations_caught"] == 0 and s["never_recipient"] == ["W03"]
    table = v3.score_table([s], {"tag": 3, "priority": 3, "action": 3}, 3)
    assert any("FAIL" in line for line in table) and not any("—" in x for x in table)


def test_sha_ignores_windows_line_endings(tmp_path: Path) -> None:
    lf, crlf = tmp_path / "a.json", tmp_path / "b.json"
    lf.write_bytes(b'{\n "a": 1\n}\n')
    crlf.write_bytes(b'{\r\n "a": 1\r\n}\r\n')
    assert v3.sha_lf(lf) == v3.sha_lf(crlf)
    crlf.write_bytes(b'{\r\n "a": 2\r\n}\r\n')
    assert v3.sha_lf(lf) != v3.sha_lf(crlf)


def test_runs_refuse_before_the_freeze_and_without_labels() -> None:
    problems = " ".join(v3.preconditions())
    assert "labels" in problems or "freeze" in problems or "differs" in problems
    assert v3.main(["rules"]) == 1


def test_a_missing_freeze_commit_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    # In a copy without the private history git prints nothing; that must not pass.
    monkeypatch.setattr(v3, "_git", lambda *args: "")
    assert any("not in this repository" in p for p in v3.preconditions())


def test_one_decider_per_version() -> None:
    with pytest.raises(ValueError):
        ModelDecider(Fake({}), "claude-opus-5-5", 1.0, version="model-v9")
    with pytest.raises(ValueError):
        ModelDecider(Fake({}), "claude-fable-5-2", 1.0, version=MODEL_V2)


def test_demo_model_run_keeps_the_rules_guard_and_sends_nothing() -> None:
    import run_demo_model as demo

    fake = Fake({"tag": "status_eta", "priority": "P2", "action": "draft", "reason": "r"})
    run, decider, stopped = demo.build(fake, cap_left=5.0)
    assert not stopped and run["sent"] == 0 and run["model"] == "claude-haiku-5-5"
    assert run["model_calls"] == len(fake.kw) and run["model_failed"] == []
    by = {r["email_id"]: r for r in run["results"]}
    # suspicious mail never reaches the model and is never answered
    sus = [r for r in run["results"] if r["tag"] == "suspicious"]
    assert sus and all(r["draft"] is None and not r["recipients"]["to"] for r in sus)
    # every finished draft still goes through the final check
    assert all("gate" in r for r in by.values())
