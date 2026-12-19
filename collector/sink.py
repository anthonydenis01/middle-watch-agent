"""Where raw messages go: one JSON line per message, one file per UTC hour.

The open hour is a plain .jsonl file, flushed on every line so a crash loses at most
the line being written. When the hour rolls over the file is gzipped and handed to
`on_closed` (in AWS that uploads it to S3). Nothing here parses or filters: the
pipeline does that later, from the files, so a bug downstream never loses data.
"""

from __future__ import annotations

import gzip
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO


def hour_path(root: Path, ts: datetime) -> Path:
    ts = ts.astimezone(UTC)
    return root / ts.strftime("%Y-%m-%d") / f"{ts:%H}.jsonl"


class HourlyFileSink:
    def __init__(self, root: Path, on_closed: Callable[[Path], None] | None = None) -> None:
        self.root = Path(root)
        self.on_closed = on_closed
        self._path: Path | None = None
        self._fh: IO[str] | None = None
        self.lines_written = 0

    def write(self, line: str, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        path = hour_path(self.root, now)
        if path != self._path:
            self._rotate(path)
        assert self._fh is not None
        self._fh.write(line.rstrip("\n") + "\n")
        self._fh.flush()
        self.lines_written += 1

    def _rotate(self, new_path: Path) -> None:
        self.close()
        new_path.parent.mkdir(parents=True, exist_ok=True)
        self._path = new_path
        self._fh = open(new_path, "a", encoding="utf-8")  # noqa: SIM115

    def close(self) -> None:
        if self._fh is None or self._path is None:
            return
        self._fh.close()
        closed = compress(self._path)
        self._fh, self._path = None, None
        if self.on_closed:
            self.on_closed(closed)


def compress(path: Path) -> Path:
    """Gzip `path` next to itself, appending if a .gz for that hour already exists
    (a restart inside the same hour). Concatenated gzip members are valid gzip."""
    gz = path.with_suffix(".jsonl.gz")
    with open(path, "rb") as src, gzip.open(gz, "ab") as dst:
        shutil.copyfileobj(src, dst)
    path.unlink()
    return gz


def compress_leftovers(root: Path, keep: Path | None = None) -> list[Path]:
    """After a crash, an hour file may be left uncompressed. Close those out."""
    done = []
    for p in sorted(Path(root).glob("*/*.jsonl")):
        if keep is not None and p == keep:
            continue
        done.append(compress(p))
    return done
