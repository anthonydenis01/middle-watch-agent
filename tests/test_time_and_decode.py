from datetime import UTC, datetime

from mw.aistime import parse_ts, resolve_eta
from pipeline import decode
from tests.conftest import FIXTURES


def test_parse_ts_formats():
    a = parse_ts("2026-06-27 00:00:04.512345678 +0000 UTC")
    assert a == datetime(2026, 6, 27, 0, 0, 4, 512345, tzinfo=UTC)
    assert parse_ts("2026-06-28 00:00:01") == datetime(2026, 6, 28, 0, 0, 1, tzinfo=UTC)
    assert parse_ts("2026-06-28T00:00:01+00:00").tzinfo is not None


def test_eta_year_wraps_and_sentinels():
    # Constructed: an ETA of 3 Jan broadcast on 30 Dec belongs to next year.
    obs = datetime(2026, 12, 30, 12, tzinfo=UTC)
    assert resolve_eta(1, 3, 8, 0, obs) == datetime(2027, 1, 3, 8, tzinfo=UTC)
    assert resolve_eta(0, 0, 24, 60, obs) is None          # AIS "not available"
    assert resolve_eta(6, 1, 0, 0, obs) is None            # absurdly far away
    assert resolve_eta(12, 31, 24, 60, obs) == datetime(2026, 12, 31, tzinfo=UTC)


def test_decode_aisstream_shape_sample():
    recs = [decode.decode_aisstream(o) for o in
            decode.read_collector_files([FIXTURES / "aisstream_shape_sample.jsonl"])]
    pos1, pos2, st = recs
    assert pos1.mmsi == 212205000 and abs(pos1.lat - 29.34502) < 1e-9 and pos1.sog == 16.7
    assert pos2.heading is None  # 511 means not available
    assert st.name == "UBC SALERNO" and st.destination == "US HOU"
    assert st.ship_type == 70 and st.length_m == 181
    assert st.eta == datetime(2026, 6, 30, 2, 0, tzinfo=UTC)


def test_decode_noaa_rows():
    rows = list(decode.open_noaa_csv(FIXTURES / "noaa_houston_2026-06-27_30.csv"))
    pos, st = decode.decode_noaa_row(rows[0])
    assert pos.source == "noaa" and pos.mmsi == 212205000
    assert st.imo == "9652519" and st.ship_type == 70 and st.eta is None


def test_bad_positions_dropped():
    o = {"m": {"MessageType": "PositionReport", "MetaData": {"MMSI": 1, "time_utc":
         "2026-06-27 00:00:00 +0000 UTC"}, "Message": {"PositionReport": {
         "Latitude": 91, "Longitude": 0, "Sog": 102.3, "Valid": True}}}}
    assert decode.decode_aisstream(o) is None
