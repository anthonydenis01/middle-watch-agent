"""The terminal demo (scripts/inbox_cli.py), with a fake Claude client: no model is called."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import inbox_cli  # noqa: E402


class _Messages:
    def __init__(self, reply: str) -> None:
        self.reply, self.calls = reply, 0

    def create(self, **_: Any) -> Any:
        self.calls += 1
        return SimpleNamespace(
            id="msg_test123", stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=1200, output_tokens=60),
            content=[SimpleNamespace(type="text", text=self.reply)],
        )


@pytest.fixture
def fake_claude(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Messages:
    reply = json.dumps({"tag": "free_time_charges", "priority": "P2", "action": "draft",
                        "reason": "asks what is owed"})
    msgs = _Messages(reply)
    mod = types.ModuleType("anthropic")
    mod.Anthropic = lambda api_key: SimpleNamespace(messages=msgs)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "anthropic", mod)
    monkeypatch.setattr(inbox_cli.rmt, "_api_key", lambda: "test-key")
    monkeypatch.setattr(inbox_cli.rmt, "LEDGER", tmp_path / "spend.json")
    return msgs


def test_rules_only_prints_draft_check_and_zero_sent(capsys: pytest.CaptureFixture[str]) -> None:
    assert inbox_cli.show("E11", use_claude=False, raw=False) == 0
    out = capsys.readouterr().out
    assert "$888.00" in out and "Final check (gate-v1)" in out and "Sent: 0" in out
    assert "live Claude API call" not in out


def test_claude_call_is_shown_and_logged(fake_claude: _Messages,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    assert inbox_cli.show("E11", use_claude=True, raw=True) == 0
    out = capsys.readouterr().out
    assert fake_claude.calls == 1
    assert "request id msg_test123" in out and "1200 tokens in" in out
    led = json.loads(inbox_cli.rmt.LEDGER.read_text(encoding="utf-8"))
    assert led["runs"][-1]["set"] == "cli" and led["runs"][-1]["email"] == "E11"
    assert led["total_usd"] > 0


def test_suspicious_email_never_reaches_claude(fake_claude: _Messages,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    assert inbox_cli.show("E04", use_claude=True, raw=False) == 0
    out = capsys.readouterr().out
    assert fake_claude.calls == 0 and "Not called" in out
    assert not inbox_cli.rmt.LEDGER.exists()


def test_unknown_email() -> None:
    assert inbox_cli.show("E99", use_claude=False, raw=False) == 1
