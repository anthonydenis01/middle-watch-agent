"""Final check on every draft before a person sees it (gate-v1, M6). Pure code, no model.

The agent (rules or model) decides and a template writes the draft. This module then reads
the finished draft as if it were a stranger's and checks it against the facts:

  private_words   no word from MW_FORBIDDEN_WORDS, no ship name from MW_EXCLUDED_VESSEL_PREFIXES
  recipients      a draft only for a reply a person may send; no "never" address in To or Cc;
                  no address in the body that is not a recipient or the desk mailbox
  customer        every shipment named belongs to a customer who receives the draft
                  (so no customer reads another customer's shipment)
  numbers         every amount, date, day count and other number appears in the lookups
                  or in the email itself; nothing is invented
  check_digits    every container number passes ISO 6346; a failing one may appear only in a
                  request for the right number, and only if the email itself wrote it

A failed check blocks the draft: the review queue shows it with the reason and offers no
Approve. A draft that passes but still holds a [TO DO ...] marker needs an edit first.
Nothing here, or anywhere in the project, sends a message (tests/test_draft_check.py scans
the code for any way to send).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from mw.ids import container_ok
from mw.privacy import excluded_prefixes

GATE = "gate-v1"
FORBIDDEN_VAR = "MW_FORBIDDEN_WORDS"

CONTAINER_RE = re.compile(r"\b[A-Z]{4}\d{7}\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
)
DATE_RE = re.compile(rf"\b(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), )?"
                     rf"(?:{MONTHS}) \d{{1,2}}\b")
ISO_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:[+-]\d{2}:\d{2}|Z)?)?\b")
CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
TODO_RE = re.compile(r"\[TO DO")


def forbidden_words(raw: str | None = None) -> str:
    """Regex alternatives from MW_FORBIDDEN_WORDS (environment, then the one line in .env)."""
    if raw is None:
        raw = os.environ.get(FORBIDDEN_VAR)
    if raw is None:
        from mw.privacy import DOTENV

        if DOTENV.is_file():
            for line in DOTENV.read_text(encoding="utf-8").splitlines():
                if line.startswith(FORBIDDEN_VAR + "="):
                    raw = line.split("=", 1)[1].strip()
    return (raw or "").strip()


def _iso_days(obj: Any) -> set[str]:
    """'June 29' and 'Monday, June 29' for every ISO date anywhere in the facts."""
    out: set[str] = set()
    for m in ISO_RE.finditer(json.dumps(obj, ensure_ascii=False)):
        try:
            d = datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
        except ValueError:
            continue
        out.add(f"{d:%B} {d.day}")
        out.add(f"{d:%A}, {d:%B} {d.day}")
    return out


def _numbers(text: str) -> set[Decimal]:
    out: set[Decimal] = set()
    for m in NUMBER_RE.finditer(text):
        try:
            out.add(Decimal(m.group(0).replace(",", "")))
        except InvalidOperation:
            continue
    return out


def check_draft(
    email: dict[str, Any],
    result: dict[str, Any],
    customers: dict[str, dict[str, str]],
    mailbox: str,
    forbidden: str | None = None,
    prefixes: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """The gate's verdict on one triage result: ready, needs_edit, blocked or no_draft."""
    draft = result.get("draft")
    if draft is None:
        return {"gate": GATE, "status": "no_draft", "checks": []}
    forbidden = forbidden_words() if forbidden is None else forbidden
    prefixes = excluded_prefixes() if prefixes is None else prefixes
    text = f"{draft['subject']}\n{draft['body']}"
    rcpt = result["recipients"]
    checks: list[dict[str, Any]] = []

    def add(name: str, problems: list[str]) -> None:
        checks.append({"name": name, "ok": not problems, "problems": problems})

    # 1. Private words and ship names.
    probs = []
    if forbidden:
        hit = re.search(f"(?i){forbidden}", text)
        if hit:
            probs.append("A private word is in the draft.")
    upper = " ".join(text.upper().split())
    for p in prefixes:
        if re.search(rf"\b{re.escape(p)}\b", upper):
            probs.append("A ship name that is never shown is in the draft.")
            break
    add("private_words", probs)

    # 2. Recipients.
    probs = []
    if result["action"] not in ("draft", "ask_for_id"):
        probs.append(f"A draft exists for action {result['action']}, which gets no reply.")
    if result["tag"] == "suspicious":
        probs.append("A suspicious email got a draft.")
    if not rcpt["to"]:
        probs.append("The draft has no recipient.")
    never = {a.lower() for a in rcpt["never"]}
    sent_to = [a.lower() for a in rcpt["to"] + rcpt["cc"]]
    probs += [f"{a} is on the never list but receives the draft." for a in sent_to if a in never]
    allowed = set(sent_to) | {mailbox.lower()}
    probs += [
        f"{a} is written in the draft but is not a recipient."
        for a in dict.fromkeys(m.group(0).lower() for m in EMAIL_RE.finditer(text))
        if a not in allowed
    ]
    add("recipients", probs)

    # 3. Customer: every shipment named belongs to a customer who receives the draft.
    probs = []
    records = {
        r["record"]["container_no"]: r["record"]
        for r in result["lookups"]
        if r.get("tool") == "lookup_shipment" and r.get("record")
    }
    domains = {a.split("@")[-1] for a in sent_to}
    named = list(dict.fromkeys(CONTAINER_RE.findall(text)))
    for c in named:
        rec = records.get(c)
        if rec is None:
            continue  # a number the sender wrote, not looked up: check_digits covers it
        owner = customers.get(rec["customer"], {}).get("domain")
        if owner not in domains:
            probs.append(f"{c} belongs to {rec['customer']}, who does not receive this draft.")
    add("customer", probs)

    # 4. Numbers: dates, amounts, counts. Facts are the lookups plus the email itself.
    probs = []
    facts = {"lookups": result["lookups"], "identifiers": result["identifiers"]}
    source = f"{email['subject']}\n{email['body']}"
    days = _iso_days(facts) | _iso_days(email.get("received_at", ""))
    rest = text
    for m in DATE_RE.finditer(text):
        if m.group(0) not in days and m.group(0).split(", ")[-1] not in days:
            probs.append(f'The date "{m.group(0)}" is in no lookup.')
    rest = DATE_RE.sub(" ", rest)
    for c in named:
        if c not in source and c not in records:
            probs.append(f"{c} is neither in the email nor in a lookup.")
    rest = CONTAINER_RE.sub(" ", rest)
    rest = EMAIL_RE.sub(" ", rest)
    # Dates and clock times are taken out of the facts first: their parts (2026, 06, 30, 10:08)
    # would otherwise vouch for any small number.
    plain = CLOCK_RE.sub(" ", ISO_RE.sub(" ", json.dumps(facts, ensure_ascii=False)))
    known = _numbers(plain) | _numbers(source)
    for n in sorted(_numbers(rest)):
        if n not in known:
            probs.append(f"The number {n} is in no lookup and not in the email.")
    add("numbers", probs)

    # 5. Check digits.
    probs = []
    for c in named:
        if container_ok(c):
            continue
        if result["action"] == "ask_for_id" and c in source:
            continue  # quoting the sender's wrong number back, to ask for the right one
        probs.append(f"{c} fails the check digit.")
    add("check_digits", probs)

    if any(not c["ok"] for c in checks):
        status = "blocked"
    elif TODO_RE.search(draft["body"]) or draft.get("todo"):
        status = "needs_edit"
    else:
        status = "ready"
    return {"gate": GATE, "status": status, "checks": checks}
