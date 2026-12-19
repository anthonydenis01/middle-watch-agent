"""The brief without a model: one or two plain sentences per incident, built only from
the stored evidence. This is also the reference the model's sentences are checked
against, and what ships when the model is off, slow, wrong or unreachable."""

from __future__ import annotations

from datetime import datetime

from mw.records import Incident, Signal


def _when(iso: str | None) -> str:
    if not iso:
        return "unknown time"
    dt = datetime.fromisoformat(iso)
    return dt.strftime("%d %b %H:%M UTC")


def _clause(s: Signal, port_names: dict[str, str]) -> str:
    """A verb phrase with no subject, so clauses can be joined after the ship's name."""
    e = s.evidence
    port = port_names.get(s.port or "", s.port or "its port")
    if s.kind == "eta_slip":
        return (f"pushed its broadcast ETA {e['slip_hours']:.1f} h later, from "
                f"{_when(e['eta_previous'])} to {_when(e['eta_now'])}")
    if s.kind == "anchor_queue":
        least = "at least " if e.get("wait_started_before_data") else ""
        tail = ", and is still there" if e.get("still_waiting_at_day_end") else ""
        return (f"has waited {least}{e['hours_waited']:.1f} h at anchor off {port} since "
                f"{_when(e['anchored_since'])}{tail}")
    if s.kind == "destination_change":
        return (f"changed its broadcast destination from \"{e['destination_previous']}\" "
                f"to \"{e['destination_now']}\"")
    if s.kind == "weather":
        if e.get("inside_alert_area"):
            return f"is inside an active NWS {e['event']} area"
        return (f"is heading into an active NWS {e['event']} area, within "
                f"{e['lookahead_hours']:.0f} h on its current course and speed")
    return s.kind


def sentence(inc: Incident, port_names: dict[str, str]) -> str:
    name = inc.name or f"MMSI {inc.mmsi}"
    text = f"{name} {_clause(inc.signals[0], port_names)}."
    rest = [_clause(s, port_names) for s in inc.signals[1:]]
    if rest:
        text += " It also " + "; and ".join(rest) + "."
    return text
