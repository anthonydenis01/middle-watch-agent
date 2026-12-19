# Architecture

```mermaid
flowchart LR
    AIS[aisstream.io<br/>live AIS websocket] -->|one connection, deflate| COL
    subgraph AWS us-east-1
      COL[Collector<br/>ECS Fargate Spot, ARM<br/>public subnet, no inbound] -->|hourly gzip JSON| RAW[(S3 data bucket<br/>raw/)]
      COL -->|every minute| HEALTH[(site bucket<br/>health.json)]
      COL -->|EMF metric line| CW[CloudWatch<br/>MessagesReceived]
      SCHED[EventBridge Scheduler<br/>11:07 UTC daily] --> JOB[Daily job<br/>Lambda container, ARM]
      RAW --> JOB
      NWS[api.weather.gov<br/>marine alerts] --> JOB
      JOB <-->|Parquet tables, calls, arrivals| PROC[(S3 data bucket<br/>processed/)]
      JOB -.->|optional, checked| BR[Claude Haiku<br/>Amazon Bedrock]
      JOB -->|brief, ports, accuracy JSON| SITEB[(site bucket<br/>data/)]
      JOB -->|daily email| SES[SES]
      SITEB --> CF[CloudFront<br/>themiddlewatch.com]
      HEALTH --> CF
      CW --> ALARM[Alarms -> SNS email<br/>feed quiet 30 min, job failed,<br/>job did not run, billing over $20]
    end
    NOAA[NOAA MarineCadastre<br/>daily history files] -->|scripts/noaa_day.py| BT[Back-test, local]
```

## The flow, in one paragraph

The collector holds one websocket to aisstream.io, subscribed to four bounding boxes (the
approaches to LA/Long Beach, Savannah, Houston and New York/New Jersey). Every message is
written to an hourly file before anything else; closed hours are gzipped and uploaded to S3.
Once a day the job decodes yesterday's files, keeps cargo ships, writes Parquet tables,
runs five detectors, groups the signals into one incident per ship, writes the brief
(templates, optionally rewritten by Claude under a numbers check), records its "late" calls
and the arrivals it saw, grades all calls whose ships have arrived, and writes JSON for the
site. The site is static HTML that reads that JSON.

## Components and where the code is

| Component | Code | Runs where | Talks to |
|---|---|---|---|
| Collector | `collector/` | Fargate (prod), laptop (dev) | aisstream.io, S3 raw/, site bucket health.json, stdout metrics |
| Decode and tables | `pipeline/` | inside the daily job | S3 raw/, processed/ |
| Detectors | `detectors/` (5 rules + NWS fetch) | inside the daily job | api.weather.gov |
| Brief | `brief/` | inside the daily job | Bedrock (optional) |
| Grading | `eval/` | inside the daily job | processed/calls, processed/arrivals |
| Daily runner, CLI, Lambda handler | `mw/` | Lambda (prod), laptop (dev) | all of the above |
| Back-test | `scripts/noaa_day.py` | laptop | NOAA blob storage |
| Infrastructure | `infra/` (CDK, Python) | `cdk deploy` from GitHub Actions via OIDC | CloudFormation |
| Site | `site/` (Astro) | S3 + CloudFront | /data/*.json, /health.json |

## Data layout

```
s3://<data bucket>/raw/YYYY/MM/DD/HH.jsonl.gz          every message, as received
s3://<data bucket>/processed/positions/day=D/part.parquet
s3://<data bucket>/processed/statics/day=D/part.parquet
s3://<data bucket>/processed/calls/day=D.json            the agent's "late" calls
s3://<data bucket>/processed/arrivals/day=D.json         ground truth
s3://<data bucket>/processed/vessels.json                ship registry (type, name)
s3://<site bucket>/data/latest.json, briefs/D.json, ports.json, accuracy.json, index.json
s3://<site bucket>/health.json
```

Locally the same layout lives under `data/` (gitignored): `data/raw/YYYY-MM-DD/HH.jsonl.gz`,
`data/processed/...`, `data/site/...`, and `data/backtest/...` for NOAA runs.

## Failure modes, and what notices

| What breaks | Effect | Who notices |
|---|---|---|
| aisstream drops the connection | Reconnect with backoff (2 s doubling to 5 min) | `reconnects` in /health; alarm if quiet 30 min |
| aisstream down for hours | Gap in raw data, no replay | FeedQuiet alarm email; brief shows `data_as_of` |
| Fargate Spot interruption | 1 to 3 minutes of lost messages, task restarted | ECS events; usually nothing else |
| Bug in a detector | Wrong brief for a day | Grading; fix and re-run from raw files (D-005) |
| NWS API slow or down | Weather check skipped after retries | `weather.alerts_active` is 0 or the job logs a warning |
| Bedrock error or a sentence with an invented number | Template sentence used | `model.sentences_by_model` in the brief |
| Daily job crashes | No new brief | JobFailed alarm; site keeps yesterday with its date |
| Scheduler did not fire | No new brief | JobDidNotRun alarm (26 h) |
| Costs creep | Bill | Budget forecast and billing alarm at $20 |
