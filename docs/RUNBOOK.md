# Runbook

Everything you need to start, stop, check and fix MiddleWatch. Local first, then AWS (only
after "go" and a deploy).

## Local

Setup once:
```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then put your aisstream key in .env yourself
```

Start the collector (Ctrl+C stops it cleanly, the open hour is gzipped on exit):
```bash
python -m collector                 # runs until stopped, files in data/raw/
python -m collector --minutes 10    # a 10-minute sample
```

Health, while it runs (second terminal):
```bash
cat data/health.json                # last_message_at, messages_total, reconnects
ls -la data/raw/$(date -u +%F)/     # the open hour grows line by line
```

Build the day and the brief (after a day of collection):
```bash
python -m mw.cli daily --day 2026-10-27     # build tables + detectors + live NWS + brief + grade
cat data/site/latest.json | head -40
```

Back-test on NOAA history (no key needed):
```bash
python scripts/noaa_day.py --day 2026-06-27 --days 4 --port all
```

Site on the latest JSON:
```bash
cd site && npm ci && npm run dev    # http://localhost:4321
```

## AWS (after "go")

Deploy: GitHub > Actions > deploy > Run workflow > type `go`. Or locally with your own
credentials: `cd infra && cdk deploy MiddleWatch`.

Stop the collector (keeps everything else; stops the biggest cost line):
```bash
aws ecs update-service --cluster <Cluster> --service <Collector> --desired-count 0
```
Start it again with `--desired-count 1`. Names are in the CloudFormation stack resources.

Health:
```bash
curl -s https://<cloudfront domain>/health | jq        # status, seconds_since_last_message
aws logs tail /aws/ecs/... --follow                     # collector log group (stack output)
aws cloudwatch describe-alarms --alarm-name-prefix MiddleWatch --query 'MetricAlarms[].[AlarmName,StateValue]'
```

Run the daily job by hand for a given day:
```bash
aws lambda invoke --function-name <DailyJob> --payload '{"day":"2026-10-27"}' \
  --cli-binary-format raw-in-base64-out out.json && cat out.json
```

Delete everything (data buckets are kept on purpose, delete them by hand if you mean it):
`cd infra && cdk destroy MiddleWatch`.

## The feed goes quiet

You get the "FeedQuiet" email, or /health says `stale`.

1. Is it us or them? `curl -s https://<domain>/health | jq .last_error`.
   - `InvalidStatus` / 401 / "Api Key Is Not Valid": the key was revoked or mistyped.
     Update SSM `/middlewatch/aisstream_api_key`, then force a new deployment:
     `aws ecs update-service --cluster ... --service ... --force-new-deployment`.
   - `TimeoutError` or connection refused, repeating: aisstream may be down. Check
     https://aisstream.io and their GitHub issues. Nothing to do on our side; the collector
     keeps retrying with backoff (max 5 minutes between tries).
   - No error, but `messages_total` stopped growing: the subscription may have been
     rejected silently. Restart the task (force new deployment).
2. Is the task running? ECS console > cluster > service > Tasks. If it keeps stopping,
   read "Stopped reason". `CannotPullContainerError` means the image or ECR permissions;
   `ResourceInitializationError` usually means the SSM parameter is missing.
3. Spot capacity: if tasks stay PENDING, switch to on-demand: deploy with
   `cdk deploy -c collector_spot=false`.
4. After recovery, the brief for the affected day will show the gap in `data_as_of` and in
   lower vessel counts. Write the incident in DECISIONS.md if it changed anything.

## The daily job failed

1. `aws logs tail <JobLogs> --since 2h` and look for `"level": "ERROR"`.
2. Re-run for that day (command above). The job is idempotent: it overwrites that day's
   tables and brief.
3. If NWS is down, the job still fails only if retries are exhausted; rerun later.

## Tighten IAM after the first deploy

- Bedrock: replace `resources=["*"]` for `bedrock-mantle:CreateInference` in
  `infra/stacks.py` with the model ARNs shown in the Bedrock console.
- GitHub deploy role: narrow the S3 statement to the site bucket ARN.

## Monthly

- Cost Explorer: compare with docs/COST.md and replace the `[ANTHONY: ...]` placeholders.
- Accuracy page: are graded arrivals growing? If `ungradeable_arrivals` dominates, ships are
  not broadcasting ETAs 72 h out; revisit D-018.
