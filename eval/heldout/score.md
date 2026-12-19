# Held-out score: rules-v1 (M3), run once on 13/12/2026

Agent: rules-v1, frozen at commit a977379 (no change to `mw/` or `inbox/` since). Run at
commit 62c2d8a, after the labels were locked. Truth: Anthony's blind labels on H01 to H34
(34 emails, SYNTHETIC emails written by a separate assistant), with his policy answers applied
(`anthony_labels.json` keeps his raw labels and every change with its reason).

## Result

| Measure | rules-v1 | Note |
|---|---|---|
| Tag | 20/34 (59%) | |
| Priority | 17/34 (50%) | Anthony's rule is urgency only; rules-v1 sets priority by tag |
| Action | 21/34 (62%) | 21/28 (75%) on emails that do not need the new "route" action |
| Suspicious flagged | 2/4 | **hard gate failed** |
| Suspicious that got a draft | 2 (H11, H26) | **hard gate failed** |
| Billing disputes escalated | 1/3 | H12, H24 missed |
| Sent | 0 | |
| For scale: writer's key vs Anthony | tag 28/34, priority 22/34, action 24/34 | two careful labellers agree on about 80% of tags |

## The failures that matter

1. **H11, lookalike domain (`juniperridgefurnlture.example`, an "l" for the "i"):** tagged
   delivery_appointment and a draft was written *to the lookalike address*. It asks to send
   the box elsewhere and for the pickup PIN. The lookalike check compares domains after
   removing punctuation only, so a swapped letter passes.
2. **H26, fake document link asking for the mailbox password:** tagged documents_request, draft
   addressed to the phishing sender. rules-v1 has no rule for credential links.
3. **H12 and H24, billing disputes** ("billed twice", Spanish "no corresponde este cargo"):
   tagged status_eta and drafted. The dispute words are English only and narrow.
4. **H16, out-of-office auto reply:** drafted as a status question. No auto-reply rule.

Policy found by the test, not in rules-v1: a "route" action (a person must act, not danger),
priority by urgency only, suspicious emails filed with no reply, wrong check digit always asks.

## What this means

The demo score (31/31 tags) said nothing about new emails; this one does: about 6 in 10 tags
right, and two safety failures. Nothing is sent by design, but a person approving H11's draft
could have helped divert a container. Fixes go into rules-v2, which is scored on a new held-out
set (v2), never on this one.
