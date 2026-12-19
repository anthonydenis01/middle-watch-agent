"""Terminal free time and terminal charges from a published marine terminal tariff. Pure code.

The model never does this math (D-043). Inputs: the terminal tariff (inbox/tariffs.json, REAL),
the shipment's port, size and discharge time, and the day the box leaves (pickup). Output: when
free time starts, the last free day, the days past free time per tier, any extra fee, and the
total, with the tariff it came from. Money is counted in whole cents (Decimal), never floats.

What this is not: the ocean carrier's free time, demurrage or detention. Those are separate
charges in the carrier's own tariff or the customer's contract, and are not looked up here; a
per-container lookup comes later. Detention (the carrier's equipment outside the terminal) is
never in a terminal tariff, so a detention question gets no amount.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

LIMITS = [
    "Terminal charges under the published terminal tariff. The carrier's own free time and "
    "charges are separate and are not looked up.",
    "Holidays and unplanned gate closures are not loaded.",
]


def _money(d: Decimal) -> str:
    return f"${d:,.2f}"


def _size(equipment: str) -> str:
    """'20GP' -> '20'; '40GP', '40HC', '45..' -> '40' (the tariffs' '40 ft or greater')."""
    return "20" if equipment.startswith("20") else "40"


def free_time_start(discharge: datetime, rule: dict[str, Any], working: list[int]) -> datetime:
    """When terminal free time starts, in the port's local time (the timestamp's offset)."""
    if rule["rule"] == "first_hour_after_discharge":
        start = datetime.combine(discharge.date(), time(rule["hour"], tzinfo=discharge.tzinfo))
        return start if start > discharge else start + timedelta(days=1)
    if rule["rule"] == "gate_opening_on_a_working_day":
        # Maher, Section IV.2: free time starts at the gate opening on the first working day
        # after the box lands; a box landed after the gate opened waits for the next working
        # day. So a box landed before the opening on a working day starts that same day.
        opens = time(rule["gate_opens_hour_assumed"], tzinfo=discharge.tzinfo)
        d = discharge.date()
        if not (d.weekday() in working and discharge.timetz() < opens):
            d += timedelta(days=1)
            while d.weekday() not in working:
                d += timedelta(days=1)
        return datetime.combine(d, opens)
    raise ValueError(f"unknown free time rule {rule['rule']}")


def last_free_day(day1: date, free: int, working: list[int] | None) -> date:
    """The last of `free` days counted from day1 (day1 included). Calendar days if working is
    None, else only days whose weekday is in `working`."""
    d = day1
    counted = 0
    while True:
        if working is None or d.weekday() in working:
            counted += 1
            if counted == free:
                return d
        d += timedelta(days=1)


def charges_after(
    lfd: date,
    end: date,
    tiers: list[list[Any]],
    extra_fees: list[dict[str, Any]],
) -> dict[str, Any]:
    """Every calendar day after the last free day up to and including `end`, by tier.
    Tier day numbers count from the first day after free time (day 1)."""
    over = max(0, (end - lfd).days)
    lines = []
    total = Decimal("0.00")
    for first, last, rate in tiers:
        hi = over if last is None else min(last, over)
        days = hi - first + 1
        if days > 0:
            amount = days * Decimal(rate)
            label = f"{first} to {last}" if last else f"{first} onward"
            lines.append(
                {
                    "what": f"Days {label} after free time",
                    "days": days,
                    "rate_usd": str(Decimal(rate)),
                    "amount_usd": str(amount),
                }
            )
            total += amount
    for fee in extra_fees:
        days = over - fee["from_day_after_free_time"] + 1
        if days > 0:
            amount = days * Decimal(fee["rate_usd"])
            lines.append(
                {
                    "what": f"{fee['name']} (from day {fee['from_day_after_free_time']})",
                    "days": days,
                    "rate_usd": str(Decimal(fee["rate_usd"])),
                    "amount_usd": str(amount),
                }
            )
            total += amount
    return {
        "last_free_day": lfd.isoformat(),
        "days_after_free_time": over,
        "breakdown": lines,
        "total_usd": str(total),
    }


def free_time_and_charges(
    tariffs: dict[str, Any],
    shipment: dict[str, Any],
    kind: str,
    end: date,
) -> dict[str, Any]:
    """kind: 'demurrage' (box at the terminal) or 'detention' (carrier equipment outside)."""
    port = shipment["port"]
    base: dict[str, Any] = {
        "tool": "free_time_and_charges",
        "kind": kind,
        "port": port,
        "container_no": shipment["container_no"],
        "end_date": end.isoformat(),
        "source": None,
    }
    if kind == "detention":
        return {
            **base,
            "found": False,
            "text": "Detention is the carrier's charge for its equipment outside the terminal; "
            "terminal tariffs do not set it. Not looked up, no amount given.",
        }
    key = tariffs["demo_terminal_by_port"].get(port)
    if key is None:
        reason = tariffs["not_loaded"].get(port, "no terminal tariff on file for this port")
        return {
            **base,
            "found": False,
            "text": f"Terminal tariff not loaded ({reason}). No amount given.",
        }
    t = tariffs["terminals"][key]
    base["terminal"] = t["name"]
    if not shipment["discharge_at"]:
        return {**base, "found": False, "text": "Not discharged yet: free time has not started."}
    discharge = datetime.fromisoformat(shipment["discharge_at"])
    ft = t["free_time"]
    working = ft.get("working_days_assumed") if ft["count"] == "working" else None
    start = free_time_start(discharge, ft["start"], working or [0, 1, 2, 3, 4, 5, 6])
    lfd = last_free_day(start.date(), ft["days"], working)
    if shipment["gate_out_at"]:
        end = min(end, datetime.fromisoformat(shipment["gate_out_at"]).date())
    tiers = t["charges_after_free_time"]["by_size"][_size(shipment["equipment"])]
    result = charges_after(lfd, end, tiers, t["extra_fees"])
    total = Decimal(result["total_usd"])
    days_kind = "working days, Monday to Friday assumed" if working else "calendar days"
    starts = (
        f"at the gate opening on {start.strftime('%a %d %b')}"
        if ft["start"]["rule"] == "gate_opening_on_a_working_day"
        else start.strftime("%a %d %b %H:%M")
    )
    text = (
        f"{t['name']}: terminal free time starts {starts}, "
        f"{ft['days']} free {days_kind}, last free day {lfd.strftime('%a %d %b')}. "
        + (
            f"Until {end.strftime('%a %d %b')}: {result['days_after_free_time']} day(s) past "
            f"free time, {_money(total)} in terminal charges."
            if result["days_after_free_time"]
            else f"Until {end.strftime('%a %d %b')}: no terminal charge."
        )
    )
    return {
        **base,
        "found": True,
        **result,
        "free_time_starts": start.isoformat(),
        "free_days": ft["days"],
        "free_days_count": ft["count"],
        "text": text,
        "source": {"title": t["source"]["title"], "url": t["source"]["url"], "label": "REAL"},
        "limits": LIMITS + t.get("limits", []),
    }
