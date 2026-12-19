"""Show the Inbox Agent on one email, in the terminal, with or without a live Claude call.

  python scripts/inbox_cli.py --list            the 31 demo emails (SYNTHETIC)
  python scripts/inbox_cli.py E11               rules only, no model, costs nothing
  python scripts/inbox_cli.py E11 --claude      also asks Claude Haiku 5.5 on the Claude API
  python scripts/inbox_cli.py E11 --claude --raw   and prints the model's exact reply

It prints what the agent decided, the facts it looked up (with their labels), the draft, the
final check, and for --claude the request id, tokens, time and cost of the real API call.
Every call is added to runs/model_spend.json and stops before the $5.00 cap (all runs
together). Suspicious emails are never sent to the model. Nothing is ever sent to anyone:
the agent has no way to send.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_model_triage as rmt  # noqa: E402

from mw.draft_check import check_draft  # noqa: E402
from mw.inbox_agent import AGENT_VERSION, INBOX_DIR, Directory, _read_json, triage  # noqa: E402
from mw.model_triage import MODEL_V2, BudgetStop, ModelDecider  # noqa: E402

CAP = 5.00
WIDTH = 92


def _load() -> tuple[dict[str, dict[str, Any]], Directory, dict[str, Any], Any, Any]:
    emails = {e["email_id"]: e for e in _read_json(INBOX_DIR / "synthetic_emails.json")["emails"]}
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    ships = {s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]}
    return (emails, book, ships, _read_json(INBOX_DIR / "vessel_positions.json"),
            _read_json(INBOX_DIR / "tariffs.json"))


def _head(title: str) -> None:
    print(f"\n== {title} " + "=" * max(0, WIDTH - len(title) - 4))


def _wrap(text: str, indent: str = "  ", hang: str = "") -> None:
    for para in text.split("\n"):
        print(textwrap.fill(para, WIDTH, initial_indent=indent,
                            subsequent_indent=indent + hang) if para.strip() else "")


def _decision(r: dict[str, Any]) -> str:
    return f"tag {r['tag']}, {r['priority']}, action {r['action']}"


def show(email_id: str, use_claude: bool, raw: bool) -> int:
    emails, book, ships, ais, tariffs = _load()
    e = emails.get(email_id.upper())
    if e is None:
        print(f"No email {email_id}. Try --list.")
        return 1
    _head(f"{e['email_id']}  (SYNTHETIC email)")
    print(f"  From:    {e['from_name']} <{e['from_addr']}>")
    print(f"  Subject: {e['subject']}")
    print(f"  At:      {e['received_at']}")
    print()
    _wrap(e["body"].strip(), "  | ")

    rules = triage(e, book, ships, ais, tariffs)
    _head(f"Rules ({AGENT_VERSION}), no model")
    print(f"  {_decision(rules)}")

    result = rules
    if use_claude:
        key = rmt._api_key()
        if not key:
            print("\n  No ANTHROPIC_API_KEY in the environment or .env: no call made.")
            return 1
        from anthropic import Anthropic

        led = rmt._ledger()
        decider = ModelDecider(Anthropic(api_key=key), rmt.API_MODEL,
                               cap_usd=CAP - led["total_usd"], version=MODEL_V2)
        stopped = ""
        try:
            result = triage(e, book, ships, ais, tariffs, decide=decider)
        except BudgetStop as exc:
            stopped = str(exc)
        finally:
            if decider.calls and decider.calls[-1].get("called"):
                led["total_usd"] = round(led["total_usd"] + decider.spent, 6)
                led["runs"].append({
                    "when": datetime.now(UTC).isoformat(timespec="seconds"), "set": "cli",
                    "first": None, "email": e["email_id"], "model": rmt.API_MODEL, "calls": 1,
                    "cost_usd": round(decider.spent, 6), "stopped": stopped or None,
                })
                rmt.LEDGER.write_text(json.dumps(led, indent=1) + "\n", encoding="utf-8")
        _head(f"Claude ({rmt.API_MODEL}, {MODEL_V2} instructions), live Claude API call")
        call = decider.calls[-1] if decider.calls else {}
        if stopped:
            print(f"  Stopped before calling: {stopped}")
            return 1
        if not call.get("called"):
            print(f"  Not called: {call.get('note', 'no call')}. The rules decide this email.")
        else:
            print(f"  request id {call.get('request_id')}, {call.get('seconds')} s, "
                  f"{call.get('tokens_in')} tokens in, {call.get('tokens_out')} out, "
                  f"${call.get('cost_usd', 0):.5f} (ESTIMATE, list price)")
            if call.get("error"):
                print(f"  No usable answer ({call['error']}): the rules decide this email.")
            else:
                print(f"  Claude proposes: tag {call['decision']['tag']}, "
                      f"{call['decision']['priority']}, action {call['decision']['action']}")
            if raw:
                print("  Exact reply:")
                _wrap(call.get("reply", ""), "    ")
        print(f"  After the code guardrails: {_decision(result)}")
        print(f"  Spent on all model runs: ${led['total_usd']:.4f} of ${CAP:.2f} (ESTIMATE)")

    _head("Facts looked up by code")
    found = False
    for look in result["lookups"]:
        tool = look.get("tool")
        if tool == "lookup_shipment":
            rec = look.get("record")
            found = True
            print(f"  Shipment {look['key']} (SYNTHETIC): " + (
                f"{rec['customer']}, {rec['vessel_name']}, {rec['carrier']}, port {rec['port']}"
                if rec else "not found"))
        elif tool == "vessel_status":
            found = True
            print(f"  Vessel (REAL, NOAA AIS, only data before the email): {look['text']}")
        elif tool == "free_time_and_charges":
            found = True
            print(f"  Terminal charges ({'REAL tariff' if look['found'] else 'not loaded'}, "
                  f"math in code): {look['text']}")
    for c in result["identifiers"]["containers"]:
        if not c["check_digit_valid"]:
            found = True
            print(f"  {c['no']}: check digit wrong (should be {c['expected_check_digit']}), "
                  "not looked up")
    if not found:
        print("  None.")

    _head("What happens")
    rc = result["recipients"]
    if rc["to"]:
        print(f"  To: {', '.join(rc['to'])}")
    if rc["cc"]:
        print(f"  Cc: {', '.join(rc['cc'])}")
    if rc["never"]:
        print(f"  Never write to: {', '.join(rc['never'])}")
    for w in result["why"][-3:]:
        _wrap(f"- {w}", hang="  ")
    if result["draft"]:
        _head("Draft (waits for a person)")
        print(f"  Subject: {result['draft']['subject']}")
        print()
        _wrap(result["draft"]["body"])
        for t in result["draft"]["todo"]:
            print(f"  Before sending: {t}")
    gate = check_draft(e, result, book.customers, book.mailbox)
    _head("Final check (gate-v1)")
    if gate["status"] == "no_draft":
        print("  No draft: this email gets no reply from the agent.")
    else:
        print(f"  {gate['status'].replace('_', ' ')}")
        for c in gate["checks"]:
            print(f"  {'ok  ' if c['ok'] else 'FAIL'} {c['name']}"
                  + ("" if c["ok"] else ": " + "; ".join(c["problems"])))
    print("\n  Sent: 0. The agent has no way to send; a person sends from their own mail.\n")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("email", nargs="?", help="an email id, E01 to E31")
    ap.add_argument("--list", action="store_true", help="list the demo emails")
    ap.add_argument("--claude", action="store_true", help="also make a live Claude API call")
    ap.add_argument("--raw", action="store_true", help="with --claude, print the exact reply")
    a = ap.parse_args()
    if a.list or not a.email:
        emails, *_ = _load()
        for e in emails.values():
            print(f"  {e['email_id']}  {e['from_name'][:24]:<24}  {e['subject'][:58]}")
        print("\n  Then: python scripts/inbox_cli.py E11   (add --claude for a live call)")
        return 0
    return show(a.email, a.claude, a.raw)


if __name__ == "__main__":
    raise SystemExit(main())
