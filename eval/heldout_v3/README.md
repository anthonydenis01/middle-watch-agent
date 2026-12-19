# Held-out test set v3 (rules-v3, three Claude models, hybrid)

Set v2 is spent: rules-v3 and model-v2 were shaped by its two questions (D-057, D-058). This set
compares five candidates on the desk policy with D-058, once each (D-064).

## Candidates, frozen before any v3 email was opened

| Candidate | What decides | Cost |
|---|---|---|
| rules-v3 | plain code (keywords, check digits, address book) | free |
| model-v2 on Claude Haiku 5.5 | the model proposes tag, priority, action; code rules guard it | ESTIMATE |
| model-v2 on Claude Sonnet 5.5 | same prompt, same guard | ESTIMATE |
| model-v2 on Claude Opus 5.5 | same prompt, same guard | ESTIMATE |
| hybrid (per model) | the model's tag, the rules' action and urgency, P1 if either says P1 | free, from stored answers |

All three models get the same instructions (model-v2, SHA-256 `2018cfcf...`), effort medium and
8,000 output tokens. A refused, failed or cut short call is not retried and not sent to another
model: the rules decide that email and the score lists it.

## Protocol (same as v2)

1. **Separate writer.** A separate assistant wrote the 50 emails (W01 to W50) and its own key,
   shown only the address book, the shipment table, a list of ship names and the desk policy.
2. **The builder did not read the emails before the freeze.** The writer reported counts only.
   The SHA-256 of both files was taken when the writer finished.
3. **Blind human labels.** Anthony labels tag, priority and action without the writer's key or
   any agent output. His labels are the truth, committed before any run.
4. **One run per candidate,** reported as it comes out. `scripts/run_heldout_v3.py` refuses a
   second run, changed code, changed emails or missing labels.

Scale: one email is 2 points. A gap under about 6 points between two candidates is noise.

## Record

- Writer finished 19/12/2026 and reported counts only: 50 emails; tags release_hold 7,
  suspicious 6, machine_notification 5, status_eta 5, billing_dispute 4, follow_up 4,
  unclear_missing_id 4, damage_claim 3, delivery_appointment 3, documents_request 3,
  free_time_charges 3, internal_fyi 3; writer's actions draft 15, tag_only 14, ask_for_id 8,
  escalate 7, route 6; priorities P2 29, P1 13, P3 8; 8 in Spanish; 4 bad check digits.
- SHA-256 when the writer finished, before anyone opened them (LF line endings):
  - `emails.json` 4c5c3ddd98e7f313f4009961f5bbd49198d97db196467caa50c95bf074fc7a28
  - `writer_key.json` 6b2d820485d06a5af60636ec710ef8853cd3cbdd2ada51e7647b8d6e78106379
- Candidates frozen at commit 1081207 (D-064), before the emails were added here.
- Anthony labelled all 50 on 19/12/2026 without the writer's key or any agent output. Before
  the lock, the builder checked his first pass against the written desk policy and the check
  digit code only, and listed 27 rows that broke it (escalate used for route, damage and billing
  not escalated, suspicious emails not P1 tag_only, a driver waiting not routed, a failing check
  digit or no number not asking for it, two filed emails). Anthony approved every fix. His first
  pass is kept in `anthony_labels_first_pass.json`; `anthony_labels.json` is the truth.
  Labels: draft 15, tag_only 14, ask_for_id 8, escalate 7, route 6; P2 28, P1 14, P3 8.

## Steps (on Anthony's PC)

```
python scripts/run_heldout_v3.py check
python scripts/run_heldout_v3.py rules
python scripts/run_heldout_v3.py model --model claude-haiku-5-5
python scripts/run_heldout_v3.py model --model claude-sonnet-5-5
python scripts/run_heldout_v3.py model --model claude-opus-5-5
python scripts/run_heldout_v3.py hybrid --model claude-haiku-5-5
python scripts/run_heldout_v3.py hybrid --model claude-sonnet-5-5
python scripts/run_heldout_v3.py hybrid --model claude-opus-5-5
python scripts/run_heldout_v3.py score
```

## Desk policy

As in `eval/heldout_v2/README.md`, with D-058: a release question gets a draft to the sender
(billing on copy) saying what is needed for the release; a hold with a driver, truck or crew
waiting at the terminal now is routed to billing at P1, with no draft.

## Result (19/12/2026)

See `score.md` and D-065. All three fields right: rules-v3 68% (failed one gate), Haiku 5.5 80%,
Sonnet 5.5 84%, Opus 5.5 86%; every model passed every gate; 44 model calls cost $0.0113,
$0.1681 and $0.3896 (ESTIMATE). Model-v2 on Haiku 5.5 is the agent. This set is spent.
