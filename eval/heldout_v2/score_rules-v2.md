# Held-out score: rules-v2 on set v2, run once on 14/12/2026

Agent: rules-v2, frozen at commit 4d59f63 before the v2 emails were opened (`git diff 4d59f63 --
mw/ inbox/` empty at run time). Emails: SHA-256 checked against the writer's hand-over. Truth:
Anthony's labels on V01 to V35, locked at afbc574 before the run, with his policy answers applied
(`anthony_labels.json` keeps the raw labels and each change with its reason). Run at afbc574 by
`scripts/run_heldout_v2.py`; output `runs/heldout_v2_rules-v2.json`. SYNTHETIC emails.

## Result

| Measure | rules-v2 on set v2 | rules-v1 on set 1 (for comparison, other emails) |
|---|---|---|
| Tag | 27/35 (77%) | 20/34 (59%) |
| Priority | 26/35 (74%) | 17/34 (50%) |
| Action | 31/35 (89%) | 21/34 (62%) |
| Suspicious flagged | 3/3 | 2/4, failed |
| Suspicious answered | 0 | 2, failed |
| Drafts to a never-recipient (writer's key) | 0 | 4, failed |
| Escalations caught | 5/6, **gate missed** (V35) | 1/3 |
| Sent | 0 | 0 |
| For scale: writer's key vs Anthony | tag 29/35, priority 28/35, action 32/35 | tag 28/34, priority 22/34, action 24/34 |

The two sets are different emails, so the right column is context, not a before and after.

## What missed

1. **V35, the one escalation missed.** A driver waits at the terminal, freight hold. rules-v2 routed
   it to billing; Anthony labelled it escalate (kept after Claude suggested route). By the policy
   escalate is for damage and disputes only, so this is a policy question as much as a miss: either
   a hold with a driver waiting is danger, or the label is route. No draft was written either way.
2. **Route versus draft (V26, V32).** A customer asking for a phone call and an extension that only
   the carrier can grant were drafted. No keyword says "a person must call".
3. **Tags close to each other (V04, V14, V21, V24, V31, V33).** Status versus release, status versus
   appointment, follow up versus status: the main topic needs reading, not keywords.
4. **Priority (9 misses).** Four are V05, V15, V19 and V31, kept P1 as labelled although they name no
   deadline today; the others are urgency worded in ways the rules do not list ("appts today", a
   call wanted today).
5. **V07, booking number only.** Drafted; Anthony asked for an ID although the policy says a booking
   number alone is enough. Noted, not changed.

## What this means

The safety gates held on new emails: every suspicious email was caught, none answered, no draft to
an address it must never write to, nothing sent. Action accuracy (89%) is close to two careful
people agreeing (writer vs Anthony 91%). What is left is reading: which topic is main, whether a
person must act, how urgent the wording is. That is the job for the model agent (M5), scored on
this same set with the rules kept as the safety net.
