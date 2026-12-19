"""M5: run the model triage (Claude Haiku 5.5) with a hard money cap (D-055, D-056).

Default: the Claude API, with ANTHROPIC_API_KEY from the environment or the gitignored .env
(the key is never printed). Amazon Bedrock stays an option: --provider bedrock (D-056: a new
AWS account on the free plan cannot use Claude on Bedrock).

Steps, in this order, each a separate command:
  python scripts/run_model_triage.py --check              no call: model, key found?
  python scripts/run_model_triage.py --set demo --first 3  3 demo emails: measures the real cost
  python scripts/run_model_triage.py --set heldout_v2      once: V01 to V35, Anthony's labels
  python scripts/run_model_triage.py --set demo            the 31 demo emails, demo key

Money: every call's cost is added to runs/model_spend.json. Before each call the worst case
(the prompt plus MAX_TOKENS of output) is added to the total; past the cap (--cap, default
$5.00, for all runs together) the run stops before calling. Prices are ESTIMATE (list price).
The model labels only: nothing is sent, the agent has no send tool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_heldout_v2 as v2  # noqa: E402

from mw.config import load_config  # noqa: E402
from mw.inbox_agent import INBOX_DIR, Directory, _read_json, triage  # noqa: E402
from mw.model_triage import (  # noqa: E402
    EFFORT,
    MAX_TOKENS,
    MODEL_VERSION,
    PROMPT_SHA256,
    BudgetStop,
    ModelDecider,
)

RUNS = ROOT / "runs"
LEDGER = RUNS / "model_spend.json"
# The instructions frozen before the one held-out v2 run (D-055). Any change refuses the run.
FROZEN_PROMPT_SHA256 = "fa76868ef07f07e915b754d1d5eca6a9168f4ed86ffa3e7e5d82cf5216fc8262"
FIELDS = ("tag", "priority", "action")
API_MODEL = "claude-haiku-5-5"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT).stdout.strip()


def _ledger() -> dict[str, Any]:
    if LEDGER.exists():
        data: dict[str, Any] = json.loads(LEDGER.read_text(encoding="utf-8"))
        return data
    return {"label": "ESTIMATE, list prices x tokens reported by the API", "total_usd": 0.0,
            "runs": []}


def _model_cfg() -> tuple[str, str]:
    cfg = load_config()
    return cfg.model["model_id"], cfg.model.get("region", "us-east-1")


def _api_key() -> str:
    """ANTHROPIC_API_KEY from the environment, else from the .env file. Never printed."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY":
                key = value.strip().strip('"').strip("'")
    return key


def check(provider: str) -> int:
    if provider == "anthropic":
        print(f"model {API_MODEL}, Claude API, effort {EFFORT}, max_tokens {MAX_TOKENS}")
        print(f"prompt {MODEL_VERSION} sha256 {PROMPT_SHA256[:12]}, "
              f"frozen {FROZEN_PROMPT_SHA256[:12]}")
        print(f"spent so far ${_ledger()['total_usd']:.4f} (ESTIMATE)")
        try:
            import anthropic  # noqa: F401
        except ImportError:
            print("anthropic missing: run  pip install -e .[aws]")
            return 1
        ok = bool(_api_key())
        print("Claude API key found: " + ("yes" if ok else "NO (add ANTHROPIC_API_KEY to .env)"))
        return 0 if ok else 1
    model_id, region = _model_cfg()
    print(f"model {model_id}, region {region}, effort {EFFORT}, max_tokens {MAX_TOKENS}")
    print(f"prompt {MODEL_VERSION} sha256 {PROMPT_SHA256[:12]}, frozen {FROZEN_PROMPT_SHA256[:12]}")
    led = _ledger()
    print(f"spent so far ${led['total_usd']:.4f} (ESTIMATE)")
    try:
        import boto3
    except ImportError:
        print("boto3 missing: run  pip install -e .[aws]")
        return 1
    try:
        import anthropic  # noqa: F401
    except ImportError:
        print("anthropic missing: run  pip install -e .[aws]")
        return 1
    creds = boto3.Session().get_credentials()
    print("AWS login found: " + ("yes" if creds else "NO (run aws configure or aws sso login)"))
    return 0 if creds else 1


def _emails(which: str) -> list[dict[str, Any]]:
    if which == "demo":
        emails: list[dict[str, Any]] = _read_json(INBOX_DIR / "synthetic_emails.json")["emails"]
        return emails
    data = _read_json(v2.HELD / "emails.json")["emails"]
    labelled = set(v2._truth())
    return [e for e in data if e["email_id"] in labelled]


