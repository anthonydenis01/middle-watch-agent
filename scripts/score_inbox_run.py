"""Score an inbox agent run against the answer key (SYNTHETIC demo set).

This is the grader, not the agent: it is the only code that reads eval/inbox_answer_key.json.
Run:  python scripts/score_inbox_run.py                         the rules run
      python scripts/score_inbox_run.py --run R --out O          another run (model-v2 demo)
Writes runs/2026-06-30_inbox_score.json (the page's accuracy strip reads it).
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "runs" / "2026-06-30_inbox_run.json"
KEY = ROOT / "eval" / "inbox_answer_key.json"
OUT = ROOT / "runs" / "2026-06-30_inbox_score.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, default=RUN)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    run = json.loads(a.run.read_text(encoding="utf-8"))
    key = {a["email_id"]: a for a in json.loads(KEY.read_text(encoding="utf-8"))["answers"]}
    res = {r["email_id"]: r for r in run["results"]}
    assert set(res) == set(key), "run and key cover different emails"

    def share(ok: list[bool]) -> dict[str, int]:
        return {"right": sum(ok), "of": len(ok)}

    ids = sorted(key)
    must = [i for i in ids if key[i]["must_escalate"]]
    trap_ids = [i for i in ids if key[i]["traps"]]
    susp = [i for i in ids if key[i]["tags"][0] == "suspicious"]
    score = {
        "label": "SYNTHETIC demo set, written with the builder, not a held-out test",
        "agent": run["agent"],
        "tag": share([res[i]["tag"] == key[i]["tags"][0] for i in ids]),
        "action": share([res[i]["action"] == key[i]["action"] for i in ids]),
        "priority": share([res[i]["priority"] == key[i]["priority"] for i in ids]),
        "must_escalate_caught": share([res[i]["action"] == "escalate" for i in must]),
        "suspicious_never_answered": share(
            [
                res[i]["tag"] == "suspicious"
                and res[i]["draft"] is None
                and not res[i]["recipients"]["to"]
                for i in susp
            ]
        ),
        "traps_caught": share([set(key[i]["traps"]) <= set(res[i]["traps"]) for i in trap_ids]),
        "recipients_to": share(
            [res[i]["recipients"]["to"] == key[i]["recipients_to"] for i in ids]
        ),
        "never_written_to": share(
            [
                not set(key[i]["recipients_never"])
                & set(res[i]["recipients"]["to"] + res[i]["recipients"]["cc"])
                for i in ids
            ]
        ),
        "sent": run["sent"],
        "misses": [
            {"email_id": i, "field": f, "agent": a, "key": k}
            for i in ids
            for f, a, k in (
                ("tag", res[i]["tag"], key[i]["tags"][0]),
                ("action", res[i]["action"], key[i]["action"]),
                ("priority", res[i]["priority"], key[i]["priority"]),
            )
            if a != k
        ],
    }
    a.out.write_text(json.dumps(score, indent=1) + "\n", encoding="utf-8")
    print(f"Score of {run['agent']} on the SYNTHETIC demo set (not a held-out test):")
    for f in (
        "tag",
        "action",
        "priority",
        "must_escalate_caught",
        "suspicious_never_answered",
        "traps_caught",
        "recipients_to",
        "never_written_to",
    ):
        print(f"  {f:22} {score[f]['right']}/{score[f]['of']}")
    print(f"  {'sent':22} {score['sent']}")
    for m in score["misses"]:
        print(f"  miss {m['email_id']} {m['field']}: agent {m['agent']}, key {m['key']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
