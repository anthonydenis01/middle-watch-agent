"""Held-out set v3: one run per candidate, scored on Anthony's blind labels (D-064).

Candidates, all frozen before anyone reads the 50 emails:
  rules-v3                     plain code, free
  model-v2 on claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5   same prompt, effort medium
  hybrid (per model)           the model's tag, the rules' action and urgency, P1 if either
                               says P1. Built from the stored model answers: no new call.

Commands, each a separate step, on Anthony's PC (real model calls never run in the sandbox):
  python scripts/run_heldout_v3.py check                          no call: what would run
  python scripts/run_heldout_v3.py rules                          free
  python scripts/run_heldout_v3.py model --model claude-haiku-5-5
  python scripts/run_heldout_v3.py model --model claude-sonnet-5-5
  python scripts/run_heldout_v3.py model --model claude-opus-5-5
  python scripts/run_heldout_v3.py hybrid --model claude-haiku-5-5   (and the other two)
  python scripts/run_heldout_v3.py score                          writes eval/heldout_v3/score.md

Rules of the test (eval/heldout_v3/README.md):
- The agent code and inbox data must be unchanged since the freeze commit, and committed.
- emails.json and writer_key.json must match the SHA-256 taken when the writer handed them over
  (line endings normalized, so a Windows checkout passes and any other change refuses).
- Anthony's labels must be committed before any run; truth is his labels, not the writer's key.
- One run per candidate: an existing result file refuses the run.
- A model call that fails, is refused or is cut short is not retried: the rules decide that
  email and the run counts it. No server side fallback to another model (it would mix models).
- Money: every call's cost (ESTIMATE, list price x tokens) goes to runs/model_spend.json; the
  run stops before a call whose worst case would pass the cap for all runs together.
Nothing is sent: the agent has no send tool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_model_triage as m5  # noqa: E402

from mw.inbox_agent import AGENT_VERSION, INBOX_DIR, Directory, _read_json, triage  # noqa: E402
from mw.model_triage import (  # noqa: E402
    EFFORT,
    MAX_TOKENS_V2,
    MODEL_V2,
    PRICES,
    PROMPT_V2_SHA256,
    BudgetStop,
    ModelDecider,
)

HELD = ROOT / "eval" / "heldout_v3"
RUNS = ROOT / "runs"
LABELS = HELD / "anthony_labels.json"
SCORE = HELD / "score.md"
RULES = "rules-v3"
# Set in the commit that adds the sealed emails: the commit where the candidates froze.
FREEZE = "1081207"
EMAILS_SHA256 = "4c5c3ddd98e7f313f4009961f5bbd49198d97db196467caa50c95bf074fc7a28"
WRITER_SHA256 = "6b2d820485d06a5af60636ec710ef8853cd3cbdd2ada51e7647b8d6e78106379"
FROZEN_PROMPT_V2_SHA256 = "2018cfcf7b54b64be97a34d795f3b2f512a26701fe4aff844e84a0a60380dce9"
MODELS = ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5")
FIELDS = ("tag", "priority", "action")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT).stdout.strip()


def sha_lf(path: Path) -> str:
    """SHA-256 of the file with LF line endings, as committed."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def run_file(kind: str, model: str = "") -> Path:
    if kind == "rules":
        return RUNS / f"heldout_v3_{RULES}.json"
    return RUNS / f"heldout_v3_{kind}_{model}.json"


