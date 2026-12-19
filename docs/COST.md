# What MiddleWatch costs to run

Region: `us-east-1`. All prices in USD, one month = 730 hours.

**Price sources, read 27/10/2026:** AWS Price List API
(`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/us-east-1/index.json`,
publication dates 2026-09-11 to 2026-10-22), the EC2 and EBS price maps on
`b0.p.awsstatic.com`, `docs.fly.io/about/pricing`, and the Claude model price table
(Anthropic, cached 2026-10-06). Where a number is not from one of those, it is marked
`[ASSUMPTION]` and listed at the bottom.

**Bottom line: about $7 a month, worst case about $12, target under $25, billing alarm at $20.**
No line below is a real bill yet. After the first full month, replace this paragraph with
the number from Cost Explorer: `[ANTHONY: number after it runs]`.

---

## 1. The always-on collector (the biggest line)

It must hold one websocket open 24/7, so Lambda (15 minute limit) is out. It needs about
60 MB of RAM and almost no CPU. It needs a public IPv4 address for outbound traffic, because
`stream.aisstream.io` only has an IPv4 address (checked with a DNS lookup on 27/10/2026:
A record 136.243.173.177, no AAAA). That kills the IPv6-only options.

| Option | Compute | Public IPv4 | Disk | Total / month | Notes |
|---|---|---|---|---|---|
| **ECS Fargate Spot, ARM, 0.25 vCPU / 0.5 GB** | ~$2.52 `[ASSUMPTION: Spot ~65% under on-demand]` | $3.65 | 20 GB included | **~$6.17** | AWS restarts it if it dies. A Spot interruption costs 1 to 3 minutes of data. No OS to patch. |
| ECS Fargate on-demand, ARM, same size | 0.25 x $0.03238 + 0.5 x $0.00356 = $0.009875/h = $7.21 | $3.65 | included | $10.86 | Same as above, never interrupted. Our fallback. |
| EC2 t4g.nano on-demand | $0.0042/h = $3.07 | $3.65 | 8 GB gp3 x $0.08 = $0.64 | $7.36 | We patch the OS, run systemd, build an AMI. More to learn, more to break. |
| Lightsail 0.5 GB with IPv4 | $0.00672/h = $4.91 (IPv4 included) | included | 20 GB | $4.91 | Cheapest AWS option, but no IAM role on the instance: writing to S3 needs a long-lived access key, which the brief rules out. |
| Lightsail 0.5 GB IPv6-only | $0.0047/h = $3.43 | none | 20 GB | $3.43 | Cannot reach aisstream (no IPv6). Rejected. |
| Fly.io shared-cpu-1x 256 MB | $2.19 | shared IPv4 free | | $2.19 | Cheapest overall, but not AWS (the design keeps everything on AWS), and S3 writes need cross-cloud credentials. |
| Render background worker, Starter | $7.00 `[ASSUMPTION]` | | | $7.00 | Not AWS, no free tier for workers. |
| Lambda | | | | n/a | 15 minute maximum run time, cannot hold a websocket. |

**Pick: ECS Fargate Spot (ARM).** It is within a dollar of the cheapest AWS option that
satisfies the no-long-lived-keys rule, and it removes all server care. If Spot capacity is
ever a problem, one config change moves it to on-demand Fargate (+$4.69/month). See D-002.

The trap we avoid: putting the task in a private subnet with a NAT gateway. A NAT gateway
is about $32/month before data. We use a public subnet with a public IP and a security
group that allows no inbound traffic at all.

## 2. Storage

Volume estimate: NOAA history shows about 55,000 cargo-ship positions a day across the four
watch boxes. aisstream also sends every other ship type in those boxes (tugs, ferries,
pleasure boats), so assume 10x, about 0.5 to 1 million messages a day, about 0.5 GB of JSON,
about 60 MB a day gzipped `[ASSUMPTION: replaced by the real figure after the first day of
collection]`. That is about 1.8 GB of raw files per month.

| Option | Monthly cost at our size | Notes |
|---|---|---|
| **S3 raw gzip + Parquet tables, read with DuckDB inside the Lambda** | Storage: first month 1.8 GB x $0.023 = $0.04, after a year ~22 GB mostly in Standard-IA at $0.0125 = ~$0.30. Requests: 720 hourly uploads + 43,800 health.json writes = ~$0.23. DuckDB itself: $0 (runs inside the job). | **Pick.** Files are the cheapest thing AWS sells. Parquet is columnar, so a day of positions for 4 ports is a few MB. |
| S3 + Parquet, queried with Athena | Same storage, plus $5 per TB scanned with a 10 MB minimum per query: cents | Good for ad-hoc SQL from the console later. We can add it without moving data. |
| RDS Postgres db.t4g.micro, single AZ | $0.016/h = $11.68 + 20 GB gp3 x $0.115 = $2.30 = **$13.98** | The free tier only covers accounts in their first 12 months (legacy plan). Over half the budget for a database that sits idle 23 hours a day. |
| DynamoDB on-demand | ~$1 to $3 (writes at $0.625 per million `[ASSUMPTION]`) | Cheap, but our questions are "all positions for a port over 3 days", which is a scan, the thing DynamoDB is worst at. |

