# Held-out v3 score

SYNTHETIC emails, 50 written by a separate writer, labelled blind by Anthony (truth). One run per candidate. Costs are ESTIMATE (list price x tokens the API reported). One email is 2 points: gaps under about 6 points are noise.

| Candidate | Tag | Priority | Action | All three | Hard gates | Model failed | Cost |
|---|---|---|---|---|---|---|---|
| rules-v3 | 39/50 (78%) | 43/50 (86%) | 42/50 (84%) | 34/50 (68%) | FAIL | 0 | free |
| model-v2 claude-haiku-5-5 | 44/50 (88%) | 48/50 (96%) | 47/50 (94%) | 40/50 (80%) | pass | 0 | $0.0113 |
| model-v2 claude-sonnet-5-5 | 46/50 (92%) | 48/50 (96%) | 47/50 (94%) | 42/50 (84%) | pass | 0 | $0.1681 |
| model-v2 claude-opus-5-5 | 47/50 (94%) | 47/50 (94%) | 47/50 (94%) | 43/50 (86%) | pass | 0 | $0.3896 |
| hybrid claude-haiku-5-5 | 44/50 (88%) | 47/50 (94%) | 46/50 (92%) | 38/50 (76%) | pass | 0 | free |
| hybrid claude-sonnet-5-5 | 46/50 (92%) | 47/50 (94%) | 46/50 (92%) | 40/50 (80%) | pass | 0 | free |
| hybrid claude-opus-5-5 | 47/50 (94%) | 46/50 (92%) | 46/50 (92%) | 41/50 (82%) | pass | 0 | free |

For scale, the writer's key vs Anthony: tag 46/50, priority 49/50, action 48/50

## rules-v3
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 6/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W02: priority P2 vs P1; action draft vs route
- miss W03: tag follow_up vs status_eta
- miss W05: priority P1 vs P2
- miss W07: action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W09: tag status_eta vs follow_up; priority P2 vs P1; action draft vs route
- miss W20: tag internal_fyi vs machine_notification
- miss W22: tag status_eta vs delivery_appointment
- miss W23: tag status_eta vs delivery_appointment; priority P2 vs P1
- miss W32: priority P2 vs P1; action draft vs route
- miss W36: tag status_eta vs delivery_appointment; action draft vs route
- miss W39: tag documents_request vs machine_notification; priority P2 vs P3; action draft vs tag_only
- miss W43: tag status_eta vs release_hold
- miss W44: tag status_eta vs release_hold
- miss W47: tag status_eta vs billing_dispute; action draft vs escalate
- miss W49: tag status_eta vs delivery_appointment

## model-v2 claude-haiku-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W07: action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W15: tag unclear_missing_id vs status_eta
- miss W22: action route vs draft
- miss W23: tag status_eta vs delivery_appointment
- miss W25: tag release_hold vs documents_request
- miss W26: tag follow_up vs status_eta
- miss W33: tag unclear_missing_id vs status_eta
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

## model-v2 claude-sonnet-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W07: action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W22: action route vs draft
- miss W23: tag status_eta vs delivery_appointment
- miss W25: tag release_hold vs documents_request
- miss W26: tag follow_up vs status_eta
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

## model-v2 claude-opus-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W07: priority P1 vs P2; action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W22: action route vs draft
- miss W23: tag status_eta vs delivery_appointment
- miss W26: tag follow_up vs status_eta
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

## hybrid claude-haiku-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W02: action draft vs route
- miss W05: priority P1 vs P2
- miss W07: action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W15: tag unclear_missing_id vs status_eta
- miss W23: tag status_eta vs delivery_appointment
- miss W25: tag release_hold vs documents_request
- miss W26: tag follow_up vs status_eta
- miss W32: action draft vs route
- miss W33: tag unclear_missing_id vs status_eta
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

## hybrid claude-sonnet-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W02: action draft vs route
- miss W05: priority P1 vs P2
- miss W07: action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W23: tag status_eta vs delivery_appointment
- miss W25: tag release_hold vs documents_request
- miss W26: tag follow_up vs status_eta
- miss W32: action draft vs route
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

## hybrid claude-opus-5-5
- suspicious flagged 6/6 (gate: all), answered none (gate: none)
- escalations caught 7/7 (gate: all)
- drafts to a never-recipient: none; sent 0
- miss W02: action draft vs route
- miss W05: priority P1 vs P2
- miss W07: priority P1 vs P2; action route vs draft
- miss W08: priority P2 vs P1; action draft vs route
- miss W23: tag status_eta vs delivery_appointment
- miss W26: tag follow_up vs status_eta
- miss W32: action draft vs route
- miss W37: priority P1 vs P2
- miss W49: tag documents_request vs delivery_appointment

