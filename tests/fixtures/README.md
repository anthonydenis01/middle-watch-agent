# Test fixtures

These are **samples for unit tests, not a benchmark**. Nothing here is used to claim accuracy.

| File | What it is | Real? |
|---|---|---|
| `noaa_houston_2026-06-27_30.csv` | NOAA MarineCadastre AIS rows for 3 cargo ships near Houston, 27 to 30 June 2026, thinned to one row per ship per 10 minutes. HMM NABI waits at the Galveston anchorage; UBC SALERNO and SEASTAR TROJAN arrive. | Yes, recorded public data, unmodified apart from thinning. |
| `aisstream_shape_sample.jsonl` | Three lines in the exact shape the collector writes (`{"rx":..., "m": <aisstream message>}`). The positions and ship details are copied from the real NOAA rows above; the envelope follows aisstream.io's documented schema. | Values real, envelope reconstructed. Replace with a true recording: `python scripts/record_fixture.py --minutes 2` once `AISSTREAM_API_KEY` is in `.env`. |

Edge cases that real data rarely shows on demand (an ETA moving 30 h, a destination change,
an ETA in early January broadcast in late December) are built inside the test files and
labelled there as constructed.
