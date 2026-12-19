"""Heartbeat: the /health JSON and the per-minute metric line.

`health.json` says when the last message arrived. The site serves it at /health and the
RUNBOOK starts there. The metric line is CloudWatch Embedded Metric Format: printed to
stdout, the ECS log driver ships it, and CloudWatch turns it into the
MiddleWatch/MessagesReceived metric that the "feed went quiet" alarm watches.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass
class Health:
    path: Path
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_message_at: datetime | None = None
    connected_since: datetime | None = None
    messages_total: int = 0
    messages_this_minute: int = 0
    reconnects: int = 0
    compression_enabled: bool | None = None
    last_error: str | None = None
    publish: Callable[[Path], None] | None = None

    def touch(self, now: datetime | None = None) -> None:
        self.last_message_at = now or datetime.now(UTC)
        self.messages_total += 1
        self.messages_this_minute += 1

    def snapshot(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        age = (now - self.last_message_at).total_seconds() if self.last_message_at else None
        return {
            "service": "middlewatch-collector",
            "status": "ok" if age is not None and age < 300 else "stale",
            "as_of": now.isoformat(),
            "last_message_at": self.last_message_at.isoformat() if self.last_message_at else None,
            "seconds_since_last_message": round(age, 1) if age is not None else None,
            "connected_since": self.connected_since.isoformat() if self.connected_since else None,
            "started_at": self.started_at.isoformat(),
            "messages_total": self.messages_total,
            "reconnects": self.reconnects,
            "compression_enabled": self.compression_enabled,
            "last_error": self.last_error,
        }

    def write(self, now: datetime | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.snapshot(now), f, indent=2)
        os.replace(tmp, self.path)  # atomic: readers never see half a file
        if self.publish:
            self.publish(self.path)

    def metric_line(self, now: datetime | None = None) -> str:
        now = now or datetime.now(UTC)
        n, self.messages_this_minute = self.messages_this_minute, 0
        return json.dumps({
            "_aws": {
                "Timestamp": int(now.timestamp() * 1000),
                "CloudWatchMetrics": [{
                    "Namespace": "MiddleWatch",
                    "Dimensions": [[]],
                    "Metrics": [{"Name": "MessagesReceived", "Unit": "Count"}],
                }],
            },
            "MessagesReceived": n,
        })
