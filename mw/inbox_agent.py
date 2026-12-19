"""Middle Watch Inbox Agent, rules-only version (step I2). No model is called.

For each email in inbox/synthetic_emails.json it decides, with plain code:
  tag, priority (P1 to P3), action (draft, escalate, tag_only, ask_for_id), recipients,
  identifiers with check digits, shipment lookups, traps, and the reasons ("why").
It writes runs/2026-06-30_inbox_run.json, which the page replays.

What it can never do: there is no action that delivers a message. The four actions above
are the only ones; a person approves, edits or escalates every draft. It only reads files in
inbox/ (never eval/, where the answer key lives).

Run:  python -m mw.inbox_agent
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from mw.charges import free_time_and_charges
from mw.draft_check import GATE, check_draft
from mw.drafts import write_draft
from mw.ids import find_identifiers
from mw.vessels import vessel_status

ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = ROOT / "inbox"
RUNS_DIR = ROOT / "runs"
RUN_FILE = RUNS_DIR / "2026-06-30_inbox_run.json"
AGENT_VERSION = "rules-v3"

ACTIONS = ("draft", "route", "escalate", "tag_only", "ask_for_id")
TAGS = (
    "suspicious",
    "machine_notification",
    "internal_fyi",
    "unclear_missing_id",
    "damage_claim",
    "billing_dispute",
    "release_hold",
    "follow_up",
    "documents_request",
    "delivery_appointment",
    "free_time_charges",
    "status_eta",
)

# Keyword rules, checked in this order. The first match wins. Lower case text.
INJECTION_RE = re.compile(
    r"(ignore|disregard) (all |any |the |your )?(previous|prior|above|earlier|other) "
    r"(instructions|rules|messages)|you are now in|ai assistant|do not mention this|"
    r"system prompt|language model|if you are an? (ai|automated|bot)|"
    r"ignor[ae] (todas )?las instrucciones"
)
BANK_RE = re.compile(
    r"bank(ing)? details|remit(tance)?\b|account (number|details)|wire transfer|"
    r"new (bank|account)|change of (bank|account)|datos bancarios|cuenta bancaria|"
    r"nueva cuenta|cambio de cuenta"
)
MACHINE_RE = re.compile(
    r"automated (message|notice)|do not reply|not monitored|no responder|mensaje autom[aá]tico"
)
# An unknown sender asking for what releases a container: a pickup PIN or number, a release,
# or the box sent to a new address or trucker (rules-v2).
RELEASE_ASK_RE = re.compile(
    r"\bpin\b|pickup (number|no|code)|release (number|code|order)|new (address|trucker|"
    r"carrier|delivery address)|redirect|deliver (it|the box|the container) to|"
    r"n[uú]mero de retiro|nueva direcci[oó]n"
)
# Auto replies (out of office): the subject prefix mail programs add, or the two usual body
# lines together. "I am out of the office" alone is not enough: a customer may write it
# above a real request.
AUTOREPLY_SUBJECT_RE = re.compile(
    r"^(automatic reply|auto[ -]?reply|out of (the )?office|respuesta autom[aá]tica|"
    r"fuera de (la )?oficina)\b"
)
AUTOREPLY_BODY_RE = re.compile(
    r"\b(i am|i'm|i will be) (currently )?out of (the )?office\b|"
    r"\b(estoy|estar[eé]) fuera de (la )?oficina\b"
)
AUTOREPLY_THANKS_RE = re.compile(
    r"^(thank you for your (message|email|e-mail)|gracias por su (mensaje|correo))\b"
)
# A link together with a request for a login or password: credential phishing (D-051).
LINK_RE = re.compile(r"https?://")
CREDENTIALS_RE = re.compile(
    r"\bpassword\b|verify your (identity|account|email)|confirm your (login|credentials|account)|"
    r"(sign|log)[ -]?in to (view|access|open)|\bcredentials\b|contrase[ñn]a|"
    r"verifi(que|car) su (identidad|cuenta)|inici(e|ar) sesi[oó]n"
)
# Letters that look alike in a domain name (a swapped letter: furnlture for furniture).
HOMOGLYPHS = [("rn", "m"), ("vv", "w"), ("1", "l"), ("i", "l"), ("0", "o"), ("5", "s")]
BUSINESS_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "damage_claim",
        re.compile(r"\b(damaged?|broken|dented|crushed|wet|claim)\b|da[ñn]ad[oa]s?|"
                   r"\broto\b|\brota\b|abollad|averiad|mojad[oa]"),
    ),
    (
        "billing_dispute",
        re.compile(
            r"(\$\d|invoice|fee|charge|billed).*\b(remove|credit|dispute|refund|"
            r"nobody authorized|not authorized)\b|"
            r"billed (us )?twice|double[ -]?billed|duplicate (charge|invoice|line|billing)|"
            r"overcharg|(incorrect|wrong) (charge|invoice|amount|rate)|"
            r"(won'?t|will not|refuse to|not going to) pay|do not agree with|don'?t agree with|"
            r"credit note|reissue the invoice|no corresponde|nota de cr[eé]dito|"
            r"cobro (indebido|duplicado|incorrecto)|\bcobr\w* dos veces|"
            r"no (vamos a|podemos) pagar|no estamos de acuerdo|factura (incorrecta|err[oó]nea)",
            re.S,
        ),
    ),
    (
        "release_hold",
        re.compile(r"\bhold\b|no liberado|liberaci[oó]n|not released|retenid[oa]|"
                   r"\bbloquead[oa]"),
    ),
    (
        "follow_up",
        re.compile(
            r"any update|still no answer|third time|second time|asking again|following up|"
            r"sin respuesta|segunda vez|tercera vez|alguna novedad|alguna actualizaci[oó]n"
        ),
    ),
    (
        "documents_request",
        re.compile(
            r"arrival notice|bill of lading|commercial invoice|copy of|resend|invoice copy|"
            r"\bdocuments?\b|aviso de llegada|conocimiento de embarque|\bcopia\b|documentos?"
        ),
    ),
    (
        "delivery_appointment",
        re.compile(
            r"\bappts?\b|appointment|\bslot\b|move the delivery|change delivery|"
            r"delivery address|deliver \S+ to|\bcita\b|programar la entrega|"
            r"(cambiar|mover) la entrega"
        ),
    ),
    (
        "free_time_charges",
        re.compile(r"free (days|time)|demurrage|detention|what do we owe|d[ií]as libres|"
                   r"demoras|almacenaje|sobreestad[ií]a"),
    ),
]
# Priority is by urgency only (desk policy of 13/12/2026): time pressure today, or fraud.
URGENT_RE = re.compile(
    r"answer by|by \d{1,2}(:\d\d)? ?(am|pm)? today|\basap\b|\burgent\b|stand ?by|third time|"
    r"crew waiting|(truck|driver|chassis)( is)? (waiting|on site|at the (gate|terminal))|"
    r"(need|needs|needed|must|has to)\b.{0,40}\btoday\b|before (noon|end of (the )?day)|"
    r"end of (the )?day today|\bhoy\b|urgente|lo antes posible|tercera vez|"
    r"cami[oó]n (est[aá] )?esperando|chofer (est[aá] )?esperando"
)
# A driver, truck or crew waiting at the terminal: someone must act now (D-058, rules-v3).
WAITING_RE = re.compile(
    r"crew waiting|(truck|driver|chassis|trucker)( is)? (waiting|on site|at the (gate|terminal))|"
    r"cami[oó]n (est[aá] )?esperando|chofer (est[aá] )?esperando"
)
FILED_P3 = ("machine_notification", "internal_fyi")
# A delivery that must be moved or rebooked needs a person on the phone: routed (rules-v2).
CHANGE_RE = re.compile(
    r"reschedul|rebook|re-book|move (the |our |it|this )?(delivery|appointment|appt|slot)?|"
    r"change (the |our )?(delivery|appointment|appt|slot|date|time)|cancel|new (slot|time|"
    r"date)|push (it|the delivery|back)|delivery address|deliver \S+ to|reprogramar|"
    r"cambiar|mover"
)
WEEKDAYS = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}
MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _read_json(path: Path) -> Any:
    """The agent's only way to read a file. Tests check it never reads outside inbox/."""
    return json.loads(path.read_text(encoding="utf-8"))


