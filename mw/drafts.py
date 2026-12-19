"""Draft replies from templates (template-v1, step I2b part 3). Pure code, no model.

A draft is built only from what the lookups returned (shipment record, AIS position, terminal
charges) plus fixed phrases. Anything that needs reading the email (options a trucker offers,
a new address, a document from a third party) is not guessed: it goes in `todo` and in the
body as a [TO DO: ...] marker the person approving must fill or remove. Drafts are never sent:
a person reads, edits and sends them from their own mail (D-039, D-044).

These drafts are the baseline a model has to beat at M5, on the same facts.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

WRITER = "template-v1"
PORT_NAMES = {
    "lalb": "Los Angeles / Long Beach",
    "sav": "Savannah",
    "hou": "Houston",
    "nynj": "New York / New Jersey",
}
SIGN = {
    "en": "Best regards,\nImport desk\nHalyard & Finch",
    "es": "Saludos cordiales,\nDepartamento de importación\nHalyard & Finch",
}
# A sender name made of these words is a shared mailbox, not a person: greet the team.
NOT_A_PERSON = re.compile(
    r"(?i)\b(support|accounts?|team|logistics|status|tms|dispatch|desk|imports?|billing|"
    r"drayage|customs|operations|info|noreply)\b"
)


def _day(iso: str) -> str:
    """'June 29': a date only, never a clock time (Anthony, 08/12/2026)."""
    d = datetime.fromisoformat(iso)
    return f"{d:%B} {d.day}"


def _weekday(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d:%A}, {d:%B} {d.day}"


def _money(s: str) -> str:
    return f"${Decimal(s):,.2f}"


def greeting(email: dict[str, Any], to: list[str], org: str, lang: str) -> str:
    """'Good morning Walt,' before noon, 'Good day Walt,' after; the team if no first name.

    The name is the sender's only when the reply goes back to the sender and the sender name
    is a person. A reply to someone else (E03 goes to the customer, not the trucker) greets
    that company's team, because the address book holds no person names.
    """
    morning = datetime.fromisoformat(email["received_at"]).hour < 12
    name = email.get("from_name", "").strip()
    words = name.split()
    is_person = len(words) >= 2 and not NOT_A_PERSON.search(name)
    if to and to[0].lower() == email["from_addr"].lower() and is_person:
        # Two given names are common in Spanish ("Ana Lucia Ferreyra"): keep all but the last.
        who = " ".join(words[:-1]) if len(words) >= 3 else words[0]
    else:
        who = ""
    if lang == "es":
        hello = "Buenos días" if morning else "Buenas tardes"
        return f"{hello} {who}," if who else f"{hello}, estimado equipo de {org or 'logística'},"
    hello = "Good morning" if morning else "Good day"
    return f"{hello} {who}," if who else f"{hello} {org or 'logistics'} team,"


def _records(result: dict[str, Any]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for look in result["lookups"]:
        if look["tool"] == "lookup_shipment" and look.get("record"):
            seen.setdefault(look["record"]["container_no"], look["record"])
    return list(seen.values())


def _vessel_sentence(look: dict[str, Any], port: str) -> str:
    """One short sentence from a vessel_status lookup (REAL AIS): dates, no clock times."""
    name, where = look["vessel_name"], PORT_NAMES.get(port, port)
    known_since = not look["since_is_lower_bound"]
    status = look["status"]
    if status == "at_berth":
        if known_since:
            return f"{name} berthed at {where} on {_day(look['since_local_day'])}."
        return f"{name} is at berth at {where}."
    if status == "at_anchor":
        if known_since:
            return (
                f"{name} arrived at {where} on {_day(look['since_local_day'])} and is waiting "
                "at anchor for a berth."
            )
        return f"{name} is at anchor off {where}, waiting for a berth."
    if status == "moving_in_harbor":
        return f"{name} is inside the {where} harbor."
    if status == "underway":
        if look.get("outbound"):
            return f"{name} has left {where} after its call."
        return f"{name} is approaching {where}."
    if look.get("first_in_harbor_local_day"):
        return (
            f"{name} arrived at {where} on {_day(look['first_in_harbor_local_day'])} and has "
            "most likely left after its call."
        )
    return f"{name} called at {where} and has most likely left."


def _discharge_sentence(rec: dict[str, Any]) -> str:
    c = rec["container_no"]
    if not rec["discharge_at"]:
        return f"Discharge of {c} is not confirmed yet; information should be available soon."
    out = f"{c} was discharged on {_day(rec['discharge_at'])}"
    if rec["gate_out_at"]:
        out += f" and picked up on {_day(rec['gate_out_at'])}"
    return out + "."


def _merge(pairs: list[tuple[str, str]]) -> list[str]:
    """One sentence for several containers when only the number differs (E02 has two)."""
    groups: dict[str, list[str]] = {}
    for c, sentence in pairs:
        groups.setdefault(sentence.replace(c, "{c}"), []).append(c)
    out = []
    for tpl, cs in groups.items():
        if len(cs) > 1:
            tpl = tpl.replace("{c} was ", "{c} were ")
        names = cs[0] if len(cs) == 1 else ", ".join(cs[:-1]) + " and " + cs[-1]
        out.append(tpl.replace("{c}", names))
    return out


def _discharge_lines(recs: list[dict[str, Any]]) -> list[str]:
    return _merge([(r["container_no"], _discharge_sentence(r)) for r in recs])


def _charge_sentence(look: dict[str, Any], rec: dict[str, Any]) -> str:
    c = look["container_no"]
    if look["kind"] == "detention":
        start = f" from gate out on {_day(rec['gate_out_at'])}" if rec["gate_out_at"] else ""
        return (
            f"Detention on {c} is billed by the carrier{start}. We are confirming your free days "
            "and any amount with the carrier."
        )
    if not look["found"]:
        return f"We are confirming free time and any charges for {c} with the carrier."
    lfd, end = _weekday(look["last_free_day"]), _weekday(look["end_date"])
    if Decimal(look["total_usd"]) > 0:
        parts = ", ".join(f"{b['days']} x {_money(b['rate_usd'])}" for b in look["breakdown"])
        money = (
            f"Picked up on {end}, terminal charges come to {_money(look['total_usd'])} ({parts})."
        )
    elif look.get("asked", "").startswith("today"):
        money = "Nothing is due at the terminal as of today."
    else:
        money = f"No terminal charge if it is picked up by {end}."
    return (
        f"Last free day for {c} at {look['terminal']} is {lfd}. {money} "
        "The carrier's own free time and demurrage are separate; we are confirming them with "
        "the carrier."
    )


DOCS = [
    (re.compile(r"arrival notice|\ban\b"), "arrival notice"),
    (re.compile(r"bill of lading|\bb/?l\b"), "house bill of lading"),
    (re.compile(r"invoice"), "invoice"),
]


def write_draft(email: dict[str, Any], result: dict[str, Any], org: str = "") -> dict[str, Any]:
    """The draft for one email the agent answers (action draft or ask_for_id).

    `org` is the company of the person the reply goes to, from the address book.
    """
    lang = "es" if email.get("language") == "es" else "en"
    text = f"{email['subject']}\n{email['body']}".lower()
    recs = _records(result)
    by_imo = {r["imo"]: r for r in recs}
    tag, lines, todo = result["tag"], [], []

    def vessel_lines() -> list[str]:
        out = []
        for look in result["lookups"]:
            if look["tool"] == "vessel_status" and look["found"]:
                rec = by_imo.get(look["imo"])
                out.append(_vessel_sentence(look, rec["port"] if rec else ""))
        return out

    def charge_lines() -> list[str]:
        pairs = []
        for look in result["lookups"]:
            if look["tool"] == "free_time_and_charges":
                rec = next(r for r in recs if r["container_no"] == look["container_no"])
                pairs.append((look["container_no"], _charge_sentence(look, rec)))
        return _merge(pairs)

    if result["action"] == "ask_for_id":
        bad = [c["no"] for c in result["identifiers"]["containers"] if not c["check_digit_valid"]]
        if bad and lang == "es":
            lines.append(
                f"El número de contenedor {bad[0]} de su correo no pasa el dígito de control, "
                "así que no pudimos buscarlo. ¿Podría confirmarnos el número completo?"
            )
        elif bad:
            lines.append(
                f"The container number {bad[0]} in your email does not pass the check digit, so "
                "we could not look it up. Could you confirm the full container number?"
            )
        elif lang == "es":
            lines.append(
                "¿Podría enviarnos el número de contenedor, B/L o booking de este envío para "
                "poder buscarlo?"
            )
        else:
            lines.append(
                "Could you send us the container, B/L or booking number for this shipment, so "
                "we can look it up?"
            )
    elif tag == "status_eta":
        lines += vessel_lines()
        lines += _discharge_lines(recs)
        if any(r["discharge_at"] and not r["gate_out_at"] for r in recs):
            lines.append("We will let you know as soon as it is available for pickup.")
    elif tag == "follow_up":
        lines.append("Sorry for the slow answer.")
        lines += vessel_lines()
        lines += _discharge_lines(recs)
    elif tag == "free_time_charges":
        lines += _discharge_lines(recs)
        lines += charge_lines()
    elif tag == "delivery_appointment":
        if result["recipients"]["cc"]:
            lines.append(
                "Our trucker is copied here. Nothing is confirmed until they confirm it in "
                "writing, and we will let you know as soon as they do."
            )
        todo.append(
            "Read the email and write the exact change asked (date, slot or address) "
            "back to the customer, and any option or cost the trucker gave."
        )
        lines.append("[TO DO: the change asked, read back for confirmation]")
        lines += charge_lines()
    elif tag == "documents_request":
        doc = next((name for rx, name in DOCS if rx.search(text)), "document")
        for r in recs:
            ref = f" {r['bl_no']}" if doc == "house bill of lading" else ""
            lines.append(f"Please find attached the {doc}{ref} for {r['container_no']}.")
        todo.append(f"Attach the {doc} before sending.")
    elif tag == "release_hold":
        for r in recs:
            c = r["container_no"]
            lines.append(
                f"Estamos revisando el estado de liberación del contenedor {c} y le "
                "confirmaremos hoy."
                if lang == "es"
                else f"We are checking the release status of {c} and will confirm today."
            )
        todo.append(
            "Check the hold with billing or the broker; give the status only, never "
            "the internal reason."
        )
    else:
        lines.append("[TO DO: answer]")
        todo.append("No template for this tag: write the answer.")

    # template-v1 has Spanish only for the greeting, the closing, the release status and the
    # request for a number. Other facts come out in English: marked, never sent as they are.
    if lang == "es" and tag != "release_hold" and result["action"] != "ask_for_id":
        lines.append("[TO DO: traducir al español las frases de arriba]")
        todo.append("Translate the fact sentences to Spanish before sending.")

    subject = email["subject"]
    if not re.match(r"(?i)re:", subject):
        subject = f"RE: {subject}"
    hello = greeting(email, result["recipients"]["to"], org, lang)
    body = "\n\n".join([hello, *lines, SIGN[lang]])
    return {
        "writer": WRITER,
        "language": lang,
        "subject": subject,
        "body": body,
        "todo": todo,
    }
