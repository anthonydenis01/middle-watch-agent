import asyncio
import gzip
import json
from datetime import UTC, datetime

import websockets

from collector.health import Health
from collector.sink import HourlyFileSink, compress_leftovers
from collector.stream import backoff_delay, build_subscription, run, wrap
from tests.conftest import FIXTURES

SAMPLE = (FIXTURES / "aisstream_shape_sample.jsonl").read_text().splitlines()


def test_subscription_shape(ports):
    sub = build_subscription("k", ports, ["PositionReport", "ShipStaticData"])
    assert sub["APIKey"] == "k"
    assert len(sub["BoundingBoxes"]) == len(ports)
    (lat1, lon1), (lat2, lon2) = sub["BoundingBoxes"][0]
    assert lat1 < lat2 and lon1 < lon2 and -90 <= lat1 <= 90  # latitude first


def test_sink_rotates_and_gzips(tmp_path):
    closed = []
    sink = HourlyFileSink(tmp_path, on_closed=closed.append)
    sink.write("a", datetime(2026, 10, 26, 10, 59, tzinfo=UTC))
    sink.write("b", datetime(2026, 10, 26, 11, 0, tzinfo=UTC))
    assert len(closed) == 1 and closed[0].name == "10.jsonl.gz"
    assert gzip.open(closed[0], "rt").read() == "a\n"
    sink.close()
    assert (tmp_path / "2026-10-26" / "11.jsonl.gz").exists()


def test_leftover_hour_is_compressed(tmp_path):
    d = tmp_path / "2026-10-26"
    d.mkdir()
    (d / "09.jsonl").write_text("x\n")
    assert [p.name for p in compress_leftovers(tmp_path)] == ["09.jsonl.gz"]


def test_wrap_keeps_unparseable():
    rx = datetime(2026, 1, 1, tzinfo=UTC)
    assert json.loads(wrap(b'{"a":1}', rx))["m"] == {"a": 1}
    assert json.loads(wrap("not json", rx))["raw"] == "not json"


def test_backoff_grows_and_caps():
    assert 1 <= backoff_delay(0, 2, 300) <= 2
    assert 150 <= backoff_delay(20, 2, 300) <= 300


class FakeWS:
    """Plays recorded lines, then drops the connection like a flaky network."""

    def __init__(self, lines, log, on_empty=None):
        self.lines, self.log, self.on_empty = list(lines), log, on_empty

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send(self, msg):
        self.log.append(("send", json.loads(msg)))

    async def recv(self):
        if self.lines:
            return self.lines.pop(0).encode()
        if self.on_empty:
            self.on_empty()
        raise websockets.ConnectionClosedError(None, None)


def test_run_persists_then_reconnects(tmp_path, cfg, ports, monkeypatch):
    monkeypatch.setattr("collector.stream.backoff_delay", lambda *a: 0.01)
    log, connects = [], []
    confirmation = json.dumps({"MessageType": "SubscriptionConfirmation",
                               "Message": {"CompressionEnabled": True}})
    payload = [confirmation] + [json.dumps(json.loads(line)["m"]) for line in SAMPLE]

    stop = asyncio.Event()

    def connect(url, **kw):
        connects.append(kw)
        return FakeWS(payload, log, on_empty=stop.set if len(connects) >= 2 else None)

    sink = HourlyFileSink(tmp_path / "raw")
    health = Health(path=tmp_path / "health.json")
    asyncio.run(asyncio.wait_for(run("secret", cfg, ports, sink, health, stop=stop,
                                     connect=connect), 5))
    assert connects[0]["compression"] == "deflate"
    assert log[0][0] == "send" and log[0][1]["APIKey"] == "secret"
    assert sink.lines_written == 2 * len(payload)
    assert health.compression_enabled is True and health.reconnects >= 1
    snap = json.loads((tmp_path / "health.json").read_text())
    assert snap["messages_total"] == 2 * len(payload)
    assert "secret" not in (tmp_path / "health.json").read_text()


def test_metric_line_is_emf(tmp_path):
    h = Health(path=tmp_path / "h.json")
    h.touch()
    m = json.loads(h.metric_line())
    assert m["MessagesReceived"] == 1
    assert m["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "MiddleWatch"