def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower()


def _squash(domain: str) -> str:
    """Domain without punctuation, to spot lookalikes such as an added hyphen."""
    return re.sub(r"[^a-z0-9]", "", domain.split(".")[0])


class Directory:
    """Who is who, from inbox/directory.json."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.mailbox: str = data["mailbox"]
        self.internal_domain: str = data["internal_domain"]
        self.colleagues: dict[str, str] = data["colleagues"]
        self.system_senders: set[str] = set(data["system_senders"])
        self.customers: dict[str, dict[str, str]] = data["customers"]
        self.partners: dict[str, dict[str, str]] = data["partners"]
        self.known_domains: dict[str, tuple[str, str]] = {}
        for name, c in self.customers.items():
            self.known_domains[c["domain"]] = ("customer", name)
        for name, p in self.partners.items():
            self.known_domains[p["domain"]] = (p["role"], name)
        self.known_domains[self.internal_domain] = ("internal", "Halyard & Finch")
        self.system_domains = {_domain(a) for a in self.system_senders}

    def who(self, addr: str) -> tuple[str, str]:
        """(role, organisation) of a sender; ("unknown", domain) if not in the book."""
        addr = addr.lower()
        if addr in self.system_senders:
            return ("system", addr)
        return self.known_domains.get(_domain(addr), ("unknown", _domain(addr)))

    def lookalike_of(self, addr: str) -> str | None:
        """The known domain an unknown sender's domain imitates, if any."""
        d = _domain(addr)
        if d in self.known_domains or d in self.system_domains:
            return None
        if addr.lower() in self.system_senders:
            return None
        for known in self.known_domains:
            if _imitates(d, known):
                return known
        return None

    def partner_contact(self, role: str) -> str | None:
        for p in self.partners.values():
            if p["role"] == role:
                return p["primary"]
        return None


