"""The websocket loop.

Rules from aisstream.io we respect here (terms checked 26/10/2026):
- ONE connection (they allow 3 per account and per IP; we never need more).
- Send the subscription within 3 seconds of connecting, or they close the socket.
- At most one subscription update per second. We send exactly one per connection.
- permessage-deflate on (bandwidth limits apply to uncompressed connections).
- No replay: anything we miss while disconnected is gone, so reconnect fast with
  exponential backoff and write every message to disk before doing anything else.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import websockets

from mw.config import Config
from mw.geo import Port

from .health import Health
from .sink import HourlyFileSink

log = logging.getLogger("collector")


def build_subscription(api_key: str, ports: dict[str, Port],
                       message_types: list[str]) -> dict[str, Any]:
    boxes = [
        [[p.watch["lat_min"], p.watch["lon_min"]], [p.watch["lat_max"], p.watch["lon_max"]]]
        for p in ports.values()
    ]
    return {"APIKey": api_key, "BoundingBoxes": boxes, "FilterMessageTypes": message_types}


def wrap(raw: str | bytes, rx: datetime) -> str:
    """One output line: receive time plus the message as sent. Unparseable input is kept
    verbatim under "raw" rather than dropped."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    try:
        msg = json.loads(text)
        return json.dumps({"rx": rx.isoformat(), "m": msg}, separators=(",", ":"))
    except json.JSONDecodeError:
        return json.dumps({"rx": rx.isoformat(), "raw": text}, separators=(",", ":"))


def backoff_delay(attempt: int, initial: float, maximum: float) -> float:
    """Exponential backoff with full jitter: 2, 4, 8 ... seconds, capped, randomised so a
    fleet of clients would not reconnect in lockstep."""
    cap = min(maximum, initial * (2 ** attempt))
    return random.uniform(cap / 2, cap)


Connect = Callable[..., Any]


async def run(api_key: str, cfg: Config, ports: dict[str, Port], sink: HourlyFileSink,
              health: Health, *, stop: asyncio.Event | None = None,
              connect: Connect = websockets.connect,
              on_minute: Callable[[], Awaitable[None] | None] | None = None) -> None:
    src = cfg.sources["aisstream"]
    sub = build_subscription(api_key, ports, src["message_types"])
    stop = stop or asyncio.Event()
    attempt = 0
    ticker = asyncio.create_task(_minute_ticker(health, stop, on_minute))
    try:
        while not stop.is_set():
            try:
                async with connect(src["url"], compression="deflate", open_timeout=10,
                                   ping_interval=20, ping_timeout=20,
                                   max_size=2**20) as ws:
                    await asyncio.wait_for(ws.send(json.dumps(sub)),
                                           timeout=src["subscribe_within_seconds"])
                    health.connected_since = datetime.now(UTC)
                    log.info("connected, subscription sent for %d boxes",
                             len(sub["BoundingBoxes"]))
                    received_any = False
                    while not stop.is_set():
                        raw = await asyncio.wait_for(ws.recv(),
                                                     timeout=src["idle_timeout_seconds"])
                        now = datetime.now(UTC)
                        sink.write(wrap(raw, now), now)  # persist first
                        health.touch(now)
                        if not received_any:
                            received_any = True
                            attempt = 0  # a working connection resets the backoff
                            _note_confirmation(raw, health)
            except (TimeoutError, OSError, websockets.WebSocketException) as exc:
                health.last_error = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("connection lost: %s", health.last_error)
            if stop.is_set():
                break
            health.reconnects += 1
            delay = backoff_delay(attempt, src["backoff_initial_seconds"],
                                  src["backoff_max_seconds"])
            attempt += 1
            log.info("reconnecting in %.1fs (attempt %d)", delay, attempt)
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass
    finally:
        ticker.cancel()
        sink.close()
        health.write()


def _note_confirmation(raw: str | bytes, health: Health) -> None:
    try:
        msg = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return
    if msg.get("MessageType") == "SubscriptionConfirmation":
        health.compression_enabled = bool(msg.get("Message", {}).get("CompressionEnabled"))
        if not health.compression_enabled:
            log.warning("server reports compression disabled")
    elif "error" in msg:
        health.last_error = str(msg.get("error"))[:300]
        log.error("server error: %s", health.last_error)


async def _minute_ticker(health: Health, stop: asyncio.Event,
                         on_minute: Callable[[], Awaitable[None] | None] | None) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            pass
        print(health.metric_line(), flush=True)
        health.write()
        if on_minute:
            res = on_minute()
            if asyncio.iscoroutine(res):
                await res
