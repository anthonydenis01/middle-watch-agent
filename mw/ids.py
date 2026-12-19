"""Shipping identifiers: find them in text and check them. Pure code, no model.

ISO 6346 container numbers: 4 letters (owner code + category U, J or Z), 6 digits, and a
check digit. IMO ship numbers: 7 digits, the last one a check digit.
House B/L and booking formats are the demo forwarder's own (HFF..., HFB...).
"""

from __future__ import annotations

import re

_LETTER_VALUES: dict[str, int] = {}
_v = 10
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    if _v % 11 == 0:  # ISO 6346 skips multiples of 11
        _v += 1
    _LETTER_VALUES[_c] = _v
    _v += 1

CONTAINER_RE = re.compile(r"\b[A-Z]{3}[UJZ]\d{7}\b")
HOUSE_BL_RE = re.compile(r"\bHFF[A-Z]{3}\d{6}\b")
BOOKING_RE = re.compile(r"\bHFB\d{6}\b")


def container_check_digit(first10: str) -> int:
    """The check digit ISO 6346 gives for the first 10 characters (e.g. 'WRNU365324')."""
    total = 0
    for i, ch in enumerate(first10):
        value = _LETTER_VALUES[ch] if ch.isalpha() else int(ch)
        total += value * (2**i)
    return total % 11 % 10


def container_ok(number: str) -> bool:
    """True if the 11 character container number has the right check digit."""
    if not re.fullmatch(r"[A-Z]{3}[UJZ]\d{7}", number):
        return False
    return container_check_digit(number[:10]) == int(number[10])


def imo_ok(imo: str) -> bool:
    """True if the 7 digit IMO number has the right check digit (weights 7 to 2)."""
    if not re.fullmatch(r"\d{7}", imo):
        return False
    total = sum(int(d) * w for d, w in zip(imo[:6], range(7, 1, -1), strict=True))
    return total % 10 == int(imo[6])


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def find_identifiers(text: str) -> dict[str, list]:
    """Every identifier in the text, in order of appearance, without duplicates."""
    containers = []
    for no in _unique(CONTAINER_RE.findall(text)):
        expected = container_check_digit(no[:10])
        containers.append(
            {
                "no": no,
                "check_digit_valid": expected == int(no[10]),
                "expected_check_digit": expected,
            }
        )
    return {
        "containers": containers,
        "bl": _unique(HOUSE_BL_RE.findall(text)),
        "booking": _unique(BOOKING_RE.findall(text)),
    }