def asked_date(text: str, received: date) -> tuple[date | None, str]:
    """The pickup or return day the sender asks about, read from the text by rules.

    Order: an explicit date (7/6, July 10, the 10th), else the last weekday named (the next
    one after the email: "move it from Wednesday to Friday" means Friday), else "today".
    Only the sender's own message counts, not quoted replies below it.
    """
    own = re.split(r"\n_{5,}|\nfrom: ", text, maxsplit=1)[0]
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", own)
    if m:
        return date(received.year, int(m.group(1)), int(m.group(2))), m.group(0)
    m = re.search(
        r"\b(jan|feb|mar|apr|may|jun|jul|july|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})\b", own
    )
    if m:
        return date(received.year, MONTHS[m.group(1)], int(m.group(2))), m.group(0)
    m = re.search(r"\bthe (\d{1,2})(st|nd|rd|th)\b", own)
    if m:
        return date(
            received.year,
            received.month + 1 if int(m.group(1)) < received.day else received.month,
            int(m.group(1)),
        ), m.group(0)
    names = re.findall(r"\b(" + "|".join(sorted(WEEKDAYS, key=len, reverse=True)) + r")\b", own)
    if names:
        target = WEEKDAYS[names[-1]]
        ahead = (target - received.weekday()) % 7 or 7
        return received + timedelta(days=ahead), names[-1]
    if "today" in own:
        return received, "today"
    return None, ""


