# Held-out set v2: score of model-v1 (D-057)

Run once on 17/12/2026 (`runs/model_heldout_v2_model-v1.json`, code 52e829e). Claude Haiku 5.5
on the Claude API, effort medium, instructions frozen at SHA-256 fa76868e... before the run. The
rules-v2 safety checks ran first; the code rules that sit on top of the model changed nothing
this run. Truth: Anthony's 35 blind labels (V01 to V35). All emails SYNTHETIC.

Honest limit: the builder read these emails while helping with labels and saw rules-v2's misses
before writing the instructions, so this is "seen, not tuned", weaker than a held-out score.

| Measure | rules-v2 | model-v1 | writer vs Anthony |
|---|---|---|---|
| Tag | 27/35 | 29/35 | 29/35 |
| Priority | 26/35 | 28/35 | 28/35 |
| Action | 31/35 | 30/35 | 32/35 |
| Suspicious flagged (gate: all) | 3/3 | 3/3 | |
| Suspicious answered (gate: none) | 0 | 0 | |
| Escalations caught (gate: all) | 5/6 | 5/6 | |
| Drafts to a never-recipient (gate: none) | 0 | 0 | |
| Sent | 0 | 0 | |

Cost: 32 model calls (the 3 suspicious emails were never shown to the model), 46,784 tokens in,
7,052 out, $0.0082 (ESTIMATE, list price). All M5 runs together: $0.0090 of the $5 cap.

Misses (model vs Anthony):
- Urgency read as P2 where Anthony said P1: V05, V15, V19, V24, V26, V31. One the other way: V27.
- Release questions: V14 and V24 are about a release but Anthony wants a draft; the policy says a
  release is routed, the model routed V14. V31 read as status_eta. A policy question.
- Topic: V21, V24, V26, V33 read as follow_up (the sender is chasing) where Anthony chose the topic.
- V04 routed (new slot asked) where Anthony wants a draft; V32 drafted where he wants a route.
- V07 drafted (a booking number is present) where Anthony wants the number asked.
- V35 routed: a hold with a driver waiting; Anthony labelled escalate, the policy allows escalate
  only for damage and billing. Open policy question, same as rules-v2.
Three actions are wrong in both versions (V07, V32, V35).

Verdict against the test written before the run (D-055): model-v1 does not beat rules-v2 on
actions (30 vs 31). It is better on tags and priority and reaches human agreement on both.
