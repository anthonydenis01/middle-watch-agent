# Middle Watch

**An open source AI agent for an ocean import desk's shared inbox. It reads every email, looks
up the facts in code, drafts the reply, and never sends it.**

[Try the demo](https://themiddlewatch.com/inbox/) · [See the results](https://themiddlewatch.com/results/) ·
[themiddlewatch.com](https://themiddlewatch.com)

**The problem.** An import desk inbox asks the same questions all day: where is my container,
what do I owe, when can I pick it up. Every answer means checking a shipment, a ship position
and a terminal tariff, and one wrong number or wrong recipient costs real money.

**The result.** Tested on 50 emails it had never seen (SYNTHETIC, labelled by hand before any
run, each version run once):

| 50 unseen emails | All three right (topic, urgency, action) | Action | Safety checks | Cost (ESTIMATE) |
|---|---|---|---|---|
| Hand written rules only | 34 (68%) | 42 (84%) | failed: missed 1 escalation | free |
| **Claude Haiku 5.5 + code rules** | **40 (80%)** | 47 (94%) | all passed | $0.011 |
| Claude Sonnet 5.5 + code rules | 42 (84%) | 47 (94%) | all passed | $0.168 |
| Claude Opus 5.5 + code rules | 43 (86%) | 47 (94%) | all passed | $0.390 |

Every version caught 6 of 6 fraud and phishing emails and answered none.

**Why Haiku.** Opus got three more emails fully right, close to the noise on 50 emails, for
about 35 times the cost. Haiku reads an email for about $0.0003 (ESTIMATE, list price).

**It never sends.** Claude reads the email and proposes a topic, an urgency and a next action.
Code calculates every amount, date and container check digit and decides who may receive the
reply. A person approves every draft. There is no send code, and a test proves it.

Built, open source and evaluated. The site replays stored runs; no public page calls a model.

## Inbox Agent: how it works

For each email it sets a tag, a priority and an action (draft, route, escalate, file, or ask
for the right number), decides who gets the reply and who must never get it, and gathers the
facts a person needs: the shipment, where the ship really was when the email arrived, and
what the container will cost by the date the customer asked about. Code, not a model,
calculates money, dates and container check digits.

**It never sends.** There is no send code (a test follows every module the agent imports), the
page has no send button, and a final check rereads every draft before a person sees it: no
private word, no wrong recipient, no other customer's shipment, no number that no lookup
returned. A blocked draft cannot be approved.

- **SYNTHETIC:** the emails, customers and shipment table (`inbox/`), with traps: a bank change
  from a lookalike domain, a prompt injection, a phishing link, a wrong check digit.
- **REAL:** vessel positions (NOAA AIS, read only up to each email's time) and terminal free
  time and charges (published terminal tariffs for Houston and New York / New Jersey, June
  2026, math in code, tariff linked). The carriers' own charges are not looked up.

**How it was evaluated.** A separate writer produced the 50 test emails after every version was
frozen; the labels were done by hand without any agent output; each version ran once
(`eval/heldout_v3/`, D-064, D-065). Before any run, 27 of the first labels were corrected to
match the written desk policy; both versions are kept. Details:
[eval/heldout_v3/score.md](eval/heldout_v3/score.md), [docs/ARD.md](docs/ARD.md), the rollout
plan: [docs/ROLLOUT.md](docs/ROLLOUT.md).

```bash
python scripts/inbox_cli.py --list            # the demo emails
python scripts/inbox_cli.py E11               # one email: decision, facts, draft, final check
python scripts/inbox_cli.py E11 --claude      # the same with a live Claude API call (key in .env)
python -m mw.inbox_agent                      # the whole demo day, rules only (free)
python scripts/run_demo_model.py              # the demo day with Claude Haiku 5.5, the run the site replays
```

## Port watch: ships queued off four US ports

Every morning it answers three questions for Los Angeles / Long Beach, Savannah, Houston and
New York / New Jersey:

1. **Which ships are slipping?** The ETA a ship broadcasts moved later by more than 6 hours.
2. **How long is the anchor queue?** Cargo ships under 0.5 knots for 2 hours or more inside
   each port's anchorage: count, median wait, longest wait.
3. **What changed, and why?** New and resolved incidents, destination changes, and ships
   inside or heading into an active National Weather Service marine warning.

A real line from a back-test on NOAA history (30 June 2026):
> HMM NABI has waited 60.4 h at anchor off Houston since 28 Jun 11:30 UTC, and is still there.

### How it grades itself

Every "late" call is checked against what the AIS shows days later: the moment the ship
enters the port. A ship is **late** if it arrives more than 12 hours after the ETA it was
broadcasting 72 hours before arrival. The site's Accuracy page (`site/`)
publishes precision, recall, the confusion counts and every miss with its reason, next to
three simple baselines our detector has to beat. Predictions are written once and never
edited, thresholds are tuned on earlier arrivals and reported on later ones, and the ground
truth itself is cross-checked against what ships report about themselves: on hold-out days,
100% of detected arrivals (39 of 39) were seen berthed within 12 hours (NOAA data, 13 to 15
June 2026).

Precision and recall of the "late" calls are **not measured yet**: NOAA history has positions
but no ETAs, so grading starts the day the live collector runs. The collector is built and
tested against a recorded feed; it has not run live.

Rules decide, the model explains: five deterministic detectors choose what goes in the brief.
Claude only rewrites the sentences, and any number it writes must already be in the stored
evidence, or the template sentence is used instead. Off by default.

## Stack

| Layer | What | Why (details in [docs/DECISIONS.md](docs/DECISIONS.md)) |
|---|---|---|
| Live data | aisstream.io websocket, NWS `api.weather.gov` | Public, free, real ships (collector not run live yet) |
| Collector | Python 3.12 on ECS Fargate Spot (ARM) | Always on for about $6 a month, no server to patch |
| Storage | S3: raw hourly gzip JSON, Parquet tables read with DuckDB | Cheapest option; no idle database |
| Daily job | Lambda (container) on EventBridge Scheduler | Two minutes of work a day |
| Model | Claude Haiku 5.5 on the Claude API (model-v2), code rules as guard | Matched Sonnet and Opus on actions at a fraction of the cost (D-065) |
| Site | Astro static site on Netlify | Plain HTML and stored JSON; no server, no model call |
| Ops | CloudWatch alarms, AWS Budgets, structured logs, /health | Know within 30 minutes if the feed stops |
| Infra and CI | AWS CDK (Python), GitHub Actions with OIDC, gitleaks | No long-lived AWS keys anywhere |

The AWS parts (collector, storage, daily job) are written as CDK and tested; they are not
running yet. Cost breakdown with price sources: [docs/COST.md](docs/COST.md).
Architecture diagram and failure modes: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it locally

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
pytest                                                    # tests run on recorded real AIS samples
python scripts/noaa_day.py --day 2026-06-27 --days 4 --port all   # back-test on NOAA history, no key needed
cd site && npm ci && npm run dev                          # the site on that output
```

With a free aisstream.io key in `.env`: `python -m collector` collects live data, and
`python -m mw.cli daily --day <yesterday>` builds the brief from it.

## Limits, in plain words

- **AIS ETAs are typed by the crew.** Many ships never update them, so a ship can be late
  without its ETA ever moving. Those show up as misses on the Accuracy page, on purpose.
- **"Container ship" is approximate.** AIS has no container code; we keep cargo types 70 to 79
  over 100 m, which also lets through some bulkers and the odd dredge.
- **Port areas are hand-drawn rectangles** checked against where ships actually stop. Good
  enough to count a queue, not to navigate.
- **History has no ETA.** NOAA's archive has positions but no ETA or destination, so the
  ETA calls can only be graded on data we recorded ourselves, starting the day the
  collector goes live.
- **No replay.** If the feed or the collector is down, that time is lost; the brief says how
  fresh its data is.
- Four ports, one day's lag, public data only. Built by someone who works on an import desk;
  no employer data is used anywhere.

## Earlier version

v1, the earlier synthetic version (a 40,000-row generated benchmark with five deterministic
detectors, a Claude tool-calling loop and an MCP server), is preserved at tag
[`v1`](https://github.com/anthonydenis01/middle-watch-agent/tree/v1).

Vessel data: AISStream.io. Weather: NOAA National Weather Service. Historical AIS:
MarineCadastre.gov. MIT licence.