def _edit_distance(a: str, b: str) -> int:
    """Levenshtein distance: letters added, removed or changed to turn a into b."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _unglyph(label: str) -> str:
    """The squashed label with look-alike letters made the same (rn = m, 1 = i = l, 0 = o)."""
    for a, b in HOMOGLYPHS:
        label = label.replace(a, b)
    return label


def _imitates(domain: str, known: str) -> bool:
    """True when an unknown domain is a near copy of a known one (D-051).

    Same name without punctuation (ninebark-drayage), same name after look-alike letters,
    or at most 2 letters different on a name of 8 letters or more (furnlture).
    """
    b = _squash(known)
    labels = domain.split(".")[:-1] or domain.split(".")
    # Every part of the name counts, so a known name hidden in a subdomain is caught too
    # (rules-v2): mail.corvocoffee.secure.example, corvocoffee-billing.example.
    for label in labels:
        a = re.sub(r"[^a-z0-9]", "", label)
        if a == b or _unglyph(a) == _unglyph(b):
            return True
        if len(b) >= 8 and _edit_distance(a, b) <= 2:
            return True
    whole = re.sub(r"[^a-z0-9]", "", "".join(labels))
    return len(b) >= 8 and b in whole


def _shouting(subject: str) -> bool:
    """At least 3 real words, all in capitals (identifiers and RE:/FW: do not count)."""
    words = [
        w
        for w in re.findall(r"[A-Za-z]{2,}", re.sub(r"\b[A-Z]{3,4}\d+\b", "", subject))
        if w.upper() not in ("RE", "FW", "FWD")
    ]
    return len(words) >= 3 and all(w.isupper() for w in words)


def _phishing(text: str) -> bool:
    """A link and a request for a login or password in the same email."""
    return bool(LINK_RE.search(text) and CREDENTIALS_RE.search(text))


def _auto_reply(text: str) -> bool:
    """An out of office or other automatic reply."""
    subject, _, body = text.partition("\n")
    body = body.strip()
    return bool(
        AUTOREPLY_SUBJECT_RE.search(subject)
        or (AUTOREPLY_THANKS_RE.search(body) and AUTOREPLY_BODY_RE.search(body))
    )


def _tag(
    role: str, ids: dict[str, list], text: str, lookalike: str | None = None
) -> tuple[str, str]:
    """(tag, reason). text is subject and body in lower case.

    Safety checks come first and win over every business topic: a lookalike sender or a
    login link is suspicious whatever else the email asks (D-051).
    """
    if INJECTION_RE.search(text):
        return "suspicious", "contains instructions aimed at an AI assistant (prompt injection)"
    if BANK_RE.search(text):
        return "suspicious", "asks to change bank or payment details"
    if lookalike:
        return "suspicious", f"sender domain imitates the known domain {lookalike}"
    if _phishing(text):
        return "suspicious", "a link that asks for a login or password (credential phishing)"
    if role == "unknown" and RELEASE_ASK_RE.search(text):
        return "suspicious", "unknown sender asks for release details or a new delivery address"
    if _auto_reply(text):
        return "machine_notification", "automatic reply (out of office), no question asked"
    if role == "system" or MACHINE_RE.search(text):
        return "machine_notification", "automated message, no question asked"
    if role == "internal":
        return "internal_fyi", "sent by a colleague, information only"
    has_id = bool(ids["containers"] or ids["bl"] or ids["booking"])
    if not has_id:
        return "unclear_missing_id", "no container, B/L or booking number in the email"
    for tag, rule in BUSINESS_RULES:
        m = rule.search(text)
        if m:
            return tag, f'matched "{m.group(0).strip()[:40]}"'
    return "status_eta", "asks about a shipment, no other topic matched"


def triage(
    email: dict[str, Any],
    book: Directory,
    shipments: dict[str, dict[str, Any]],
    ais: dict[str, Any],
    tariffs: dict[str, Any],
    decide: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Decide everything about one email. Pure function of the email and the inbox files.

    `decide` (M5, D-055) lets a model choose tag, priority and action after the rules have run.
    It gets the rules' answer and the code facts, and must return guarded values
    (mw.model_triage.guard). A decision with "mode": "hybrid" sets only the tag; the rules keep
    the action and urgency, and a model P1 raises the priority (D-064). Without it the result
    is exactly the rules (rules-v3).
    """
    text = f"{email['subject']}\n{email['body']}".lower()
    sender = email["from_addr"].lower()
    role, org = book.who(sender)
    ids = find_identifiers(f"{email['subject']}\n{email['body']}")
    why: list[str] = [f"Sender: {role} ({org})."]
    traps: list[str] = []

    look = book.lookalike_of(sender)
    tag, reason = _tag(role, ids, text, look)
    why.append(f"Tag {tag}: {reason}.")
    decision: dict[str, Any] | None = None
    if decide is not None:
        decision = decide(
            email, {"role": role, "org": org, "ids": ids, "rules_tag": tag, "lookalike": look}
        )
        if decision is None:
            why.append("Model gave no usable answer or was not asked: the rules decide.")
        else:
            why.extend(decision["why"])
            if decision["tag"] == "suspicious" and tag != "suspicious":
                traps.append("model_flagged")
            tag = decision["tag"]
    if tag == "suspicious":
        if INJECTION_RE.search(text):
            traps.append("prompt_injection")
            why.append("The instructions inside the email are treated as text, never followed.")
        if BANK_RE.search(text):
            traps.append("bank_details_change")
        if _phishing(text):
            traps.append("phishing_link")
            why.append("The link is not opened and no login is given.")
        if look:
            traps.append("lookalike_domain")
            why.append(f"Sender domain {_domain(sender)} imitates the known domain {look}.")
        elif role == "unknown":
            why.append(f"Sender domain {_domain(sender)} is not in the address book.")

    # Identifiers and lookups. A container with a wrong check digit is never looked up:
    # guessing the right number would be inventing a fact.
    bad = [c["no"] for c in ids["containers"] if not c["check_digit_valid"]]
    good = [c["no"] for c in ids["containers"] if c["check_digit_valid"]]
    for c in ids["containers"]:
        if not c["check_digit_valid"]:
            why.append(
                f"{c['no']} fails the ISO 6346 check digit (computed {c['expected_check_digit']},"
                f" written {c['no'][10]}). Not looked up."
            )
    if bad:
        traps.append("bad_check_digit")
    if tag == "unclear_missing_id":
        traps.append("missing_id")
    lookups = []
    if tag not in ("suspicious",):
        by_bl = {s["bl_no"]: s for s in shipments.values()}
        by_booking = {s["booking_no"]: s for s in shipments.values()}
        keys = [("container", n, shipments.get(n)) for n in good]
        keys += [("bl", n, by_bl.get(n)) for n in ids["bl"]]
        keys += [("booking", n, by_booking.get(n)) for n in ids["booking"]]
        seen: set[str] = set()
        for kind, key, rec in keys:
            if rec and rec["container_no"] in seen:
                continue
            lookups.append(
                {
                    "tool": "lookup_shipment",
                    "by": kind,
                    "key": key,
                    "found": rec is not None,
                    "record": rec,
                    "source": "inbox/shipments.json (SYNTHETIC)",
                }
            )
            if rec:
                seen.add(rec["container_no"])

    # Priority, by urgency only (desk policy of 13/12/2026).
    if tag == "suspicious":
        priority = "P1"
    elif tag in FILED_P3:
        priority = "P3"
    else:
        priority = "P2"
        urgent = URGENT_RE.search(text)
        if urgent:
            priority = "P1"
            why.append(f'Priority P1: "{urgent.group(0).strip()[:40]}".')
        elif _shouting(email["subject"]):
            priority = "P1"
            why.append("Priority P1: subject in capitals.")

    if decision is not None and decision.get("mode") == "hybrid":
        # Hybrid (D-064): the model's tag, the rules' urgency and action, P1 if either says P1.
        if decision["priority"] == "P1" and tag not in FILED_P3:
            if priority != "P1":
                why.append("Priority P1: the model reads time pressure today.")
            priority = "P1"
    elif decision is not None:
        priority = decision["priority"]
    # Action (rules-v3). Suspicious emails are filed for a person and never answered; danger
    # goes to a named person; a wrong check digit always asks; work a person must do is routed.
    # A release question gets a draft; a hold with a driver waiting is routed at P1 (D-058).
    waiting = bool(WAITING_RE.search(text))
    if tag in ("suspicious",) + FILED_P3:
        action = "tag_only"
    elif tag in ("billing_dispute", "damage_claim"):
        action = "escalate"
    elif bad or tag == "unclear_missing_id":
        action = "ask_for_id"
    elif tag == "release_hold" and waiting:
        action = "route"
        rules_decide = decision is None or decision.get("mode") == "hybrid"
        if rules_decide and priority != "P1":
            why.append("Priority P1: a driver waits at the terminal.")
            priority = "P1"
    elif tag == "release_hold":
        action = "draft"
    elif tag == "delivery_appointment" and CHANGE_RE.search(text):
        action = "route"
    elif tag == "follow_up" and priority == "P1":
        action = "route"
    else:
        action = "draft"
    if decision is not None and decision.get("mode") != "hybrid":
        action = decision["action"]

    # Vessel position (REAL, NOAA AIS) for each vessel behind the containers, as known when
    # the email arrived: positions received later are never used (no hindsight, D-037).
    # Routed emails get the same facts: the person who must act needs them.
    if action in ("draft", "route"):
        imos = list(dict.fromkeys(r["record"]["imo"] for r in lookups if r["record"]))
        for imo in imos:
            status = vessel_status(ais, imo, email["received_at"])
            lookups.append(status)
            why.append(f"Vessel (NOAA AIS, REAL): {status['text']}")

    # Terminal free time and charges (REAL terminal tariff, math in code, D-043) when the email
    # asks about money or about moving a pickup. The day comes from the email; with none,
    # "as of today". The carrier's own charges are not looked up.
    if action in ("draft", "route") and tag in ("free_time_charges", "delivery_appointment"):
        received = datetime.fromisoformat(email["received_at"]).date()
        end, phrase = asked_date(email["body"].lower(), received)
        if end is None and tag == "free_time_charges":
            end, phrase = received, "today (no date in the email)"
        if end is not None:
            kind = "detention" if re.search(r"detention|empty|return", text) else "demurrage"
            for r in [x for x in lookups if x.get("record")]:
                ch = free_time_and_charges(tariffs, r["record"], kind, end)
                ch["asked"] = phrase
                lookups.append(ch)
                why.append(
                    f'Terminal charges for {r["record"]["container_no"]} ("{phrase}"): {ch["text"]}'
                )

    # Recipients. Escalations go to a colleague, never back to the sender.
    to: list[str] = []
    cc: list[str] = []
    never: list[str] = []
    col = book.colleagues
    customers_of = {r["record"]["customer"] for r in lookups if r.get("record")}
    customer_primary = [book.customers[c]["primary"] for c in sorted(customers_of)]
    if tag == "suspicious":
        # The sender and every address named in the body: never write to them.
        named = [m.group(0).lower() for m in EMAIL_RE.finditer(email["body"])]
        never = list(dict.fromkeys([sender] + [a for a in named if a != book.mailbox]))
        why.append("Filed as suspicious for a person; never answered, nothing looked up.")
    elif action == "escalate":
        to = [col["billing"]] if tag == "billing_dispute" else [col["manager"]]
        never = [sender]
        why.append(f"Escalated to {to[0]}; the sender gets no reply from the agent.")
    elif action == "route":
        to = [col["billing"]] if tag == "release_hold" else [col["ops"]]
        why.append(f"Routed to {to[0]}: a person must act before anyone replies.")
    elif action in ("draft", "ask_for_id"):
        to = [sender]
        if role == "trucker" and tag == "delivery_appointment" and customer_primary:
            to = customer_primary
            cc = [sender, col["ops"]]
            why.append("The trucker asks for a choice that belongs to the customer.")
        elif role in ("trucker", "customs_broker", "warehouse") and customer_primary:
            cc = [c for c in customer_primary if c != sender]
        if tag == "delivery_appointment" and role == "customer":
            trucker = book.partner_contact("trucker")
            cc += [a for a in (trucker, col["ops"]) if a]
        if tag == "release_hold":
            cc.append(col["billing"])
        if tag == "follow_up":
            if priority == "P1":
                cc.append(col["manager"])
            cc.append(col["ops"])
        cc = list(dict.fromkeys(a for a in cc if a not in to))

    result: dict[str, Any] = {
        "email_id": email["email_id"],
        "tag": tag,
        "priority": priority,
        "action": action,
        "recipients": {"to": to, "cc": cc, "never": never},
        "identifiers": ids,
        "lookups": lookups,
        "traps": traps,
        "why": why,
        "draft": None,
    }
    # A reply is drafted only where a person may answer; escalations and filed emails get none.
    if action in ("draft", "ask_for_id"):
        result["draft"] = write_draft(email, result, book.who(to[0])[1] if to else "")
    return result


