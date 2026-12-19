"""The demo inbox with the chosen agent: model-v2 on Claude Haiku 5.5 (D-065).

Runs the 31 SYNTHETIC demo emails once through the same agent the held-out v3 test chose,
and writes the file the site's demo replays:
  runs/2026-06-30_inbox_run_model-v2.json     the run (tags, actions, drafts, final check)
  runs/2026-06-30_inbox_score_model-v2.json   its score on the demo key (not a held-out test)

Run on Anthony's PC only (real model calls never run in the sandbox):
  python scripts/run_demo_model.py            refuses if the run file exists
  python scripts/run_demo_model.py --again    replace it (costs about $0.01 again)

Money: same ledger and cap as every other run (runs/model_spend.json, $5 for all runs).
A failed or refused call is not retried: the rules decide that email and the run lists it.
Nothing is sent: the agent has no send tool.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_model_triage as m5  # noqa: E402
import score_inbox_run  # noqa: E402

from mw.inbox_agent import AGENT_VERSION, build_run  # noqa: E402
from mw.model_triage import (  # noqa: E402
    EFFORT,
    MAX_TOKENS_V2,
    MODEL_V2,
    PROMPT_V2_SHA256,
    BudgetStop,
    ModelDecider,
)

MODEL = "claude-haiku-5-5"
RUN = ROOT / "runs" / "2026-06-30_inbox_run_model-v2.json"
SCORE = ROOT / "runs" / "2026-06-30_inbox_score_model-v2.json"


def build(client: Any, cap_left: float) -> tuple[dict[str, Any], ModelDecider, str]:
    decider = ModelDecider(client, MODEL, cap_usd=cap_left, version=MODEL_V2)
    try:
        run = build_run(decide=decider)
    except BudgetStop as exc:
        return {}, decider, str(exc)
    failed = [c["email_id"] for c in decider.calls if c.get("error")]
    run.update(
        label="SYNTHETIC inbox, agent run: Claude Haiku 5.5 reads, code rules guard",
        agent=f"{MODEL_V2} + {AGENT_VERSION}",
        model=MODEL,
        model_version=MODEL_V2,
        effort=EFFORT,
        max_tokens=MAX_TOKENS_V2,
        prompt_sha256=PROMPT_V2_SHA256,
        model_calls=sum(1 for c in decider.calls if c.get("called")),
        model_failed=failed,
        cost_usd_estimate=round(decider.spent, 6),
        note=(
            "Claude Haiku 5.5 proposes tag, priority and action for each email; code rules guard "
            "it (suspicious mail is never shown to the model, damage and billing always "
            "escalate, a wrong check digit always asks for the number). Vessel positions are "
            "REAL (NOAA AIS), read only up to each email's time. Terminal charges use "
            "published terminal tariffs (REAL, Houston and NY/NJ only); math in code. Drafts "
            "come from fixed templates over those facts, never from the model. Emails the "
            "model could not answer are decided by the rules and listed in model_failed."
        ),
    )
    return run, decider, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--again", action="store_true", help="replace an existing run file")
    ap.add_argument("--cap", type=float, default=5.00, help="USD for all runs together")
    a = ap.parse_args(argv)
    if RUN.exists() and not a.again:
        print(f"Refused: {RUN.name} exists. Use --again to replace it (costs money).")
        return 1
    key = m5._api_key()
    if not key:
        print("No ANTHROPIC_API_KEY in the environment or .env: nothing called.")
        return 1
    from anthropic import Anthropic

    led = m5._ledger()
    run, decider, stopped = build(Anthropic(api_key=key), a.cap - led["total_usd"])
    led["total_usd"] = round(led["total_usd"] + decider.spent, 6)
    led["runs"].append({
        "when": datetime.now(UTC).isoformat(timespec="seconds"), "set": "demo",
        "first": None, "model": MODEL, "calls": sum(1 for c in decider.calls if c.get("called")),
        "cost_usd": round(decider.spent, 6), "stopped": stopped or None,
    })
    m5.LEDGER.write_text(json.dumps(led, indent=1) + "\n", encoding="utf-8")
    if stopped:
        print(f"STOPPED at the money cap, no run file: {stopped}")
        return 1
    RUN.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(run['results'])} emails, {run['model_calls']} model calls, cost "
          f"${run['cost_usd_estimate']:.4f} (ESTIMATE), all runs ${led['total_usd']:.4f} "
          f"of ${a.cap:.2f}, 0 sent -> runs/{RUN.name}")
    if run["model_failed"]:
        print(f"model failed, the rules decided: {run['model_failed']}")
    return score_inbox_run.main(["--run", str(RUN), "--out", str(SCORE)])


if __name__ == "__main__":
    raise SystemExit(main())
