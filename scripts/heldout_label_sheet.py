"""The blind labelling sheet. Emails only: no writer key, no agent output (D-049, D-053).

Writes eval/<set>/label_sheet.csv; Anthony fills tag, priority, action (and a note).
Also reads his filled sheet back into eval/<set>/anthony_labels.json:

    python scripts/heldout_label_sheet.py [--set heldout_v2]            build the sheet
    python scripts/heldout_label_sheet.py [--set heldout_v2] --read F   read a filled CSV F

The set defaults to heldout (M3). The action "route" exists from the policy of 13/12/2026.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELD = ROOT / "eval" / "heldout"
SET = "heldout"
TAGS = [
    "suspicious", "damage_claim", "billing_dispute", "release_hold", "follow_up", "status_eta",
    "free_time_charges", "delivery_appointment", "documents_request", "unclear_missing_id",
    "machine_notification", "internal_fyi",
]  # fmt: skip
PRIORITIES = ["P1", "P2", "P3"]
ACTIONS = ["draft", "route", "escalate", "tag_only", "ask_for_id"]
COLUMNS = ["email_id", "received", "from", "cc", "subject", "body", "attachments",
           "tag", "priority", "action", "note"]  # fmt: skip


def build() -> None:
    emails = json.loads((HELD / "emails.json").read_text(encoding="utf-8"))["emails"]
    with (HELD / "label_sheet.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for e in emails:
            w.writerow(
                [
                    e["email_id"],
                    e["received_at"][11:16] + " ET",
                    f"{e['from_name']} <{e['from_addr']}>",
                    ", ".join(e["cc"]),
                    e["subject"],
                    e["body"],
                    ", ".join(e["attachments"]),
                    "",
                    "",
                    "",
                    "",
                ]  # fmt: skip
            )
    print(f"OK: {len(emails)} rows -> eval/{SET}/label_sheet.csv")


def read(path: Path) -> None:
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    answers, problems = [], []
    for r in rows:
        tag, pri, act = r["tag"].strip(), r["priority"].strip(), r["action"].strip()
        if tag not in TAGS or pri not in PRIORITIES or act not in ACTIONS:
            problems.append(f"{r['email_id']}: {tag!r} {pri!r} {act!r}")
        answers.append(
            {
                "email_id": r["email_id"],
                "tag": tag,
                "priority": pri,
                "action": act,
                "note": r.get("note", "").strip(),
            }  # fmt: skip
        )
    if problems:
        print("Not saved, fix these rows:\n  " + "\n  ".join(problems))
        raise SystemExit(1)
    out = {"label": f"Anthony's blind labels, the truth for {SET}", "answers": answers}
    (HELD / "anthony_labels.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(f"OK: {len(answers)} labels -> eval/{SET}/anthony_labels.json")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--set"]:
        SET, args = args[1], args[2:]
        HELD = ROOT / "eval" / SET
    if len(args) == 2 and args[0] == "--read":
        read(Path(args[1]))
    else:
        build()