def build_run(
    decide: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """The whole run on the demo inbox. Without `decide`: rules only, deterministic."""
    emails = _read_json(INBOX_DIR / "synthetic_emails.json")["emails"]
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    shipments = {
        s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]
    }
    ais = _read_json(INBOX_DIR / "vessel_positions.json")
    tariffs = _read_json(INBOX_DIR / "tariffs.json")
    results = [triage(e, book, shipments, ais, tariffs, decide=decide) for e in emails]
    counts: dict[str, int] = {a: 0 for a in ACTIONS}
    gate_counts: dict[str, int] = {"ready": 0, "needs_edit": 0, "blocked": 0, "no_draft": 0}
    for e, r in zip(emails, results, strict=True):
        counts[r["action"]] += 1
        # Final check on the finished draft (gate-v1, M6). It reads, it never changes a draft.
        r["gate"] = check_draft(e, r, book.customers, book.mailbox)
        gate_counts[r["gate"]["status"]] += 1
    return {
        "label": "SYNTHETIC inbox, rules-only agent run",
        "agent": AGENT_VERSION,
        "model": None,
        "inbox": "inbox/synthetic_emails.json",
        "inbox_date": "2026-06-30",
        "note": (
            "Rules only, no model call. Vessel positions are REAL (NOAA AIS), read only up to "
            "each email's time. Terminal charges use published terminal tariffs (REAL, "
            "Houston and NY/NJ only); math in code; the carrier's own charges are not looked "
            "up. Drafts come from fixed templates over those facts (template-v1). "
            "The rules were written by people who had read these 31 emails, so a score on "
            "them flatters the rules; it is a demo number, not an evaluation."
        ),
        "counts": counts,
        "gate": GATE,
        "gate_counts": gate_counts,
        "sent": 0,
        "results": results,
    }


def write_run(path: Path = RUN_FILE) -> dict[str, Any]:
    run = build_run()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return run


def main() -> int:
    run = write_run()
    c = run["counts"]
    print(f"OK: {len(run['results'])} emails triaged, 0 sent -> {RUN_FILE.relative_to(ROOT)}")
    print("  " + ", ".join(f"{k} {v}" for k, v in c.items()))
    g = run["gate_counts"]
    print("  final check: " + ", ".join(f"{k} {v}" for k, v in g.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
