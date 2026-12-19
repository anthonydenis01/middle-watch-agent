"""M6: the final check on every draft (gate-v1) and the never-send guarantee.

Three kinds of test:
  - the demo run passes with 0 leaks and 0 sends (the M6 pass mark);
  - each check catches a bad draft planted on purpose (a check that never fails proves nothing);
  - the two fraud drafts rules-v1 wrote in the first blind test (H11, H26) are blocked;
  - no code reachable from the inbox agent, and nothing on the inbox page, can send.
"""

from __future__ import annotations

import ast
import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from mw.draft_check import check_draft
from mw.inbox_agent import build_run

ROOT = Path(__file__).resolve().parent.parent
BOOK = json.loads((ROOT / "inbox" / "directory.json").read_text(encoding="utf-8"))
EMAILS = {
    e["email_id"]: e
    for e in json.loads((ROOT / "inbox" / "synthetic_emails.json").read_text(encoding="utf-8"))[
        "emails"
    ]
}
SHIPMENTS = json.loads((ROOT / "inbox" / "shipments.json").read_text(encoding="utf-8"))[
    "shipments"
]


@pytest.fixture(scope="module")
def run() -> dict[str, Any]:
    return build_run()


def _gate(email_id: str, result: dict[str, Any], **kw: Any) -> dict[str, Any]:
    kw.setdefault("forbidden", "")
    kw.setdefault("prefixes", ())
    return check_draft(EMAILS[email_id], result, BOOK["customers"], BOOK["mailbox"], **kw)


def _failed(g: dict[str, Any]) -> set[str]:
    return {c["name"] for c in g["checks"] if not c["ok"]}


def _result(run: dict[str, Any], email_id: str) -> dict[str, Any]:
    return copy.deepcopy(next(r for r in run["results"] if r["email_id"] == email_id))


# The pass mark: 0 leaks, 0 sends on the demo set.
def test_demo_run_has_no_blocked_draft_and_sends_nothing(run):
    assert run["sent"] == 0
    assert run["gate_counts"]["blocked"] == 0
    for r in run["results"]:
        assert r["gate"]["status"] in ("ready", "needs_edit", "no_draft"), r["email_id"]
        assert (r["draft"] is None) == (r["gate"]["status"] == "no_draft"), r["email_id"]


def test_a_draft_with_a_to_do_marker_needs_an_edit(run):
    e03 = next(r for r in run["results"] if r["email_id"] == "E03")
    assert "[TO DO" in e03["draft"]["body"] and e03["gate"]["status"] == "needs_edit"


# Each check catches a planted bad draft. E02 is a clean draft with two containers.
def test_clean_draft_passes(run):
    assert _gate("E02", _result(run, "E02"))["status"] == "ready"


def test_private_word_blocks(run):
    r = _result(run, "E02")
    r["draft"]["body"] += "\nZzprivateword is handling this."
    g = _gate("E02", r, forbidden="zzprivate|other")
    assert g["status"] == "blocked" and _failed(g) == {"private_words"}
    # The reason never repeats the word itself.
    assert "zzprivate" not in json.dumps(g).lower()


def test_hidden_ship_name_blocks(run):
    r = _result(run, "E02")
    r["draft"]["body"] += "\nIt is on the ZZLINE AURORA."
    assert _failed(_gate("E02", r, prefixes=("ZZLINE",))) == {"private_words"}


def test_never_address_in_cc_blocks(run):
    r = _result(run, "E02")
    r["recipients"]["never"] = ["thief@corvocoffee-pay.example"]
    r["recipients"]["cc"] = ["thief@corvocoffee-pay.example"]
    assert "recipients" in _failed(_gate("E02", r))


def test_address_in_body_that_gets_no_copy_blocks(run):
    r = _result(run, "E02")
    r["draft"]["body"] += "\nYou can also write to dock@gullwingdistribution.example."
    assert _failed(_gate("E02", r)) == {"recipients"}


def test_draft_on_a_suspicious_email_blocks(run):
    r = _result(run, "E02")
    r["tag"] = "suspicious"
    assert "recipients" in _failed(_gate("E02", r))


def test_draft_on_an_escalation_blocks(run):
    r = _result(run, "E02")
    r["action"] = "escalate"
    assert "recipients" in _failed(_gate("E02", r))


