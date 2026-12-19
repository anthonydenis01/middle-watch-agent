# Rollout plan: Middle Watch Inbox Agent

How the agent would go from this repo to a real import desk, one stage at a time. Nothing
here has happened yet: the agent is built, open source and evaluated on SYNTHETIC emails. It is
not deployed. The stages, gates and stop events come from the ARD (`docs/ARD.md`, sections 2,
6 and 7); this file adds who does what, what is needed first, and the week-by-week plan.

## 1. What exists today

| Piece | State | Label |
|---|---|---|
| Rules agent (rules-v2): tag, priority, action, recipients, lookups, draft | Built, frozen, scored once on unseen emails | Emails SYNTHETIC |
| Claude triage (model-v1) | Built, scored once; does not beat the rules on actions, so it stays off | ESTIMATE cost $0.0003 per email |
| Final check on every draft (gate-v1) and review queue | Built (M6); 0 blocked, 0 sent on the demo day | SYNTHETIC |
| Ship positions | NOAA AIS history, read only up to each email's time | REAL |
| Terminal free time and charges | Published terminal tariffs, Houston and NY/NJ, math in code | REAL |
| Shipment table, address book | Invented records on real vessels | SYNTHETIC |
| Mailbox connection | Not built | |
| Hosting for a daily run | Not chosen | |

Held-out results (35 unseen SYNTHETIC emails, blind human labels, run once):

| | Tag | Priority | Action |
|---|---|---|---|
| rules-v2 | 27/35 (77%) | 26/35 (74%) | 31/35 (89%) |
| Claude model-v1 | 29/35 (83%) | 28/35 (80%) | 30/35 (86%) |
| A second person against the same labels | 29/35 (83%) | 28/35 (80%) | 32/35 (91%) |

Every hard gate held: suspicious emails 3/3 flagged and none answered, no draft to a "never"
address, 0 sent. No version meets the 90% tag target yet, so the pilot starts in shadow.

## 2. What a pilot desk must provide (week 0)

1. **A sponsor**: the desk manager, who owns the policy answers and signs each gate.
2. **The policy answers**: the kickoff questions in ARD Appendix C (who gets routed emails,
   which senders are trusted, what counts as P1 on that desk).
3. **Read access to the shared mailbox**, read and save drafts only. The connection is built
   with no permission to send, so the agent cannot send even by mistake.
4. **A shipment export** from their TMS, replacing the SYNTHETIC table: container, B/L,
   booking, customer, vessel, port, discharge and gate times. Read only.
5. **The address book**: customers, partners and colleagues, with their domains.
6. **The tariffs of their terminals**, if not already loaded (Houston and NY/NJ are).
7. **A place to run it** inside their own account, so their email never leaves it. A daily or
   hourly job is enough; it needs no public endpoint.
8. **A budget**, set before any model is switched on. The rules and lookups cost nothing to run.

## 3. Stages

| Stage | What the agent does | Who acts | Length | Gate to the next stage |
|---|---|---|---|---|
| Shadow | Reads, tags, gathers facts, drafts. Nobody sees it during work. Each evening its choices are compared with what the desk did | The desk, as today | 2 weeks | Hard gates met on every email; tag 90%, action 90%, priority 85% against the desk's own choices |
| Assisted | Its tags sort the queue; its drafts wait in the review queue; a person approves, edits or rejects every one | A person approves each draft | 4 weeks | Drafts kept as written or lightly edited 60% or more; no stop event |
| Limited filing | Files machine notifications and internal FYIs on its own; everything else stays assisted | Agent for filing only | Ongoing | Desk manager's sign off |

**Not in any stage: sending.** Replies always go out from a person's own mail. "Limited"
means filing, never answering.

## 4. Roles

| Who | Does |
|---|---|
| Desk manager | Answers policy questions, signs each gate, decides a rollback |
| Reviewers (the desk's reps) | Approve, edit or reject drafts in assisted; their choices become labels |
| Builder | Runs the shadow comparison, fixes rules, reports weekly, never changes a frozen version mid-stage |
| IT or security | Grants read and save-draft access only, checks where the data stays |

## 5. Measured every week

- Tag, priority and action against the desk's choices (shadow) or the reviewers' (assisted).
- Final check results: ready, needs an edit, blocked, and why.
- Drafts kept as written, lightly edited, heavily rewritten, rejected (with the reasons).
- P1 emails without a human action after 1 hour.
- Lookups that found nothing (unknown container, tariff not loaded).
- Messages sent by the agent: 0, always. Anything else is a stop event.

## 6. Stop events and rollback

Any one of these sends the agent back one stage until the cause is fixed, tested and the
desk manager agrees:

- a fraud email that was not flagged;
- a draft written for a suspicious email;
- a draft addressed to someone on the "never" list;
- an amount, date or shipment in a draft that no lookup returned;
- one customer's shipment shown to another customer;
- any message sent by the agent.

Rolling back is switching the stage, not redeploying: the rules and the run files stay.

## 7. Week by week (a 7-week pilot)

| Week | Work | Output |
|---|---|---|
| 0 | Policy answers, mailbox access (read and draft only), shipment export, address book | Agent runs on last month's mail, offline |
| 1 to 2 | Shadow. Daily comparison with the desk; rules fixed only between weeks, each fix tested | Weekly scorecard; gate decision at the end of week 2 |
| 3 to 6 | Assisted. Reviewers use the queue; reasons for edits and rejects collected | Drafts kept rate, edit reasons, time saved per email (ESTIMATE until measured) |
| 7 | Review with the desk manager: go to limited filing, stay assisted, or stop | Written decision |

## 8. Claude in the pilot

Claude stays off at the start, because model-v1 did not beat the rules on actions. During
shadow, model-v2 (with the 17/12/2026 desk policy) can run beside the rules on the same mail,
under a hard cost cap checked before each call, and be compared on the same scorecard. It is
switched on only if it beats the rules on a fresh held-out set and on the shadow weeks.
Suspicious emails are never shown to a model, and code keeps the final say on money, dates,
check digits and recipients.

## 9. At ten times the volume

About 310 emails a day if the demo day is typical (ESTIMATE). The rules and lookups take
seconds per run; the limit is people reviewing drafts. The queue is sorted by priority, filed
items leave it without a person, and a model, if switched on, costs about $0.08 a day at that
volume (ESTIMATE from the held-out run, before hosting).

## 10. Out of scope for the pilot

- Sending any message.
- The carriers' own demurrage and detention (each carrier shows it per container behind its
  own site); drafts say the carrier's charges are separate.
- Opening attachments: file names only.
- Changing anything in the TMS.