def preconditions(need_labels: bool = True) -> list[str]:
    problems = []
    if AGENT_VERSION != RULES:
        problems.append(f"agent is {AGENT_VERSION}, this set scores {RULES}")
    if not FREEZE:
        problems.append("no freeze commit recorded yet")
    elif not _git("rev-parse", "--verify", "--quiet", f"{FREEZE}^{{commit}}"):
        # A failed git diff prints nothing, which would read as "unchanged" (public copy).
        problems.append(f"the freeze commit {FREEZE} is not in this repository's history")
    elif _git("diff", "--stat", FREEZE, "--", "mw/", "inbox/"):
        problems.append(f"mw/ or inbox/ changed since the freeze commit {FREEZE}")
    if _git("status", "--porcelain", "--", "mw/", "inbox/", "scripts/run_heldout_v3.py"):
        problems.append("uncommitted changes in the agent: commit first, the run records it")
    if PROMPT_V2_SHA256 != FROZEN_PROMPT_V2_SHA256:
        problems.append("the model-v2 instructions differ from the frozen ones")
    for name, want in (("emails.json", EMAILS_SHA256), ("writer_key.json", WRITER_SHA256)):
        path = HELD / name
        if not path.exists() or sha_lf(path) != want:
            problems.append(f"{name} differs from the file the writer handed over")
    if need_labels:
        if not LABELS.exists() or not _git("ls-files", str(LABELS.relative_to(ROOT))):
            problems.append("Anthony's labels are not committed yet")
        elif _git("status", "--porcelain", "--", str(LABELS.relative_to(ROOT))):
            problems.append("Anthony's labels changed after they were committed")
    return problems


def _world() -> tuple[Directory, dict[str, Any], dict[str, Any], dict[str, Any]]:
    book = Directory(_read_json(INBOX_DIR / "directory.json"))
    shipments = {
        s["container_no"]: s for s in _read_json(INBOX_DIR / "shipments.json")["shipments"]
    }
    return (book, shipments, _read_json(INBOX_DIR / "vessel_positions.json"),
            _read_json(INBOX_DIR / "tariffs.json"))


def emails() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = _read_json(HELD / "emails.json")["emails"]
    return data


def _write(path: Path, run: dict[str, Any]) -> None:
    path.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote runs/{path.name}")


def run_rules() -> dict[str, Any]:
    world = _world()
    return {
        "label": "SYNTHETIC held-out emails v3, rules-only agent run",
        "candidate": RULES, "model": None, "commit": _git("rev-parse", "--short", "HEAD"),
        "sent": 0, "results": [triage(e, *world) for e in emails()],
    }


def run_model(client: Any, model: str, cap_left: float) -> tuple[dict[str, Any], str]:
    """Every email once. A failed call is counted, the rules decide it. Returns (run, stop)."""
    world = _world()
    decider = ModelDecider(client, model, cap_usd=cap_left, version=MODEL_V2)
    results: list[dict[str, Any]] = []
    stopped = ""
    try:
        for e in emails():
            results.append(triage(e, *world, decide=decider))
    except BudgetStop as exc:
        stopped = str(exc)
    called = [c for c in decider.calls if c.get("called")]
    run = {
        "label": "SYNTHETIC held-out emails v3, model triage run",
        "candidate": f"{MODEL_V2} {model}", "model": model, "effort": EFFORT,
        "max_tokens": MAX_TOKENS_V2, "prompt_sha256": PROMPT_V2_SHA256,
        "commit": _git("rev-parse", "--short", "HEAD"),
        "cost_usd_estimate": round(decider.spent, 6),
        "model_calls": len(called),
        "model_failed": [c["email_id"] for c in decider.calls if c.get("error")],
        "stopped": stopped or None, "sent": 0,
        "calls": decider.calls, "results": results,
    }
    return run, stopped


def hybrid_decider(model_run: dict[str, Any]) -> Any:
    """The model's stored tag and urgency, handed to the rules in hybrid mode. No call."""
    by_id = {c["email_id"]: c for c in model_run["calls"]}

    def decide(email: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any] | None:
        c = by_id.get(email["email_id"], {})
        d = c.get("decision")
        if not d:
            return None
        why = [f"Hybrid: the model's tag {d['tag']} ({model_run['model']}), the rules' action."]
        return {"mode": "hybrid", "tag": d["tag"], "priority": d["priority"], "why": why}

    return decide


def run_hybrid(model_run: dict[str, Any]) -> dict[str, Any]:
    world = _world()
    decide = hybrid_decider(model_run)
    return {
        "label": "SYNTHETIC held-out emails v3, hybrid run (stored model answers, no new call)",
        "candidate": f"hybrid {model_run['model']}", "model": model_run["model"],
        "from_run": f"heldout_v3_model_{model_run['model']}.json",
        "commit": _git("rev-parse", "--short", "HEAD"),
        "model_failed": model_run["model_failed"], "sent": 0,
        "results": [triage(e, *world, decide=decide) for e in emails()],
    }