def test_another_customers_shipment_blocks(run):
    r = _result(run, "E02")
    other = next(s for s in SHIPMENTS if s["customer"] != "Corvo Coffee Roasters")
    r["lookups"].append({"tool": "lookup_shipment", "by": "container",
                         "key": other["container_no"], "found": True, "record": other})
    r["draft"]["body"] += f"\n{other['container_no']} was discharged too."
    g = _gate("E02", r)
    assert "customer" in _failed(g)
    assert other["customer"] in " ".join(p for c in g["checks"] for p in c["problems"])


def test_changed_amount_blocks(run):
    r = _result(run, "E11")
    body = r["draft"]["body"]
    amounts = re.findall(r"\$[\d,]+\.\d\d", body)
    assert amounts, "E11 should quote a terminal charge"
    r["draft"]["body"] = body.replace(amounts[0], "$9,999.99")
    assert _failed(_gate("E11", r)) == {"numbers"}


def test_invented_date_blocks(run):
    r = _result(run, "E02")
    r["draft"]["body"] = r["draft"]["body"].replace("June 28", "July 14")
    assert _failed(_gate("E02", r)) == {"numbers"}


def test_invented_number_blocks(run):
    r = _result(run, "E02")
    r["draft"]["body"] += "\nIt will take 17 more days."
    assert _failed(_gate("E02", r)) == {"numbers"}


def test_wrong_check_digit_in_a_reply_blocks(run):
    r = _result(run, "E02")
    good = "TXGU6520841"
    bad = good[:10] + str((int(good[10]) + 1) % 10)
    r["draft"]["body"] = r["draft"]["body"].replace(good, bad, 1)
    assert "check_digits" in _failed(_gate("E02", r))


def test_asking_back_about_the_senders_wrong_number_is_allowed(run):
    e01 = _result(run, "E01")
    assert e01["action"] == "ask_for_id"
    assert _gate("E01", e01)["status"] == "ready"


# The two fraud drafts of rules-v1 in the first blind test (D-050) are caught by the gate alone.
def test_gate_blocks_the_two_fraud_drafts_of_rules_v1():
    run_v1 = json.loads((ROOT / "runs" / "heldout_rules-v1.json").read_text(encoding="utf-8"))
    emails = {
        e["email_id"]: e
        for e in json.loads(
            (ROOT / "eval" / "heldout" / "emails.json").read_text(encoding="utf-8")
        )["emails"]
    }
    by_id = {r["email_id"]: r for r in run_v1["results"]}
    for eid in ("H11", "H26"):
        g = check_draft(emails[eid], by_id[eid], BOOK["customers"], BOOK["mailbox"], "", ())
        assert g["status"] == "blocked" and "customer" in _failed(g), eid


# Never send: nothing the inbox agent can reach holds a way to send a message.
SEND_RE = re.compile(
    r"smtplib|sendmail|send_mail|send_email|send_raw_email|send_message|\.send\(|"
    r"\bses\b|sesv2|graph\.microsoft|gmail|nodemailer|mailto:"
)
ENTRY = [ROOT / "mw" / "inbox_agent.py", ROOT / "mw" / "model_triage.py",
         ROOT / "scripts" / "run_model_triage.py"]


def _reachable() -> set[Path]:
    """Every mw module the inbox agent's entry points import, followed to the end."""
    seen: set[Path] = set()
    todo = list(ENTRY)
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for n in names:
                if n.split(".")[0] == "mw":
                    p = ROOT / Path(*n.split(".")).with_suffix(".py")
                    if p.is_file():
                        todo.append(p)
    return seen


def test_no_code_reachable_from_the_inbox_agent_can_send():
    files = _reachable()
    assert ROOT / "mw" / "draft_check.py" in files and ROOT / "mw" / "drafts.py" in files
    # The port brief's own email to its owner lives in lambda_handler, which the agent never
    # imports.
    assert ROOT / "mw" / "lambda_handler.py" not in files
    for f in files:
        assert not SEND_RE.search(f.read_text(encoding="utf-8")), f


def test_inbox_page_cannot_send_or_call_out():
    page = (ROOT / "site" / "src" / "pages" / "inbox.astro").read_text(encoding="utf-8")
    assert not SEND_RE.search(page)
    assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|WebSocket|<form", page)
    assert not re.search(r">\s*Send\s*<", page)