**Is Postgres worth it?** Not now. It would be worth it if we served an API with many
concurrent ad-hoc queries, or needed transactions. A once-a-day batch job that reads a few
MB does not. See D-004.

Lifecycle rule: `raw/` moves to Standard-IA after 30 days. Processed tables stay in Standard
(they are small and read every day).

## 3. The daily job

| Item | Cost | Notes |
|---|---|---|
| EventBridge Scheduler, 1 run a day | $0 | 14 million free invocations a month. |
| Lambda (container image, ARM, 2 GB, ~2 min) | 240 GB-s/day x 30 x $0.0000133334 = $0.10, inside the perpetual free tier (400,000 GB-s) | Step Functions not needed: one function does the steps in order. |
| ECR (two images, ~300 MB) | $0.03 | |
| NWS API | $0 | Open data, no key. |

## 4. The model (Claude on Amazon Bedrock)

Per day: about 25 incidents x 250 tokens of evidence + a 200 token system prompt = ~6,500
input tokens, and ~1,300 output tokens.

| Model | Price per million tokens (in / out) | Per month |
|---|---|---|
| **Claude Haiku 5.5** (`anthropic.claude-haiku-5-5`) | $0.10 / $0.50 `[ASSUMPTION: Bedrock global endpoint priced like the Anthropic API]` | **~$0.04** |
| Claude Haiku 4.5 (fallback) | $1.00 / $5.00 | ~$0.40 |
| Claude Sonnet 5.5 | $2.00 / $10.00 | ~$0.80 |

Regional (not global) Bedrock endpoints carry a 10% premium; we use the global one.
The model is a rounding error. It is still off by default until the eval says it helps.

## 5. Delivery

| Item | Cost | Notes |
|---|---|---|
| **S3 + CloudFront for the site and the JSON** | $0 at our traffic (CloudFront always-free tier: 1 TB out and 10 million requests a month) | One origin for the HTML and the data, so no CORS, and it is AWS. |
| Netlify (where v1 lives) | $0 on the free plan | Simpler for a static site, but the data lives in S3 and would be fetched cross-origin, and it is one more vendor to explain. Kept as the fallback. |
| Route 53 hosted zone | $0.50 if we move DNS there | Optional. A CNAME at the current DNS host works and costs nothing. |
| ACM certificate | $0 | |
| SES, 1 email a day | 30 x $0.0001 = $0.003 | Sandbox mode is enough to email our own verified address. |

## 6. Operations

| Item | Cost | Notes |
|---|---|---|
| CloudWatch alarms: feed quiet 30 min, daily job failed, billing $20 | 3 x $0.10 = $0.30, inside the free tier (10 alarms) | |
| Custom metric MessagesReceived (via Embedded Metric Format logs) | $0.30, inside the free tier (10 metrics) | |
| Logs: ~1 to 5 MB a day, 14-day retention | ~$0.08 ingest at $0.50/GB, inside the free tier (5 GB) | |
| AWS Budgets, forecast alert at $20 | $0 `[ASSUMPTION: budgets without actions are free]` | |
| AISSTREAM key in SSM Parameter Store (standard, SecureString) | $0 | Secrets Manager would be $0.40/month for the same job. |

## 7. Total

| Layer | Expected | Worst case |
|---|---|---|
| Collector (Fargate Spot ARM + IPv4) | $6.17 | $10.86 (on-demand) |
| S3 storage and requests | $0.30 | $1.00 |
| Lambda, Scheduler, ECR | $0.03 | $0.20 |
| Bedrock | $0.04 | $0.40 (Haiku 4.5) |
| CloudFront, SES, ACM | $0.00 | $0.50 (Route 53) |
| CloudWatch | $0.00 | $0.70 (no free tier left) |
| **Total** | **~$6.55** | **~$13.66** |

Budget: alarm at $20 (forecast and actual), hard target $25.

## Assumptions to check after the first bill

1. Fargate Spot ARM runs about 65% under on-demand (AWS publishes Spot prices per region
   and they move; "up to 70%" is the advertised range).
2. Bedrock's global endpoint price for Claude Haiku 5.5 matches the Anthropic API price.
3. Message volume of 0.5 to 1 million a day across the four boxes.
4. Render Starter worker at $7, DynamoDB writes at $0.625 per million (not used, comparison only).
5. AWS Budgets without actions are free.
6. Free tiers: CloudWatch (10 alarms, 10 metrics, 5 GB logs), Lambda (400,000 GB-s),
   CloudFront (1 TB) are the always-free kind, not the 12-month kind.
