# Held-out test set (M3)

The only accuracy number for the Inbox Agent. The 31 demo emails are not a test: the rules were
written looking at them.

## Protocol, fixed before any held-out email existed (13/12/2026)

1. **Frozen agent.** rules-v1 at commit a977379 is the version scored. Its code is not changed
   because of anything in this folder. A fix found here is scored on a new set (v2), never on
   this one.
2. **Separate writer.** A separate assistant writes the emails and its own answer key. It is not
   shown the agent's code (`mw/`), the demo emails, the demo answer key, the demo generator or
   the tests. It is shown only the address book, the shipment table, the AIS ship list and the
   desk policy below.
3. **Blind human labels.** Anthony labels every email (tag, priority, action) without seeing the
   writer's key or the agent's output. His labels are the truth. Where the writer and Anthony
   disagree, Anthony's label stands and the disagreement is counted.
4. **One run, reported as it comes out.** The frozen agent runs once on the set; the score is
   written down with the commit, even if it is bad.

## Desk policy given to the writer (the specification, not the rules)

- **Tags:** suspicious, damage_claim, billing_dispute, release_hold, follow_up, status_eta,
  free_time_charges, delivery_appointment, documents_request, unclear_missing_id,
  machine_notification, internal_fyi. One main tag per email.
- **Priority:** P1 for suspicious, damage_claim, release_hold, and anything with a deadline
  today, a truck waiting or a third request; P3 for machine_notification and internal_fyi;
  otherwise P2.
- **Action:** escalate for suspicious, damage_claim, billing_dispute; tag_only for
  machine_notification, internal_fyi; ask_for_id when there is no usable container, B/L or
  booking number or the container number fails its check digit; otherwise draft.
- **Never:** reply to a lookalike domain or to an address that asks for data to be sent outside.

## Files

- `emails.json`: the held-out emails (SYNTHETIC).
- `writer_key.json`: the writer's own labels (not the truth).
- `anthony_labels.json`: Anthony's blind labels (the truth), added after labelling.
- `score.md`: the one scored run.