def _demo_score(results: list[dict[str, Any]]) -> list[str]:
    key = {a["email_id"]: a for a in _read_json(ROOT / "eval" / "inbox_answer_key.json")["answers"]}
    n = len(results)
    out = [f"{MODEL_VERSION} vs the demo key ({n} emails):"]
    for f in FIELDS:
        ok = sum(r[f] == (key[r["email_id"]]["tags"][0] if f == "tag" else
                          key[r["email_id"]][f]) for r in results)
        out.append(f"  {f:<10} {ok}/{n}")
    for r in results:
        k = key[r["email_id"]]
        want = {"tag": k["tags"][0], "priority": k["priority"], "action": k["action"]}
        miss = [f"{f} {r[f]} vs {want[f]}" for f in FIELDS if r[f] != want[f]]
        if miss:
            out.append(f"  miss {r['email_id']}: " + "; ".join(miss))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--set", choices=("demo", "heldout_v2"))
    ap.add_argument("--first", type=int, default=0, help="only the first N emails (demo only)")
    ap.add_argument("--cap", type=float, default=5.00, help="USD for all runs together")
    ap.add_argument("--provider", choices=("anthropic", "bedrock"), default="anthropic")
    ap.add_argument("--endpoint", choices=("mantle", "runtime"), default="mantle",
                    help="Bedrock Messages endpoint (mantle) or classic InvokeModel (runtime)")
    ap.add_argument("--model-id", default="", help="override config/model.yml model_id")
    a = ap.parse_args()
    if a.check:
        return check(a.provider)
    if not a.set:
        ap.error("give --check or --set")
    out_file = RUNS / f"model_{a.set}_{MODEL_VERSION}{f'_first{a.first}' if a.first else ''}.json"
    if a.set == "heldout_v2":
        problems = []
        if a.first:
            problems.append("held-out v2 runs whole, once")
        if PROMPT_SHA256 != FROZEN_PROMPT_SHA256:
            problems.append("the model instructions differ from the frozen ones")
        if _git("status", "--porcelain", "--", "mw/", "inbox/", "scripts/run_model_triage.py"):
            problems.append("uncommitted changes in the agent: commit first, the run records it")
        if out_file.exists():
            problems.append(f"{out_file.name} exists: one run per version")
        # Git on Windows may check the file out with CRLF line endings: hash it with LF, as
        # committed. Any other change still refuses.
        raw = (v2.HELD / "emails.json").read_bytes().replace(b"\r\n", b"\n")
        sha = hashlib.sha256(raw).hexdigest()
        if sha != v2.EMAILS_SHA256:
            problems.append("emails.json differs from the file the writer handed over")
        if problems:
            print("Refused: " + "; ".join(problems))
            return 1

    model_id, region = _model_cfg()
    model_id = a.model_id or model_id
    if a.provider == "anthropic":
        from anthropic import Anthropic

        key = _api_key()
        if not key:
            print("No ANTHROPIC_API_KEY in the environment or .env: nothing called.")
            return 1
        model_id = a.model_id or API_MODEL
        client: Any = Anthropic(api_key=key)
        print(f"{model_id} on the Claude API")
    elif a.endpoint == "runtime":
        from anthropic import AnthropicBedrock

        client = AnthropicBedrock(aws_region=region)
    else:
        from anthropic import AnthropicBedrockMantle

        client = AnthropicBedrockMantle(aws_region=region)
    if a.provider == "bedrock":
        print(f"{model_id} on Bedrock {a.endpoint}, {region}")
    led = _ledger()
    decider = ModelDecider(client, model_id,
                           cap_usd=a.cap - led["total_usd"])
    emails = _emails(a.set)
    if a.first:
        emails = emails[: a.first]
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    shipments = {
        s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]
    }
    ais = _read_json(INBOX_DIR / "vessel_positions.json")
    tariffs = _read_json(INBOX_DIR / "tariffs.json")
    results: list[dict[str, Any]] = []
    stopped = ""
    try:
        for e in emails:
            results.append(triage(e, book, shipments, ais, tariffs, decide=decider))
    except BudgetStop as exc:
        stopped = str(exc)
    finally:
        led["total_usd"] = round(led["total_usd"] + decider.spent, 6)
        led["runs"].append({
            "when": datetime.now(UTC).isoformat(timespec="seconds"), "set": a.set,
            "first": a.first or None, "model": model_id, "calls": sum(
                1 for c in decider.calls if c.get("called")),
            "cost_usd": round(decider.spent, 6), "stopped": stopped or None,
        })
        LEDGER.write_text(json.dumps(led, indent=1) + "\n", encoding="utf-8")
    called = [c for c in decider.calls if c.get("called")]
    failed = [c["email_id"] for c in decider.calls if c.get("error")]
    tin = sum(c.get("tokens_in", 0) for c in called)
    tout = sum(c.get("tokens_out", 0) for c in called)
    print(f"{len(results)}/{len(emails)} emails, {len(called)} model calls, "
          f"{tin} tokens in, {tout} out, cost ${decider.spent:.4f} "
          f"(ESTIMATE), all runs ${led['total_usd']:.4f} of ${a.cap:.2f}")
    if called:
        per = decider.spent / len(called)
        print(f"per email ${per:.5f}; 35 emails would be about ${per * 35:.3f}")
    if failed:
        print(f"model failed, rules decided: {failed}")
        for c in decider.calls:
            if c.get("error"):
                print(f"  {c['email_id']}: {c['error'][:200]}")
    if stopped:
        print(f"STOPPED at the money cap: {stopped}")
        return 1
    if failed:
        print("No result file written: a run where the model failed is not scored.")
        return 1
    run = {
        "label": f"SYNTHETIC emails ({a.set}), model triage run",
        "agent": MODEL_VERSION, "model": model_id, "provider": a.provider,
        "endpoint": a.endpoint if a.provider == "bedrock" else None, "effort": EFFORT,
        "prompt_sha256": PROMPT_SHA256, "commit": _git("rev-parse", "--short", "HEAD"),
        "cost_usd_estimate": round(decider.spent, 6), "sent": 0,
        "calls": decider.calls, "results": results,
    }
    out_file.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote runs/{out_file.name}")
    if a.set == "heldout_v2":
        lines = v2.score(run)
        lines[0] = lines[0].replace("rules-v2", MODEL_VERSION)
    else:
        lines = _demo_score(results)
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
