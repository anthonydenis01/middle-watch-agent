"""Record types that flow between the stages.

Positions and statics are what the pipeline decodes. Signals are what detectors emit.
Incidents are signals grouped per vessel per day, with the root cause first.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Position:
    mmsi: int
    ts: datetime
    lat: float
    lon: float
    sog: float | None
    cog: float | None
    heading: float | None
    nav_status: int | None
    source: str  # "aisstream" or "noaa"


@dataclass(frozen=True)
class Static:
    mmsi: int
    ts: datetime
    name: str | None
    imo: str | None
    ship_type: int | None
    destination: str | None
    eta: datetime | None
    draught: float | None
    length_m: float | None
    source: str


@dataclass
class Signal:
    """One detector firing on one vessel. `evidence` holds only stored fields."""

    kind: str
    mmsi: int
    port: str | None
    magnitude: float  # 0..1, how far past the threshold
    evidence: dict[str, Any]
    observed_at: datetime

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["observed_at"] = self.observed_at.isoformat()
        return d


@dataclass
class Incident:
    day: str
    mmsi: int
    name: str | None
    port: str | None
    primary: str
    signals: list[Signal]
    severity: int
    drivers: list[str] = field(default_factory=list)
    sentence: str = ""
    sentence_source: str = "template"  # "template" or the model id

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "mmsi": self.mmsi,
            "name": self.name,
            "port": self.port,
            "primary": self.primary,
            "kinds": [s.kind for s in self.signals],
            "severity": self.severity,
            "drivers": self.drivers,
            "sentence": self.sentence,
            "sentence_source": self.sentence_source,
            "signals": [s.to_dict() for s in self.signals],
        }
