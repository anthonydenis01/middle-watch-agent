"""Rule logic on constructed inputs. These are NOT real observations: they pin down
edge cases (an ETA moving 30 h, a destination rewritten, a storm polygon) that recorded
data rarely shows on demand."""

from datetime import UTC, date, datetime, timedelta

from detectors import by_mmsi_statics, destination_change, eta_slip, weather
from detectors.destination_change import port_of_destination
from mw.records import Position, Static

DAY = date(2026, 10, 26)
T0 = datetime(2026, 10, 25, 12, tzinfo=UTC)


def st(mmsi, ts, eta=None, dest=None):
    return Static(mmsi=mmsi, ts=ts, name="TEST SHIP", imo=None, ship_type=70,
                  destination=dest, eta=eta, draught=None, length_m=300, source="test")


def test_eta_slip_fires_over_threshold(cfg):
    sts = [st(1, T0, eta=T0 + timedelta(days=3)),
           st(1, T0 + timedelta(hours=20), eta=T0 + timedelta(days=3, hours=30))]
    sig = eta_slip.detect(DAY, by_mmsi_statics(sts), cfg, {1: "lalb"})
    assert len(sig) == 1 and sig[0].evidence["slip_hours"] == 30.0


def test_eta_slip_ignores_small_or_earlier(cfg):
    sts = [st(1, T0, eta=T0 + timedelta(days=3)),
           st(1, T0 + timedelta(hours=20), eta=T0 + timedelta(days=3, hours=5)),
           st(2, T0, eta=T0 + timedelta(days=3)),
           st(2, T0 + timedelta(hours=20), eta=T0 + timedelta(days=2))]
    assert eta_slip.detect(DAY, by_mmsi_statics(sts), cfg, {}) == []


def test_destination_aliases(ports):
    assert port_of_destination("USLAX>CNSHA", ports) is None   # leaving LA for Shanghai
    assert port_of_destination("CNSHA>USLAX", ports) == "lalb"
    assert port_of_destination("LONG BEACH CA", ports) == "lalb"
    assert port_of_destination("US HOU", ports) == "hou"
    assert port_of_destination("LA SPEZIA", ports) is None      # short alias trap
    assert port_of_destination("NEWARK", ports) == "nynj"


def test_destination_change_only_when_port_changes(cfg, ports):
    same = [st(1, T0, dest="USLAX"), st(1, T0 + timedelta(hours=20), dest="US LAX")]
    moved = [st(2, T0, dest="USLAX"), st(2, T0 + timedelta(hours=20), dest="USOAK")]
    sig = destination_change.detect(DAY, by_mmsi_statics(same + moved), ports, cfg)
    assert [s.mmsi for s in sig] == [2]
    assert sig[0].evidence["port_previous"] == "lalb" and sig[0].evidence["port_now"] is None


def test_weather_inside_and_ahead(cfg):
    box = {"type": "Polygon", "coordinates": [[[-118.4, 33.5], [-118.2, 33.5], [-118.2, 33.6],
                                               [-118.4, 33.6], [-118.4, 33.5]]]}
    alert = {"id": "x", "geometry": box, "properties": {"event": "Gale Warning", "id": "x"}}
    ts = datetime(2026, 10, 26, 6, tzinfo=UTC)
    inside = Position(1, ts, 33.55, -118.3, 0.2, 10.0, None, 1, "test")
    # 20 nm south, steaming north at 12 kn: inside the box in under 2 h.
    ahead = Position(2, ts, 33.25, -118.3, 12.0, 0.0, None, 0, "test")
    away = Position(3, ts, 33.25, -118.3, 12.0, 180.0, None, 0, "test")
    tracks = {1: [(inside, "lalb")], 2: [(ahead, "lalb")], 3: [(away, "lalb")]}
    sig = {s.mmsi: s for s in weather.detect(DAY, tracks, [alert], cfg)}
    assert sig[1].evidence["inside_alert_area"] is True
    assert sig[2].evidence["inside_alert_area"] is False
    assert 3 not in sig
