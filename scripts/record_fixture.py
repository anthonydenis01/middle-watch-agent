#!/usr/bin/env python3
"""Record a small real aisstream sample for the tests (run once the key is in .env).

    python scripts/record_fixture.py --minutes 2

Runs the real collector for N minutes into a temp folder, then keeps a few
PositionReport and ShipStaticData lines for cargo ships and writes them to
tests/fixtures/aisstream_recorded.jsonl. The API key is never written anywhere.
"""

from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=2)
    ap.add_argument("--keep", type=int, default=40, help="lines to keep")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        rc = subprocess.call([sys.executable, "-m", "collector", "--minutes", str(args.minutes),
                              "--out", str(Path(tmp) / "raw")], cwd=ROOT)
        if rc:
            return rc
        lines = []
        for p in sorted(Path(tmp).rglob("*.jsonl*")):
            opener = gzip.open if p.suffix == ".gz" else open
            with opener(p, "rt", encoding="utf-8") as f:  # type: ignore[operator]
                lines += [json.loads(x) for x in f if x.strip()]
    cargo = {o["m"]["MetaData"]["MMSI"] for o in lines
             if o.get("m", {}).get("MessageType") == "ShipStaticData"
             and 70 <= int(o["m"]["Message"]["ShipStaticData"].get("Type") or 0) <= 79}
    keep = [o for o in lines if o.get("m", {}).get("MetaData", {}).get("MMSI") in cargo]
    keep = keep[: args.keep]
    out = ROOT / "tests" / "fixtures" / "aisstream_recorded.jsonl"
    out.write_text("".join(json.dumps(o, separators=(",", ":")) + "\n" for o in keep))
    print(f"kept {len(keep)} lines from {len(cargo)} cargo ships -> {out}")
    print("Now label it in tests/fixtures/README.md with the date it was recorded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
