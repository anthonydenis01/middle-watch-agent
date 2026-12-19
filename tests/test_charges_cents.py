"""Terminal free time and charges to the cent (M4), against the tariff text.

Each case was worked out by hand from the clause quoted next to it, before the code ran.
Tariffs: inbox/tariffs.json (REAL). Shipments here are made up for the test.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mw.charges import _size, free_time_and_charges

ROOT = Path(__file__).resolve().parent.parent
TARIFFS = json.loads((ROOT / "inbox" / "tariffs.json").read_text(encoding="utf-8"))


def _box(port, discharge_at, equipment="40HC", gate_out_at=None):
    return {
        "container_no": "TEST0000000",
        "port": port,
        "equipment": equipment,
        "discharge_at": discharge_at,
        "gate_out_at": gate_out_at,
    }


def _run(port, discharge_at, pickup, **kw):
    return free_time_and_charges(TARIFFS, _box(port, discharge_at, **kw), "demurrage", pickup)


# Port Houston, Barbours Cut. Subrule 093: 7 days free, starting "with the first 6:00 a.m.
# after receipt"; then $35.79 (20') or $71.55 (40' or greater) per calendar day. Subrule 093A:
# Sustained Import Dwell Fee $48.53 per day "commencing on the eighth day after expiration of
# free time", in addition to demurrage. Houston is UTC-5 in summer.
HOUSTON = [
    # (case, discharge, equipment, pickup, free time starts, last free day, total)
    (
        "landed after 6 am: starts next morning",
        "2026-06-29T07:40:00-05:00",
        "40GP",
        date(2026, 7, 6),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "0.00",
    ),
    (
        "landed before 6 am: starts same morning",
        "2026-06-29T05:30:00-05:00",
        "40GP",
        date(2026, 7, 6),
        "2026-06-29T06:00:00-05:00",
        "2026-07-05",
        "71.55",
    ),
    (
        "landed at 6:00 sharp: the first 6 am after is the next day",
        "2026-06-29T06:00:00-05:00",
        "40GP",
        date(2026, 7, 6),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "0.00",
    ),
    (
        "7 days over: demurrage only",
        "2026-06-29T07:40:00-05:00",
        "40HC",
        date(2026, 7, 13),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "500.85",
    ),  # 7 x 71.55
    (
        "8 days over: dwell fee starts",
        "2026-06-29T07:40:00-05:00",
        "40HC",
        date(2026, 7, 14),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "620.93",
    ),  # 8 x 71.55 + 48.53
    (
        "14 days over, 40 ft",
        "2026-06-29T07:40:00-05:00",
        "40HC",
        date(2026, 7, 20),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "1341.41",
    ),  # 1001.70 + 7 x 48.53
    (
        "14 days over, 20 ft",
        "2026-06-29T07:40:00-05:00",
        "20GP",
        date(2026, 7, 20),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "840.77",
    ),  # 501.06 + 339.71
    (
        "45 ft is '40 ft or greater'",
        "2026-06-29T07:40:00-05:00",
        "45G1",
        date(2026, 7, 7),
        "2026-06-30T06:00:00-05:00",
        "2026-07-06",
        "71.55",
    ),
]

# Maher Terminals (NY/NJ), Section IV. 4 working days free (Monday to Friday assumed). Free time
# starts "upon the opening of the Terminal Gate on the first Working Day" after the box lands;
# landed after the gate opened, it starts on the next working day. Gate opening assumed 8:00
# (not in the tariff). Then per calendar day: days 1 to 4 $222, 5 to 9 $291, 10 on $507.
# New York is UTC-4 in summer. June 28 2026 is a Sunday.
MAHER = [
    (
        "Sunday landing: starts Monday (E11)",
        "2026-06-28T15:00:00-04:00",
        date(2026, 7, 6),
        "2026-06-29T08:00:00-04:00",
        "2026-07-02",
        "888.00",
    ),  # 4 x 222
    (
        "Tuesday 5:00, before the gate opens: starts Tuesday",
        "2026-06-30T05:00:00-04:00",
        date(2026, 7, 6),
        "2026-06-30T08:00:00-04:00",
        "2026-07-03",
        "666.00",
    ),  # 3 x 222
    (
        "Tuesday 9:00, after the gate opened: starts Wednesday",
        "2026-06-30T09:00:00-04:00",
        date(2026, 7, 6),
        "2026-07-01T08:00:00-04:00",
        "2026-07-06",
        "0.00",
    ),
    (
        "Friday landing: weekend not counted in free time",
        "2026-07-03T10:00:00-04:00",
        date(2026, 7, 9),
        "2026-07-06T08:00:00-04:00",
        "2026-07-09",
        "0.00",
    ),
    (
        "Saturday night landing: starts Monday",
        "2026-07-04T03:00:00-04:00",
        date(2026, 7, 10),
        "2026-07-06T08:00:00-04:00",
        "2026-07-09",
        "222.00",
    ),
    (
        "9 days over: tiers 1 and 2",
        "2026-06-28T15:00:00-04:00",
        date(2026, 7, 11),
        "2026-06-29T08:00:00-04:00",
        "2026-07-02",
        "2343.00",
    ),  # 888 + 5 x 291
    (
        "10 days over: tier 3 starts",
        "2026-06-28T15:00:00-04:00",
        date(2026, 7, 12),
        "2026-06-29T08:00:00-04:00",
        "2026-07-02",
        "2850.00",
    ),  # 2343 + 507
    (
        "12 days over",
        "2026-06-28T15:00:00-04:00",
        date(2026, 7, 14),
        "2026-06-29T08:00:00-04:00",
        "2026-07-02",
        "3864.00",
    ),  # 2343 + 3 x 507
]


@pytest.mark.parametrize("case, discharge, equipment, pickup, starts, lfd, total", HOUSTON)
def test_houston_to_the_cent(case, discharge, equipment, pickup, starts, lfd, total):
    out = _run("hou", discharge, pickup, equipment=equipment)
    assert out["found"], case
    assert out["free_time_starts"] == starts, case
    assert out["last_free_day"] == lfd, case
    assert out["total_usd"] == total, case


@pytest.mark.parametrize("case, discharge, pickup, starts, lfd, total", MAHER)
def test_maher_to_the_cent(case, discharge, pickup, starts, lfd, total):
    out = _run("nynj", discharge, pickup)
    assert out["found"], case
    assert out["free_time_starts"] == starts, case
    assert out["last_free_day"] == lfd, case
    assert out["total_usd"] == total, case


def test_breakdown_adds_up_to_the_total():
    for port, discharge, pickup in [
        ("hou", "2026-06-29T07:40:00-05:00", date(2026, 7, 20)),
        ("nynj", "2026-06-28T15:00:00-04:00", date(2026, 7, 14)),
    ]:
        out = _run(port, discharge, pickup)
        lines = out["breakdown"]
        assert all(Decimal(b["amount_usd"]) == b["days"] * Decimal(b["rate_usd"]) for b in lines)
        assert sum(Decimal(b["amount_usd"]) for b in lines) == Decimal(out["total_usd"])


def test_pickup_on_or_before_the_last_free_day_costs_nothing():
    out = _run("nynj", "2026-06-28T15:00:00-04:00", date(2026, 7, 1))
    assert out["days_after_free_time"] == 0 and out["total_usd"] == "0.00"


def test_gate_out_stops_the_clock():
    # Picked up July 3 (1 day over), asked about July 10: only 1 day is charged.
    out = _run(
        "nynj",
        "2026-06-28T15:00:00-04:00",
        date(2026, 7, 10),
        gate_out_at="2026-07-03T10:00:00-04:00",
    )
    assert out["total_usd"] == "222.00"


def test_sizes():
    assert [_size(e) for e in ("20GP", "20RF", "40GP", "40HC", "45G1")] == [
        "20",
        "20",
        "40",
        "40",
        "40",
    ]


def test_each_terminal_states_what_it_does_not_apply():
    hou = _run("hou", "2026-06-29T07:40:00-05:00", date(2026, 7, 6))["limits"]
    nynj = _run("nynj", "2026-06-28T15:00:00-04:00", date(2026, 7, 6))["limits"]
    assert any("customs exam" in x for x in hou)
    assert any("Excessive Import Dwell Fee" in x for x in hou)
    assert any("carrier's own demurrage terms instead" in x for x in nynj)
    assert any("8:00 a.m. is assumed" in x for x in nynj)