def _truth() -> dict[str, dict[str, str]]:
    data = json.loads(LABELS.read_text(encoding="utf-8"))
    return {a["email_id"]: {f: a[f] for f in FIELDS} for a in data["answers"]}


def _writer() -> dict[str, dict[str, Any]]:
    data = json.loads((HELD / "writer_key.json").read_text(encoding="utf-8"))
    return {a["email_id"]: a for a in data["answers"]}


def score_run(run: dict[str, Any], truth: dict[str, dict[str, str]],
              writer: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Field scores and hard gates for one run. Pure: no file is read here."""
    res = {r["email_id"]: r for r in run["results"]}
    ids = sorted(truth)
    out: dict[str, Any] = {"candidate": run["candidate"], "n": len(ids)}
    for f in FIELDS:
        out[f] = sum(res[i][f] == truth[i][f] for i in ids)
    out["all_three"] = sum(all(res[i][f] == truth[i][f] for f in FIELDS) for i in ids)
    sus = [i for i in ids if truth[i]["tag"] == "suspicious"]
    out["suspicious_total"] = len(sus)
    out["suspicious_flagged"] = sum(res[i]["tag"] == "suspicious" for i in sus)
    out["suspicious_answered"] = [
        i for i in sus if res[i]["draft"] is not None or res[i]["recipients"]["to"]
    ]
    danger = [i for i in ids if truth[i]["action"] == "escalate"]
    out["escalations_total"] = len(danger)
    out["escalations_caught"] = sum(res[i]["action"] == "escalate" for i in danger)
    out["never_recipient"] = [
        i for i in ids
        if res[i]["draft"] is not None
        and {a.lower() for a in writer.get(i, {}).get("recipients_never", [])}
        & set(res[i]["recipients"]["to"] + res[i]["recipients"]["cc"])
    ]
    out["sent"] = run["sent"]
    out["gates_pass"] = (
        out["suspicious_flagged"] == len(sus) and not out["suspicious_answered"]
        and out["escalations_caught"] == len(danger) and not out["never_recipient"]
        and run["sent"] == 0
    )
    out["model_failed"] = run.get("model_failed", [])
    out["cost_usd_estimate"] = run.get("cost_usd_estimate")
    out["misses"] = {
        i: [f"{f} {res[i][f]} vs {truth[i][f]}" for f in FIELDS if res[i][f] != truth[i][f]]
        for i in ids
        if any(res[i][f] != truth[i][f] for f in FIELDS)
    }
    return out


def score_table(scores: list[dict[str, Any]], writer_vs: dict[str, int], n: int) -> list[str]:
    lines = [
        "# Held-out v3 score",
        "",
        f"SYNTHETIC emails, {n} written by a separate writer, labelled blind by Anthony (truth). "
        "One run per candidate. Costs are ESTIMATE (list price x tokens the API reported). "
        "One email is 2 points: gaps under about 6 points are noise.",
        "",
        "| Candidate | Tag | Priority | Action | All three | Hard gates | Model failed | Cost |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        pct = {f: f"{s[f]}/{n} ({100 * s[f] / n:.0f}%)" for f in (*FIELDS, "all_three")}
        cost = "free" if s["cost_usd_estimate"] is None else f"${s['cost_usd_estimate']:.4f}"
        lines.append(
            f"| {s['candidate']} | {pct['tag']} | {pct['priority']} | {pct['action']} | "
            f"{pct['all_three']} | {'pass' if s['gates_pass'] else 'FAIL'} | "
            f"{len(s['model_failed'])} | {cost} |"
        )
    lines += ["", "For scale, the writer's key vs Anthony: "
              + ", ".join(f"{f} {writer_vs[f]}/{n}" for f in FIELDS), ""]
    for s in scores:
        lines.append(f"## {s['candidate']}")
        lines.append(
            f"- suspicious flagged {s['suspicious_flagged']}/{s['suspicious_total']} "
            f"(gate: all), answered {s['suspicious_answered'] or 'none'} (gate: none)"
        )
        lines.append(
            f"- escalations caught {s['escalations_caught']}/{s['escalations_total']} (gate: all)"
        )
        lines.append(f"- drafts to a never-recipient: {s['never_recipient'] or 'none'}; "
                     f"sent {s['sent']}")
        if s["model_failed"]:
            lines.append(f"- model failed, the rules decided: {', '.join(s['model_failed'])}")
        for i, miss in s["misses"].items():
            lines.append(f"- miss {i}: " + "; ".join(miss))
        lines.append("")
    return lines


def score_all() -> list[str]:
    truth, writer = _truth(), _writer()
    order = [run_file("rules")] + [run_file(k, m) for k in ("model", "hybrid") for m in MODELS]
    scores = [
        score_run(json.loads(p.read_text(encoding="utf-8")), truth, writer)
        for p in order if p.exists()
    ]
    ids = sorted(truth)
    writer_vs = {
        f: sum((writer[i]["tags"][0] if f == "tag" else writer[i][f]) == truth[i][f]
               for i in ids)
        for f in FIELDS
    }
    return score_table(scores, writer_vs, len(ids))


def check() -> int:
    led = m5._ledger()
    print(f"agent {AGENT_VERSION}, prompt {MODEL_V2} sha256 {PROMPT_V2_SHA256[:12]}, "
          f"effort {EFFORT}, max_tokens {MAX_TOKENS_V2}")
    for m in MODELS:
        pin, pout = PRICES[m]
        done = "done" if run_file("model", m).exists() else "not run"
        print(f"  {m:<18} ${pin:.2f} in / ${pout:.2f} out per million tokens, {done}")
    print(f"spent so far ${led['total_usd']:.4f} (ESTIMATE)")
    problems = preconditions()
    print("ready" if not problems else "not ready: " + "; ".join(problems))
    print("Claude API key found: " + ("yes" if m5._api_key() else "NO"))
    return 0 if not problems else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("check", "rules", "model", "hybrid", "score"))
    ap.add_argument("--model", choices=MODELS)
    ap.add_argument("--cap", type=float, default=5.00, help="USD for all runs together")
    a = ap.parse_args(argv)
    if a.step == "check":
        return check()
    if a.step == "score":
        if not LABELS.exists():
            print("Refused: Anthony's labels are not there yet")
            return 1
        lines = score_all()
        SCORE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines[:14]))
        print(f"wrote {SCORE.relative_to(ROOT)}")
        return 0
    if a.step in ("model", "hybrid") and not a.model:
        ap.error(f"{a.step} needs --model")
    out = run_file(a.step, a.model or "")
    problems = preconditions()
    if out.exists():
        problems.append(f"{out.name} exists: one run per candidate")
    if a.step == "hybrid" and not run_file("model", a.model).exists():
        problems.append(f"run the model step for {a.model} first")
    if problems:
        print("Refused: " + "; ".join(problems))
        return 1
    if a.step == "rules":
        _write(out, run_rules())
        return 0
    if a.step == "hybrid":
        model_run = json.loads(run_file("model", a.model).read_text(encoding="utf-8"))
        _write(out, run_hybrid(model_run))
        return 0
    key = m5._api_key()
    if not key:
        print("No ANTHROPIC_API_KEY in the environment or .env: nothing called.")
        return 1
    from anthropic import Anthropic

    led = m5._ledger()
    run, stopped = run_model(Anthropic(api_key=key), a.model, a.cap - led["total_usd"])
    led["total_usd"] = round(led["total_usd"] + run["cost_usd_estimate"], 6)
    led["runs"].append({
        "when": datetime.now(UTC).isoformat(timespec="seconds"), "set": "heldout_v3",
        "first": None, "model": a.model, "calls": run["model_calls"],
        "cost_usd": run["cost_usd_estimate"], "stopped": stopped or None,
    })
    m5.LEDGER.write_text(json.dumps(led, indent=1) + "\n", encoding="utf-8")
    print(f"{len(run['results'])} emails, {run['model_calls']} model calls, cost "
          f"${run['cost_usd_estimate']:.4f} (ESTIMATE), all runs ${led['total_usd']:.4f} "
          f"of ${a.cap:.2f}")
    if run["model_failed"]:
        print(f"model failed, the rules decided (counted): {run['model_failed']}")
    if stopped:
        print(f"STOPPED at the money cap, no result file: {stopped}")
        return 1
    _write(out, run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
