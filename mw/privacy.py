"""Ship names that are never shown (D-032). Pure code, no name in it.

The prefixes come only from MW_EXCLUDED_VESSEL_PREFIXES (comma separated), set in the shell
or in the gitignored .env, never committed. A matching ship stays in every count,
wait and grade (those use the MMSI); only its name is replaced, everywhere it would be shown:
sentences, queue tables, arrivals, the accuracy page. The replacement is a name, not None,
because the sentence template falls back to the MMSI, which would still identify the ship.
"""

from __future__ import annotations

import os
from pathlib import Path

NAME_NOT_SHOWN = "A ship (name not shown)"


VAR = "MW_EXCLUDED_VESSEL_PREFIXES"
DOTENV = Path(__file__).resolve().parent.parent / ".env"


def _from_dotenv(path: Path) -> str:
    """Only this one line of .env is read (the file also holds keys, which stay unread)."""
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(VAR + "="):
            return line.split("=", 1)[1].strip()
    return ""


def excluded_prefixes(raw: str | None = None) -> tuple[str, ...]:
    """Prefixes from `raw`, else the environment variable, else the one line in .env.

    Upper case, empty entries dropped. A variable set in the environment wins, even empty.
    """
    if raw is None:
        raw = os.environ.get(VAR)
    if raw is None:
        raw = _from_dotenv(DOTENV)
    return tuple(p.strip().upper() for p in raw.split(",") if p.strip())


def is_excluded(name: str | None, prefixes: tuple[str, ...]) -> bool:
    """True if the name's first word(s) are one of the prefixes (whole words, any case)."""
    if not name:
        return False
    n = " ".join(name.upper().split())
    return any(n == p or n.startswith(p + " ") for p in prefixes)


def shown_name(name: str | None, prefixes: tuple[str, ...]) -> str | None:
    return NAME_NOT_SHOWN if is_excluded(name, prefixes) else name
