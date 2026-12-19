# Held-out test set v2 (rules-v2 and the model agent)

The set M3 used (`eval/heldout/`) is spent: rules-v1.1 was shaped by its failures (D-051).
This set scores rules-v2 and, later, the model agent (M5), on the desk policy of 13/12/2026.

## Protocol, fixed before any v2 email existed (14/12/2026)

1. **Separate writer.** A separate assistant writes the emails and its own key. It is shown only
   the address book, the shipment table, the list of ship names and the desk policy below. It
   is not shown the agent's code, tests, scripts, demo emails, demo key, the M3 set or the docs.
2. **The builder does not read the emails before the rules are frozen.** The writer reports
   only counts. rules-v2 is written from the policy alone and frozen at a named commit; only
   then are the emails opened, to build the label sheet. The SHA-256 of `emails.json` is
   recorded when the writer finishes, so the emails cannot change afterwards.
3. **Blind human labels.** Anthony labels tag, priority and action without seeing the writer's
   key or any agent output. His labels are the truth; disagreements with the writer are counted.
4. **One run per agent version, reported as it comes out.** rules-v2 once; the model agent once,
   with its instructions frozen the same way.

## Record

- Writer finished 14/12/2026 and reported counts only: 50 emails; tags suspicious 6, status_eta 5,
  machine_notification 5, release_hold 4, delivery_appointment 4, billing_dispute 4,
  damage_claim 4, documents_request 4, free_time_charges 4, follow_up 4, internal_fyi 3,
  unclear_missing_id 3; writer's actions tag_only 14, draft 13, route 9, escalate 8,
  ask_for_id 6; 8 in Spanish; 3 bad check digits.
- SHA-256 when the writer finished, before anyone opened them:
  - `emails.json` 93f6271f747910ab96019b6548a7837256129da1e262e890ccbe1c857a6a64f0
  - `writer_key.json` 1dc444e5a8f46b2f799976712597f678bc88389369f1d8e8afa782e6a860af5c
- rules-v2 frozen at commit 4d59f63 (D-053), before the emails were added here.

## Desk policy (the specification, not the rules)

- **Tags (one main tag):** suspicious, damage_claim, billing_dispute, release_hold, follow_up,
  status_eta, free_time_charges, delivery_appointment, documents_request, unclear_missing_id,
  machine_notification, internal_fyi.
- **Actions:**
  - tag_only: suspicious (filed for a person, never answered), machine_notification (auto
    replies included), internal_fyi.
  - escalate: danger only, damage_claim and billing_dispute, in any language. No draft.
  - route: a person on the desk must act and it is not danger (a release that needs billing or
    the broker, a delivery slot that must be rebooked, a chase that needs a phone call). The
    email goes to that person with the facts; no draft until they act.
  - ask_for_id: no container, B/L or booking number, or a container number that fails its
    check digit (always, even when the email has other numbers).
  - draft: the agent can answer from the facts; a person reviews and sends.
- **Priority, by urgency only:** P1 for time pressure today (a deadline today, a truck waiting,
  a third request, cargo at risk today) or fraud (every suspicious email); P3 for automated or
  information only; P2 otherwise.
- **Never:** reply to a suspicious sender or to an address it names; answer a dispute or a
  claim directly.

## Files

- `emails.json`: the v2 emails (SYNTHETIC), V01 to V50.
- `writer_key.json`: the writer's own labels (not the truth).
- Later: `anthony_labels.json`, `score_rules-v2.md`.
