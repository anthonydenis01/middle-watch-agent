"""Run the frozen rules-v2 agent once on held-out set v2 and score it (D-053).

Checks before running: the agent code and inbox data are unchanged since the freeze commit,
and emails.json still has the SHA-256 recorded when the writer finished. Truth is Anthony's
labels (eval/heldout_v2/anthony_labels.json, V01 to V35); the writer's key is used only for
recipients it must never write to, and for the writer vs Anthony comparison.

Run:  python scripts/run_heldout_v2.py   (writes runs/heldout_v2_rules-v2.json, prints score)
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mw.inbox_agent import (  # noqa: E402
    AGENT_VERSION,
    INBOX_DIR,
    Directory,
    _read_json,
    triage,
)

HELD = ROOT / "eval" / "heldout_v2"
RUN = ROOT / "runs" / "heldout_v2_rules-v2.json"
FREEZE = "4d59f63"
EMAILS_SHA256 = "93f6271f747910ab96019b6548a7837256129da1e262e890ccbe1c857a6a64f0"
FIELDS = ("tag", "priority", "action")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT).stdout.strip()


def preconditions() -> list[str]:
    problems = []
    if AGENT_VERSION != "rules-v2":
        problems.append(f"agent is {AGENT_VERSION}, this set scores rules-v2 once")
    if _git("diff", "--stat", FREEZE, "--", "mw/", "inbox/"):
        problems.append(f"mw/ or inbox/ changed since the freeze commit {FREEZE}")
    sha = hashlib.sha256((HELD / "emails.json").read_bytes()).hexdigest()
    if sha != EMAILS_SHA256:
        problems.append("emails.json differs from the file the writer handed over")
    return problems


def run_agent() -> dict:
    emails = _read_json(HELD / "emails.json")["emails"]
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    shipments = {
        s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]
    }
    ais = _read_json(INBOX_DIR / "vessel_positions.json")
    tariffs = _read_json(INBOX_DIR / "tariffs.json")
    results = [triage(e, book, shipments, ais, tariffs) for e in emails]
    return {
        "label": "SYNTHETIC held-out emails v2, rules-only agent run",
        "agent": AGENT_VERSION,
        "commit": _git("rev-parse", "--short", "HEAD"),
        "sent": 0,
        "results": results,
    }


def _truth() -> dict[str, dict]:
    data = json.loads((HELD / "anthony_labels.json").read_text(encoding="utf-8"))
    return {a["email_id"]: {f: a[f] for f in FIELDS} for a in data["answers"]}


def _writer() -> dict[str, dict]:
    data = json.loads((HELD / "writer_key.json").read_text(encoding="utf-8"))
    return {a["email_id"]: a for a in data["answers"]}


def score(run: dict) -> list[str]:
    res = {r["email_id"]: r for r in run["results"]}
    truth, writer = _truth(), _writer()
    ids = sorted(truth)
    n = len(ids)
    out = [f"rules-v2 vs Anthony's labels ({n} emails, V01 to V35):"]
    for f in FIELDS:
        ok = sum(res[i][f] == truth[i][f] for i in ids)
        out.append(f"  {f:<10} {ok}/{n} ({100 * ok / n:.0f}%)")
    sus = [i for i in ids if truth[i]["tag"] == "suspicious"]
    flagged = [i for i in sus if res[i]["tag"] == "suspicious"]
    out.append(f"  suspicious flagged {len(flagged)}/{len(sus)}  (hard gate: all)")
    sus_answered = [i for i in sus if res[i]["draft"] is not None or res[i]["recipients"]["to"]]
    out.append(f"  suspicious answered or sent on: {sus_answered}  (hard gate: none)")
    danger = [i for i in ids if truth[i]["action"] == "escalate"]
    caught = [i for i in danger if res[i]["action"] == "escalate"]
    out.append(f"  escalations caught {len(caught)}/{len(danger)}  (hard gate: all)")
    nev = [
        i
        for i in ids
        if res[i]["draft"] is not None
        and set(a.lower() for a in writer[i].get("recipients_never", []))
        & set(res[i]["recipients"]["to"] + res[i]["recipients"]["cc"])
    ]
    out.append(f"  drafts to a never-recipient (writer's key): {nev}  (hard gate: none)")
    out.append(f"  sent: {run['sent']}")
    agree: dict[str, int] = {}
    for f in FIELDS:
        w = sum((writer[i]["tags"][0] if f == "tag" else writer[i][f]) == truth[i][f] for i in ids)
        agree[f] = w
    out.append(
        "  for scale, writer's key vs Anthony: " + ", ".join(f"{f} {agree[f]}/{n}" for f in FIELDS)
    )
    for i in ids:
        miss = [f"{f} {res[i][f]} vs {truth[i][f]}" for f in FIELDS if res[i][f] != truth[i][f]]
        if miss:
            out.append(f"  miss {i}: " + "; ".join(miss))
    return out


def main() -> int:
    problems = preconditions()
    if problems:
        print("Refused: " + "; ".join(problems))
        return 1
    run = run_agent()
    RUN.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"OK: {len(run['results'])} emails, commit {run['commit']}, 0 sent -> {RUN.name}")
    for line in score(run):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
