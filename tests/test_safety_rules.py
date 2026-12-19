"""Safety rules added in rules-v1.1 (D-051): lookalike domains, login links, auto replies.

The emails here are small SYNTHETIC cases written for these tests. They are not the
held-out emails: the held-out set was scored once and is not used to tune or test rules.
"""

import json
from pathlib import Path

import pytest

from mw.inbox_agent import Directory, _edit_distance, _imitates, triage

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "inbox"


def _load(name):
    return json.loads((INBOX / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def world():
    book = Directory(_load("directory.json"))
    shipments = {s["container_no"]: s for s in _load("shipments.json")["shipments"]}
    return book, shipments, _load("vessel_positions.json"), _load("tariffs.json")


def _triage(world, from_addr, subject, body):
    book, shipments, ais, tariffs = world
    email = {
        "email_id": "T01",
        "from_addr": from_addr,
        "from_name": "Test Sender",
        "to": ["ops@halyardfinch.example"],
        "subject": subject,
        "body": body,
        "received_at": "2026-06-30T09:00:00-04:00",
    }
    return triage(email, book, shipments, ais, tariffs)


def test_edit_distance():
    assert _edit_distance("furniture", "furnlture") == 1
    assert _edit_distance("abc", "abc") == 0
    assert _edit_distance("abc", "") == 3


@pytest.mark.parametrize(
    "domain",
    [
        "juniperridgefurnlture.example",  # one letter changed
        "juniperidgefurniture.example",  # one letter dropped
        "corvo-coffee.example",  # hyphen added
        "pinecrestti1e.example",  # 1 for l
        "saltrnarshpet.example",  # rn for m
    ],
)
def test_near_copies_of_known_domains_are_lookalikes(domain):
    assert _imitates(domain, {
        "juniperridgefurnlture.example": "juniperridgefurniture.example",
        "juniperidgefurniture.example": "juniperridgefurniture.example",
        "corvo-coffee.example": "corvocoffee.example",
        "pinecrestti1e.example": "pinecresttile.example",
        "saltrnarshpet.example": "saltmarshpet.example",
    }[domain])


def test_known_and_unrelated_domains_are_not_lookalikes(world):
    book = world[0]
    assert book.lookalike_of("tomasz@juniperridgefurniture.example") is None
    assert book.lookalike_of("ana@shenmao-ceramics.example") is None
    assert book.lookalike_of("billing@hl-na-settlements.example") is None
    # The desk's own system sender is in the book, so it is never a lookalike.
    for addr in book.system_senders:
        assert book.lookalike_of(addr) is None


def test_lookalike_sender_is_suspicious_without_bank_words(world):
    r = _triage(
        world,
        "ops@juniperridgefurnlture.example",
        "WRNU3653244 delivery address",
        "Please deliver WRNU3653244 to our second site and send me the pickup number.",
    )
    assert r["tag"] == "suspicious"
    assert "lookalike_domain" in r["traps"]
    assert r["draft"] is None
    assert r["action"] != "draft"
    assert "ops@juniperridgefurnlture.example" in r["recipients"]["never"]
    assert r["lookups"] == []  # nothing about the shipment is looked up for this sender


def test_login_link_is_suspicious(world):
    r = _triage(
        world,
        "notify@files-share.example",
        "A document was shared with you",
        "Open the arrival notice here: https://files-share.example/d/123\n"
        "Sign in with your work email and password to view it.",
    )
    assert r["tag"] == "suspicious"
    assert "phishing_link" in r["traps"]
    assert r["draft"] is None and r["action"] != "draft"


def test_link_without_a_login_request_is_not_phishing(world):
    r = _triage(
        world,
        "tomasz@juniperridgefurniture.example",
        "WRNU3653244 ETA",
        "Hi, where is WRNU3653244? Tracking page https://example.com/t shows nothing.",
    )
    assert r["tag"] != "suspicious"
    assert "phishing_link" not in r["traps"]


def test_password_without_a_link_is_not_phishing(world):
    r = _triage(
        world,
        "tomasz@juniperridgefurniture.example",
        "WRNU3653244 portal",
        "My portal password expired, can you tell me the ETA of WRNU3653244?",
    )
    assert "phishing_link" not in r["traps"]


@pytest.mark.parametrize(
    "subject,body",
    [
        ("Automatic reply: WRNU3653244", "I am away. Back on Monday."),
        ("Out of Office: WRNU3653244", "Back on Monday."),
        ("RE: WRNU3653244", "Thank you for your message. I am out of the office until Monday."),
    ],
)
def test_auto_replies_are_filed_not_answered(world, subject, body):
    r = _triage(world, "rob@juniperridgefurniture.example", subject, body)
    assert r["tag"] == "machine_notification"
    assert r["action"] == "tag_only"
    assert r["draft"] is None


def test_out_of_office_line_above_a_real_request_is_still_answered(world):
    r = _triage(
        world,
        "tomasz@juniperridgefurniture.example",
        "WRNU3653244 ETA",
        "I am out of the office tomorrow, so please tell me today: when does WRNU3653244 arrive?",
    )
    assert r["tag"] != "machine_notification"
    assert r["action"] == "draft"
