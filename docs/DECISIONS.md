# Decisions

One entry per trade-off. Each says what we picked, what we rejected, and why. Entries are
never deleted; a reversed decision gets a new entry that points back.

Format: **D-NNN, date, title.** Decision. Alternatives. Why. How we would know it was wrong.

---

**D-001, 26/10/2026, Rules detect, the model explains.**
Five deterministic detectors decide what goes in the brief. Claude only rewrites the
template sentences, and every number it writes must exist in the evidence or the template
wins. Alternative: let the model read positions and decide what is late. Why: we must grade
ourselves; a rule can be graded and fixed, a prompt drifts. Same pattern as v1.
Wrong if: the template sentences turn out to be good enough that the model adds nothing
(then we leave it off and save the dependency).

**D-002, 26/10/2026, Collector on ECS Fargate Spot (ARM, 0.25 vCPU, 0.5 GB), public subnet, no NAT.**
Alternatives and prices in COST.md section 1. Why: ~$6/month, AWS restarts it on failure, no
OS to patch, IAM task role (no long-lived keys). Lightsail is cheaper but has no IAM role.
IPv6-only options cannot reach aisstream (no AAAA record). Wrong if: Spot interruptions
leave visible gaps more than once a week; then switch the capacity provider to FARGATE
(on-demand, +$4.69/month), a one-line change in `infra/stacks.py`.

**D-003, 26/10/2026, One websocket connection, subscription by bounding box, all ship types received.**
aisstream allows 3 connections; we use one. We filter by box, not by MMSI, because we do not
know in advance which ships will come. aisstream cannot filter by ship type, so we receive
tugs and ferries too and drop them in the pipeline. Wrong if: bandwidth limits start
dropping messages; then add an MMSI filter (up to 200) built from yesterday's cargo ships.

**D-004, 26/10/2026, Storage is S3 + Parquet, read with DuckDB inside the job. No database.**
Alternatives: RDS Postgres (~$14/month, idle 23 h a day), DynamoDB (bad at time-range scans),
Athena (fine, can be added later on the same files). Why: cheapest, simplest, and the job
reads a few MB a day. Postgres becomes worth it if we add an API with ad-hoc queries.
Wrong if: the daily job needs more than a few minutes to read history.

**D-005, 26/10/2026, Persist first, process later.**
The collector writes every message to an hourly file before anything else, and never parses
beyond JSON. Why: aisstream has no replay. A bug in a detector can be fixed and re-run on
the raw files; a dropped message is gone. Cost: raw storage, about $0.04 a month.

**D-006, 26/10/2026, Infrastructure as code with AWS CDK in Python.**
Alternative: Terraform. Why: one language for the whole project (Python), CDK generates
least-privilege IAM from `grant_*` calls, and `cdk synth` shows the CloudFormation it will
create so every resource can be reviewed before "go". Terraform would be the pick in a
multi-cloud shop. Wrong if: CDK version churn costs more time than it saves.

**D-007, 26/10/2026, Daily job is one Lambda (container image, ARM) triggered by EventBridge Scheduler at 11:07 UTC.**
Alternative: Step Functions. Why: the steps are sequential and finish in about two minutes;
one function with clear logs is easier to debug. Container image because DuckDB + Shapely
exceed the 250 MB zip limit comfortably only as an image. The brief covers the previous UTC
day, published around 06:07 in New York and 03:07 in Los Angeles.
[ASSUMPTION: "every morning" means US Eastern morning, so the job runs at 11:07 UTC.]

**D-008, 26/10/2026, Site and JSON on S3 + CloudFront, not Netlify.**
Why: one origin for HTML and data (no CORS), free at our traffic, all on AWS. Netlify stays
the fallback and still hosts v1 until "publish". The domain stays where it is; at publish we
point it to CloudFront with a CNAME. [ASSUMPTION: DNS for themiddlewatch.com stays with its
current host.]

**D-009, 26/10/2026, Model: Claude Haiku 5.5 on Bedrock (`anthropic.claude-haiku-5-5`), Haiku 4.5 as fallback, off by default.**
Why: cheapest current Claude on Bedrock (~$0.04/month for our volume). Called through the
Anthropic SDK's `AnthropicBedrockMantle` client (the Messages API on Bedrock), IAM action
`bedrock-mantle:CreateInference`. A stronger model only if the eval shows Haiku sentences
fail the numbers check more than 5% of the time. [ASSUMPTION: Haiku 5.5 access on Bedrock is
granted to our account; the browser prompt 01 checks it. If not, we use Haiku 4.5, which is
open to all Bedrock customers.]

**D-010, 26/10/2026, "Container ships" means AIS ship types 70 to 79 and length 100 m or more.**
AIS has no "container ship" code; 70-79 is "cargo", which also includes bulkers and car
carriers. Length filters out small coastal cargo boats and barges. Some non-container ships
remain (we saw a dredge broadcasting type 7x in Houston). Wrong if: the brief fills with
bulkers; then add a name / IMO allowlist from a public container fleet list.

**D-011, 27/10/2026, The NOAA back-test can only grade the anchor-queue and arrival detectors.**
Found while building: NOAA MarineCadastre daily files have no destination and no ETA columns
(they are position reports with ship type and size). So ETA slip, destination change and the
"late versus 72 h ETA" grading cannot be back-tested on NOAA history. What we do instead:
(1) back-test anchor queue and arrival on NOAA (done for 27 to 30 June 2026, and scripted for
30 to 60 days), (2) start the live collector as soon as the key is in place, so our own
recorded aisstream files become the ETA back-test set, (3) publish precision and recall only
once at least 30 days of live data have been graded, with the count of graded arrivals next
to every number. This changes the brief's plan; it does not weaken the honesty rule.

**D-012, 27/10/2026, Port polygons are hand-drawn rectangles, checked against real stops.**
Source: 33 CFR Part 110 anchorage descriptions and NOAA charts, then checked against where
cargo ships actually sat still (SOG under 0.5 kn) in NOAA AIS for 27 to 30 June 2026. The
clusters matched: San Pedro Bay outer anchorage, Tybee Roads offshore, Bolivar Roads /
Galveston, and the Upper Bay anchorages for New York. Rectangles over-count a little at the
edges. Wrong if: the arrival detector fires on ships passing through; we would then move to
real polygons from the NOAA ENC anchorage layers.

**D-013, 27/10/2026, Arrival needs 6 hours outside first.**
Found on real data: ships shifting between Port Newark and Bayonne step outside the polygon
for minutes and were counted as arriving again (GSL ELENI three times in four days). Rule
added: a re-entry within 6 hours of the last report inside is a berth shift, not an arrival.
Threshold in `config/thresholds.yml`.

**D-014, 27/10/2026, Waits that started before our data are shown as "at least".**
Found on real data: a ship already at anchor when the window starts had its wait cut at the
window edge. The evidence now carries `wait_started_before_data` and the sentence says "at
least". Never present a lower bound as an exact number.

**D-015, 27/10/2026, Shared code lives in `mw/` (structure change).**
The brief's layout had no home for code used by every stage (config loader, geometry,
record types, the daily runner, the CLI). Added `mw/`. Everything else follows section 9.

**D-016, 27/10/2026, Front end: Astro, static output, no map tiles.**
Alternative: Vite + React. Why: the site is mostly text and numbers that change once a day;
Astro ships zero JavaScript by default and builds plain HTML. The port maps are drawn as SVG
from our own polygons and positions, so there is no tile provider, no API key and no usage
policy to respect. Wrong if: we need rich interaction; Astro can host React islands then.

**D-017, 27/10/2026, Secret scanning with gitleaks in CI, plus our own text checks.**
gitleaks runs on every push over the full history. A second script fails the build on em
dashes in docs and site copy, on files over 5 MB, and on any `.env` file. GitHub's own secret
scanning and push protection are switched on in repo settings (browser prompt 05).

**D-018, 27/10/2026, Grading definitions.**
Late = arrival more than 12 h after the ETA broadcast 72 h before arrival (from the last ETA
broadcast in the 24 h before that mark). Called late = an ETA slip incident in the days from
96 h before arrival to arrival. Arrivals with no ETA around the 72 h mark are "ungradeable",
counted and shown, never dropped. Calls whose ship never arrives within 5 days of its ETA
are "calls without arrival", shown separately. All thresholds in config.
[ASSUMPTION: 12 h is the tolerance an import desk would call "on time" for an ocean arrival.]

**D-019, 27/10/2026, Pushes go to `main` and to the session branch.**
The brief says push to `main` of `middle-watch-private`. The coding session was also given a
working branch; both are pushed with the same commits. [ASSUMPTION: that is what was meant.]

**D-020, 27/10/2026, No AWS call was made from the build session.**
The session environment had AWS credentials in its variables. They were not used: no
`cdk deploy`, no Bedrock call, no S3 write. `cdk synth` ran with the credentials removed from
its environment. Anthony should check whether those credentials belong in that environment.

**D-021, 27/10/2026, Fixtures.**
Detector tests run on a real NOAA slice (3 ships, Houston, 27 to 30 June 2026). The
aisstream-format fixture is real NOAA values in the documented aisstream envelope, labelled
as such, because no aisstream key was available in the build session. `scripts/record_fixture.py`
replaces it with a true recording in two minutes once the key is in `.env`.

**D-022, 31/10/2026, Predictions are a write-once log of scores, graded without hindsight.**
Each day writes `processed/predictions/day=D.json` with, for every ship that broadcast an ETA,
the raw scores (ETA move in hours, destination queue) and `input_cutoff` (end of day D). A
re-run never overwrites it; different content is saved as `.rerun-<time>.json` and ignored by
the grader. The grader only uses a prediction for an arrival if its inputs ended before the
arrival. Found while building: the previous grader counted calls from the arrival day itself,
whose inputs could include the arrival (a hindsight leak). The data bucket is versioned in
CDK so an overwrite in S3 is recoverable too.

**D-023, 31/10/2026, Every metric is shown next to three baselines.**
"Never late" (trust the ETA), "always late" (its precision is the base rate) and "queue at
destination" (median wait of 12 h or more). Our ETA-slip detector is only worth its code if it
beats them. A baseline is judged on every graded arrival, even ships we logged no prediction
for (a bug in the first version, caught by a test: "always late" skipped those ships).

**D-024, 31/10/2026, Thresholds are tuned on earlier arrivals and reported on later ones.**
The sweep tries ETA-slip thresholds of 1 to 24 h, picks the best F1 on the first 60% of
arrival days and reports the result on the last 40%. Below 10 graded arrivals in either part
it picks nothing and says so. The configured 6 h stays until the sweep has enough data.

**D-025, 31/10/2026, Anchorage polygons corrected after cross-checking ships' own status.**
Ships report "at anchor" (status 1) and "moored" (status 5). Comparing that with our detector
on 27 to 30 June found three errors: the NY/NJ rectangle reached the Brooklyn piers (UHL
FUSION, moored at a pier, was our top incident at "85 h at anchor"); Houston's offshore
anchorages run south to 29.09, outside our box; LA/LB ships anchor inside the breakwater, which
we treated as the harbor. Polygons fixed. Then checked on days NOT used for the fix (13 to 15
June): anchor agreement 66% to 85%, anchor coverage 55% to 87%, NY/NJ agreement 5% to 97%,
the same Brooklyn error (UHL FELICITY) gone. Not yet fixed, on purpose: Savannah shows 12% of
self-reported anchoring outside our box on the hold-out days; fixing it on those days would
use up the hold-out. Next round, with a fresh hold-out week.

**D-026, 31/10/2026, An arrival must stay inside the harbor for an hour.**
The new LA/LB shape created a corner that departing ships clip for a minute (DENNISAN,
KING MILO), counted as arrivals. Rule: a ship seen outside the harbor again within
`arrival.min_dwell_hours` (1 h) of entering has not arrived. Arrivals confirmed by berthing
within 12 h: 98% (57 of 58) on 27 to 30 June, 100% (39 of 39) on 13 to 15 June.

**D-027, 31/10/2026, Hand labels are the referee for the arrival detector.**
`scripts/label_arrivals.py` samples detected arrivals and near misses, plots each track, and
writes a CSV with an empty label column. Which cases we detected is in a separate key file,
so the labeller judges the picture and not our answer. `scripts/score_labels.py` turns labels
into detector precision and a count of missed arrivals. Below 20 labelled cases it says the
numbers are anecdotes.

**D-028, 31/10/2026, Coverage is reported next to accuracy.**
Share of arrivals that could be graded, with the reasons the others could not, per port.
A good precision on a small, self-selected share of ships is a different claim from a decent
one on most of them.

**D-029, 05/12/2026, The Inbox Agent is built here, on NOAA history. The live collector is parked.**
The Middle Watch Inbox Agent (plan kept outside the repo) is built in this repo.
Vessel facts come from NOAA AIS history, which needs no key and no cloud. The public demo
replays stored runs, so nothing calls a model in public. Alternative rejected: finish the live
aisstream collector and the AWS deploy first. That would block on the key and the "go" and
add nothing the inbox needs. The collector, CDK stack and site stay as they are, parked.
Wrong if: "runs every day on AWS" turns out to matter more than a measured inbox agent;
then the collector comes back after M8, and its cost estimate is already in COST.md.

**D-030, 05/12/2026, Positioning A, the name Middle Watch is kept.**
One sentence: "Middle Watch reads an ocean import desk's shared inbox, finds the container,
looks up the real vessel position and the real free time, drafts the reply, and never sends
it." Tagline: "Every answer checked. Nothing sent without a person." The name is on the
project's existing links and themiddlewatch.com. In prose it is written "Middle Watch" (two words, as
on the domain); in code it stays `middlewatch`. Only text a person reads is renamed: README,
site copy, page titles, meta description, repo description. Package, command (`mw`), CDK stack
and metric names stay, because renaming them breaks tests and infrastructure and no reader
sees them. Nothing public changes before "go".
Alternatives rejected: B "Every number has a source" (a strong second paragraph, too
technical to open with), C "From ship to inbox" (leads with the old project, not the user),
a new name (loses the existing links and domain).
Wrong if: readers take "inbox agent" for a generic email bot; then lead with the import
desk and the real vessel and tariff lookups, not the inbox.

**D-031, 05/12/2026, The Inbox plan reconciled with this repo.**
1. `detect_exceptions` uses this repo's detectors (ETA slip, anchor queue, destination
   change, weather, arrival) on real AIS. v1's five (vessel swap, routing change, dwell, ETA
   drift, transit time) ran on simulated journeys; vessel swap and routing change come back
   at M4 only if the shipment table needs them.
2. NOAA history has no ETA and no voyage number (D-011), and voyage numbers come from the
   carrier, not the ship. In `vessel_voyage`, `imo` and `ata_real` are REAL; `eta_scheduled`
   and `voyage` are SYNTHETIC.
3. NOAA history runs January to June 2026, so the synthetic emails are dated in June 2026.
4. The ports are the four already built: Los Angeles / Long Beach, Savannah, Houston, New
   York / New Jersey. Tariffs: Maersk, Hapag-Lloyd and CMA CGM for those four.
5. The 40,000 rows vs 39,849 unique identifiers wording lives only in the public repo. It is
   fixed at "publish" under the v1 tag. It is not touched now.

**D-032, 05/12/2026, Some vessel names are never featured.**
The builder keeps this project apart from their own work, so some ships seen in public AIS
for our ports are never named. They stay in raw counts
(queue length, ships per day), because removing them would make those numbers wrong. They
never appear in a featured sentence, example, screenshot, README line or demo, and never in
the Inbox Agent shipment table, whose carriers are Maersk, Hapag-Lloyd and CMA CGM only.
Found on 05/12/2026: the back-test sample data in `site/sample-data` (27 to 30 June 2026)
contains such ships, including one featured sentence in `latest.json`, which the Today page
shows. The README example ship is not one of them.
How it is enforced, with no name in code or docs:
1. The name prefixes live only in the local environment: `MW_EXCLUDED_VESSEL_PREFIXES`
   (in `.env` or set in the shell). The featured-sentence filter reads it; it is empty by
   default, so the public code shows no name. To build: the filter, and the empty variable
   listed in `.env.example`.
2. The same name goes in `MW_FORBIDDEN_WORDS`, which `scripts/publish.sh` (line 65) checks over
   the whole export, case-insensitive. Today the script reads it from the shell only; to build:
   load it from `.env`. Until the sample data is regenerated through the filter, this check
   fails the publish, which is the intended guard.
3. A by-hand check of the README, site and demo before every publish.
Limit: AIS has no operator field, so code can only match the ship name. A chartered ship under
another name cannot be caught from AIS; that is why step 3 stays.
Alternative rejected: drop those ships from the data entirely. The anchor queue and ship counts
would then undercount real congestion, which breaks the honesty rule.

**D-033, 05/12/2026, BRIEF.md does not go public.**
BRIEF.md holds private planning notes. It stays in the private repo. This is already enforced:
`scripts/publish.sh` line 62 fails the publish if BRIEF.md, STATE.md, docs/LEARN.md or
docs/PUBLISH.md is in the export. Confirmed by reading the script on 05/12/2026, not a new
assumption. Every document that is exported (README, docs/ARCHITECTURE, COST, DECISIONS,
RUNBOOK) must hold nothing from those notes; the forbidden-words check (D-032) covers them too.

**D-034, 05/12/2026, The README "Live site" line stays out until the site is really live.**
The current README links themiddlewatch.com as the live site with a placeholder. The site
serves an earlier version and the new one is not built. The line comes back only when the
new site answers at the domain and was checked in a browser. Same for the /health link.

**D-035, 05/12/2026, The em dash in the public README is fixed at publish, before the v1 tag.**
The public `middle-watch-agent` README contains an em dash ("Simulated feed", then an em dash,
then "journeys"), against the no em dash rule. The public repo is not modified until "publish"
(BRIEF.md section 2). At publish, in this order:
1. One commit on the public `main` replaces that em dash with a period, so the preserved
   earlier version is clean too.
2. `scripts/publish.sh` tags that commit `v1` (a tag freezes content, so the fix must come
   before it).
3. The new README replaces the old one. It passes the em dash scan in `scripts/publish.sh`
   (line 55), which fails the publish on any em dash in .md, .astro or .html files.
[ASSUMPTION: changing one punctuation mark before the tag does not change what v1 claims, so
it does not break the rule that v1 is preserved as it was.]
Wrong if: anyone reads the v1 tag as an exact snapshot of the old site; then tag first and
fix in the new README only.

**D-036, 07/12/2026, The inbox demo set: 31 emails written in the build chat, separate from the eval set.**
A fictional freight forwarder (Halyard & Finch Forwarding, `.example` domains, 555 01xx
phones) receives 31 emails on 30 June 2026: the 12 tags plus 4 traps (bank details change,
prompt injection, missing ID, wrong check digit). Suspicious is 2, not 1, because the two
security traps are separate emails. Files: `inbox/synthetic_emails.json`, answer key
`eval/inbox_answer_key.json` (the agent code never reads it; a test at I2 enforces this), runs
in `runs/`. `data/` is not used because it is gitignored. All three files are built and
checked by `scripts/build_inbox_demo.py` (check digits, tag counts, no em dash, forbidden
words from `MW_FORBIDDEN_WORDS`, every customer present). The accuracy strip is labelled
"SYNTHETIC demo set, written with the builder, not a held-out test"; the held-out set from a
separate agent (plan M3) remains the only eval number. A forwarder, not a carrier, because the
tags are questions asked of whoever handles the freight. Priority P1 to P3 is a code rule over the tag and an extracted deadline.
The page is built in this repo's Astro site (the React app is in the public repo).
Alternatives rejected: 30 emails with the injection hidden inside another tag (mixes two
lessons in one email); a carrier desk mailbox (too close to the builder's own work); using the demo
score as the eval (same author for test and solution).

**D-037, 07/12/2026, Shipment records sit on real vessels; lookups never use the future.**
`inbox/shipments.json` (SYNTHETIC) links each of the 25 demo containers to a customer, a
house B/L, a booking and a vessel. The 11 vessels are REAL: name and IMO taken from the NOAA
AIS back-test of 27 to 30 June 2026, each seen at the port listed (IMO check digits pass in
code). Carriers are Maersk, Hapag-Lloyd and CMA CGM only; the carrier is inferred from the
vessel name ("EXPRESS" for Hapag-Lloyd) and not checked against fleet lists, so that link is
labelled SYNTHETIC. Scheduled ETA, discharge and gate out times are SYNTHETIC, chosen to be
consistent with the real arrival seen in AIS. Rule for every lookup: a vessel position or
arrival used for an email must come from AIS data at or before the email's received time
(same no hindsight rule as D-022). Example: CMA CGM POINTE-NOIRE was really at anchor off
Savannah from 29 Jun 13:49 ET; emails E08, E27 and E29 are built on that.
Alternatives rejected: vessel names from memory (unverifiable), real container numbers (would
point at real cargo), letting lookups read the whole day (hindsight).

**D-038, 07/12/2026, Inbox page design brief.**
Decided in 7 design questions. Five lines:
1. Goal: in 10 seconds a reviewer sees one click triage the messy inbox and one trap caught
(the bank details change is escalated, never replied to).
2. Look: a classic three pane mailbox (familiar and dense, like the tools ops teams use), 14 px
text, taller rows; the agent panel on the right is modern (chips, spacing) with Draft, Why and
Checks tabs. No send button anywhere.
3. The panel opens on Draft for routine emails and on Why for flagged ones (traps,
escalations, disputes).
4. An Agent off/on switch, then a 1 second re-sort with P1 on top. The page replays a stored
run from `runs/`; it never calls a model. The top bar counter shows "0 sent".
5. Tag colors are risk coded: red only for risk (suspicious, damage claim, billing dispute),
amber for time pressure (release hold, delivery appointment, follow up), blue or grey for the
rest. Every chip has a text label and the colors differ in lightness (readable in grayscale).
The demo video is not planned yet; the page is designed for the product, not for the video.
Alternatives rejected: a modern look everywhere (less familiar to ops users), a dark control
room look, one color per tag (red stops meaning risk), a slow one by one tagging animation
(looks fake for a replayed run).
**D-039, 08/12/2026, Rules-only baseline first; the agent can never send and never sees the key.**
A keyword-and-code agent (`mw/inbox_agent.py`, rules-v1) sets the bar on the demo set before
any model runs. Its score (`runs/2026-06-30_inbox_score.json`) is labelled SYNTHETIC and is not
an evaluation: the rules were written with the 31 emails in view and checked against the key,
so 31/31 tags says nothing about new emails. Actions are limited to draft, escalate, tag_only
and ask_for_id. Tests fail the build if the agent code reads `eval/`, contains a send call, or
if the committed run no longer matches the code. The address book (`inbox/directory.json`,
SYNTHETIC) tells the agent who is a customer, a partner or a colleague.
Alternatives rejected: start with Claude directly (no baseline to beat, and it costs money
before we know what good looks like); score the rules on the demo set as accuracy (same
author for test and solution).
Wrong if: the held-out set (M3) shows the rules near the model's score; then the model is
only worth it for drafts, not for tags.

**D-040, 08/12/2026, Vessel positions come from a committed REAL AIS snapshot, read up to the email's time.**
`inbox/vessel_positions.json` holds the NOAA AIS reports of the 11 demo vessels inside their
port's watch area, 27 to 30 June 2026 (one every 15 minutes plus every change of zone or of
moving/stopped), cut by `scripts/build_vessel_snapshot.py` from the back-test data. It is
committed (275 KB) so the agent, the tests and CI run with no download and no key.
`mw/vessels.py` answers "where was this ship when the email arrived" from reports at or before
that time only. States: at berth (in the harbor polygon and stopped or moored), at anchor
(anchorage polygon and stopped), moving in harbor, underway. If the last report is more than
3 hours old the answer is "last seen at ... , most likely left the port", because the back-test
keeps nothing outside the watch area. A state already true at our first report is shown as
"since at least". Times are shown in the mailbox's zone (ET), also for Los Angeles ships.
Alternatives rejected: query the full NOAA files at run time (needs a 1 GB download per day on
every machine and in CI); use the shipment table's synthetic ETA (not a fact).
Wrong if: a ship anchors outside our rectangles (D-025 found 12% of Savannah anchoring outside
the box); then the answer says "underway" for a ship that is waiting. The fix is the polygon
round planned in D-025, not the lookup.

**D-041, 08/12/2026, Free time and charges come from the carrier's published tariff; math in code; no tariff, no amount.** Replaced by D-043 the same day: the carrier tariff was removed.
`inbox/tariffs.json` (REAL) holds the Maersk U.S. import demurrage and detention tariffs as
published on maersk.com (the PDF file names say 01 Jan 2026, the documents say effective
20 Jun 2026, until further notice) and the free time start rules from Maersk's U.S. import
page, each with its source URL and the quoted rule. `mw/charges.py` computes the last free day
and the charge per tier: free time counts working days (Monday to Saturday), every calendar
day after it is billed, and tier day numbers continue after the free days. The agent runs it
for free time and delivery emails that get a draft, up to the date the customer named (or
today if none), demurrage from discharge, detention from gate out. Hapag-Lloyd and CMA CGM
refused automated access (HTTP 403) on 8 Dec 2026, so their tariffs are marked not loaded and
the agent gives no amount for them, only "check the carrier's tariff or the contract".
Assumptions, said in every answer: standard tariff (a service contract can differ); terminal
closures and holidays are not loaded. New York / New Jersey uses the Newark table and the
Newark 06:00 rule because the terminal is not in the shipment data; Savannah uses Maersk's
default rule (08:00 on the first business day after discharge, Monday to Friday).
Alternatives rejected: let the model read the tariff and say the amount (money is code's job);
estimate Hapag-Lloyd and CMA CGM from Maersk's figures (a made-up number with a dollar sign).
Wrong if: a real customer's contract terms are what they ask about (most large shippers have
one); then the tariff answer is only a ceiling and the contract table must be loaded first.

**D-042, 08/12/2026, Names on the private list are replaced at the source; counts stay whole.**
Builds what D-032 asked for. `mw/privacy.py` reads the prefixes from
`MW_EXCLUDED_VESSEL_PREFIXES` (the shell, else that one line of the gitignored `.env`; no
name in code). `mw/run.py` replaces a matching ship's name with "A ship (name not shown)"
right after names are read, before any sentence, table, accuracy row or model call uses it;
`eval/grade.py` does the same for arrivals saved earlier. Counts, waits and grades use the
MMSI, so they do not change. A prefix matches whole first words only. The replacement is a
name, never empty, because the sentence template would otherwise fall back to the MMSI,
which still identifies the ship.
The site sample data was rebuilt with the filter on 08/12/2026 from the same back-test data:
rebuilt without it, the output is identical to the October files (0 differences); with it,
exactly 22 name fields change (12 arrivals, one featured sentence, its incident and its queue
row, in the daily files and `latest.json`) and no number changes.
Tests run with the list empty (`tests/conftest.py`), and use a made-up prefix on the real
Houston fixture to check that the name is gone, no MMSI appears, and every count is equal.
Alternatives rejected: drop those ships (wrong queue counts, D-032); hide them only in the
site's pages (the JSON would still carry the names, and the model would still see them).
Wrong if: a ship sails under another name (AIS has no operator field), which is why the
by-hand check before publish stays. To do at deploy (I4 gate): the daily job in AWS needs
the same variable, from a GitHub secret passed at deploy time, never written in `infra/`;
until then the live site would show the names. Also: the site build prefers local
pipeline output (`data/site`, then `data/backtest/site`, both gitignored) over the sample
data, so a local copy made before 08/12/2026 still carries the names; refresh it before any
screenshot (copy `site/sample-data` over `data/backtest/site`, the same run, filtered).

**D-043, 08/12/2026, Charges come from public terminal tariffs, never from carrier websites.**
Anthony's call: do not browse ocean carrier sites for detention and demurrage. The carrier's
figures for one container (last free day, charges due) come later from a per-container lookup.
The Maersk tariff of D-041 is removed. `inbox/tariffs.json` (REAL) now holds two marine
terminal tariffs in the version in force on 30 June 2026, the demo inbox date (no hindsight,
as for AIS in D-040):
- Port Houston Tariff No. 14, effective 1 Apr 2026 (Barbours Cut): 7 calendar days free from
  the first 6:00 AM after receipt (taken as discharge), then $35.79 a day for a 20 ft box and
  $71.55 for 40 ft or more, plus a $48.53 dwell fee from the 8th day after free time. The
  September 2026 edition was not used: it was not in force in June.
- Maher Terminals schedule revised 2 Feb 2026, rates effective 1 May 2026, as posted by the
  Port Authority of NY and NJ: 4 Working Days free from the gate opening on the first Working
  Day after the box is grounded, then $222, $291, $507 a day by tier.
Assumptions, said in the answers: demo boxes sit at Barbours Cut and at Maher (SYNTHETIC: the
shipment table has no terminal); Maher's gate days are Monday to Friday (a Working Day is any
day its gate is open, and the gate calendar is not loaded); holidays are not loaded. Money is
counted in exact cents (Decimal) and stored as strings.
Not loaded, so no amount: Savannah (the Georgia Ports Authority storage rates were read, but
its free time rule, Rule 34-505, could not be fetched in its June 2026 version) and LA/LB (the
Port of Los Angeles refused the download). Refused downloads were not retried by posing as a
browser. Detention gets no amount: it is the carrier's charge for its equipment, never in a
terminal tariff.
The answers say "terminal charges" and that the carrier's own free time and charges are
separate, because a terminal may bill the carrier, not the cargo (the Georgia Ports Authority
says so; Maher may follow the carrier's provisions).
Alternatives rejected: keep the carrier tariff (Anthony's call); use the newest terminal
tariffs (hindsight for June emails); estimate Savannah and LA/LB from other ports.
Wrong if: a reviewer reads a terminal charge as what the customer pays; then the per-container
carrier lookup has to come before any demo that shows money.

**D-044, 08/12/2026, Drafts come from fixed templates over the lookups first; the model must beat them.**
`mw/drafts.py` (template-v1) writes a reply for the 21 emails a person may answer (19 drafts,
2 requests for a valid ID). A draft uses only what the lookups returned (shipment record, AIS
position, terminal charges) plus fixed phrases, in English or Spanish. What needs reading the
email (a trucker's options, a new address, a third party's document) is never guessed: it is a
highlighted [TO DO] in the body and a "Before sending" item for the person approving. No send
action exists; the page's buttons are disabled.
Tests fail if a draft holds a dollar amount, a date or a time that no lookup returned (and the
email did not mention), names a never-recipient, guesses the number behind a bad check digit,
promises a delivery or berth date, or gives an amount without saying the carrier's own charges
are separate. That test found one real gap during the build: a harbor arrival time converted
in the draft itself; the vessel lookup now returns it in local time (`first_in_harbor_local`).
Answer key: after D-043, four entries still expected carrier tariff amounts (E02, E12, E13,
E14). They were changed, in the key and in its generator, to "no amount, confirm with the
carrier" and to the Port Houston terminal tariff. The key changed because the specification
changed, before any draft was scored against it; no score depends on it yet.
Not measured yet: how many of the key's "must say" points the drafts meet. That needs a person
or a judge model (M5, M7). By reading, the templates miss what needs comprehension: E03 (the
trucker's two options and deadline), E15 (the new address read back), E16 (who sends the
commercial invoice).
Alternatives rejected: drafts by a model now (it costs money, and without a baseline there is
nothing to beat); no drafts until M5 (the page would show nothing a desk could use).
Wrong if: people approving these drafts mostly rewrite them; then templates are not a useful
baseline and the comparison at M7 should be model vs a person's own reply.

**D-045, 08/12/2026, On a phone the inbox page shows one pane at a time.**
At 760 px wide or less, `site/src/pages/inbox.astro` shows the email list; tapping an email
shows that email with its Draft / Why / Checks panel below it, and a "← Inbox" button goes
back to the list at the same row. The header counters wrap to their own line. Desktop keeps
the three panes side by side; nothing on the page changed what it says.
Checked with Playwright at iPhone 13 size (390 px): no sideways scroll on the list, an email or
Checks; back returns to the list; desktop shows three panes and no back button; no page errors.
This check is not in CI (CI does not run a browser); Anthony checks it by hand at gate I3.
Alternatives rejected: three squeezed panes (unreadable at 390 px); a separate mobile page
(two pages to keep in step).
Wrong if: people on a phone need the list and the email together; then a bottom sheet.

**D-046, 08/12/2026, Drafts greet by first name and say only dates (Anthony's review).**
Anthony read the drafts at gate I3: too much detail. Now a draft opens "Good morning Walt," (an
email received before noon) or "Good day Walt,"; Spanish "Buenos días" / "Buenas tardes". If
the reply goes to someone other than the sender, or the sender is a shared mailbox, it greets the
company's team ("Good morning Pinecrest Tile Imports team,"), because the address book holds no
person names. Vessel and discharge facts are one short sentence with a date and no clock time
("CMA CGM POINTE-NOIRE arrived at Savannah on June 29 and is waiting at anchor for a berth.
Discharge of KVLU2544633 is not confirmed yet; information should be available soon."). The
same sentence for two containers is written once.
Not done: "should berth on June 30". AIS shows the ship waiting at anchor; nothing in our data
gives a berth time, and a guessed date is a promise the desk may not keep. A test keeps it out.
If a berth schedule (terminal vessel schedule) is loaded later, its date can be quoted with its
source.
Back check the same day: vessel dates were taken from the UTC timestamp; a position at 02:00
UTC on June 30 (22:00 ET on June 29) would have said June 30. No demo email hit it. The vessel
lookup now returns the date in the email's own time zone, and a test covers the evening case.
Wrong if: customers ask for times again; then add the time back for berth and discharge only.

**D-047, 09/12/2026, Terminal charges checked to the cent against the tariff text (M4).**
Every rule in `mw/charges.py` was re-read against the clause it implements (Port Houston Tariff
No. 14 of 1 April 2026, Subrules 093 and 093A; Maher Terminals schedule of 2 February 2026,
Section IV). `tests/test_charges_cents.py` holds 16 cases worked out by hand from those clauses
(6:00 a.m. boundary, weekend landings, tier and dwell fee boundaries, 20/40/45 ft, gate out),
and two deliberate bugs were planted to see the tests fail; both were caught.
Found and fixed: Maher starts free time at the gate opening of the same working day when the
box lands before the gate opens (Section IV.2); the code always started the next day. The gate
hour is not in the tariff: 8:00 a.m. is assumed and shown. No demo answer changed (E11 landed on
a Sunday).
Now shown with each answer, because the tariff says so and the code does not apply it: at Maher
the terminal may apply the carrier's demurrage terms instead of its own schedule; Maher's
refrigerated and special equipment rules; Port Houston's 10 free days for a customs exam or USDA
hold, and its Excessive Import Dwell Fee (only after public notice).
Checked and right: import rates at Maher are on page 23 (the same figures also appear in the
export section); Houston counts calendar days and gates open at 6:00 a.m., so whole days are
exact; the Sustained Import Dwell Fee is charged on top of demurrage from the 8th day.
Wrong if: Maher's posted gate hours differ from 8:00 a.m.; then change one number in
`inbox/tariffs.json`.

**D-048, 09/12/2026, A ship seen in the harbor and now outside it is leaving, not approaching (M2).**
Preparing the M2 hand check showed that MAERSK KANSAS (E19), after two days in Houston, was
18.7 then 33.3 nautical miles from the Galveston entrance in 80 minutes: leaving. The vessel
lookup called it "underway in the port approach", and a status draft would have said "is
approaching Houston". Now a ship that is underway outside the harbor after positions inside it
is marked outbound: "left the harbor at ... after its call, heading out", and in a draft "has
left Houston after its call". The rule uses only the AIS history, no heading and no map. No
demo draft changed (E19 is a release hold reply with no ship sentence); its Checks text did.
The hand check (`eval/m2_hand_check.csv`, filled in Google Sheets) stays Anthony's: the column
of readings from coordinates is marked as a first pass, not the check.
Wrong if: a ship shifts from a berth to the outer anchorage and back; then it is not leaving,
and the anchorage zone handles it (at_anchor), but a ship drifting in the approach would not.
M2 result, 09/12/2026 (REAL positions, checked by Anthony on satellite maps): 10 of 10 ship
answers match what he saw, after the D-048 fix; before it, 9 of 10 (row 8 called a departing
ship approaching). He named the terminal for DELAWARE EXPRESS (APM, Terminal Island). Filled
sheet: `eval/m2_hand_check_filled.csv`. Small sample, one day, chosen to cover every status: it
shows the statuses mean what they say, not an error rate.

**D-049, 13/12/2026, Held-out test: frozen rules, separate writer, blind human labels (M3).**
rules-v1 is frozen at commit a977379 before any held-out email exists. A separate assistant
writes 50 emails and a key without seeing the agent's code or the demo set; Anthony labels them
blind and his labels are the truth. The agent runs once on the set and the score is reported as
it comes out. Protocol in `eval/heldout/README.md`. Cost: none (no paid model call).
Alternatives rejected: writing the set myself (I wrote the rules, so I would test my own blind
spots); scoring against the writer's key alone (a model's labels are not the truth).
Wrong if: the writer's emails turn out too close to the demo set (same phrasings); then the
score flatters the rules, and a set written by people is needed.

**D-050, 13/12/2026, Held-out score of rules-v1: 59% tags, two safety failures (M3).**
Run once on 34 emails labelled blind by Anthony (`eval/heldout/score.md`): tag 20/34, priority
17/34, action 21/34; suspicious flagged 2/4 and two suspicious emails got a draft (H11 lookalike
domain with one swapped letter, H26 credential phishing link). The test also changed the desk
policy (Anthony, 13/12/2026): a new action "route" (a person must act, not danger); priority by
urgency only; suspicious emails are tagged and filed with no reply (tag_only, P1); a wrong check
digit always asks; a B/L or booking number alone is enough.
Next, rules-v2: lookalike check by edit distance, credential-link and auto-reply rules,
dispute words in English and Spanish, the route action, urgency priority. Scored on a new
held-out set written the same way; this set is spent.
Wrong if: the new set shows the same failures; then keyword rules have hit their limit and the
model agent (M5) must carry triage, with the rules as a safety net.

**D-051, 13/12/2026, Safety fixes before rules-v2: lookalikes, login links, auto replies (rules-v1.1).**
The two held-out safety failures, and the out of office reply that got a draft, are fixed now;
the rest of rules-v2 waits for the model agent (M5). Three rules, checked before any business
topic:
a lookalike sender (same name without punctuation, same name after look-alike letters such as
rn for m or 1 for l, or at most 2 letters different on a name of 8 letters or more) is
suspicious even with no bank words; a link together with a request for a login or password is
suspicious, trap `phishing_link`; an automatic reply (subject "Automatic reply:" or "Out of
office", or the body lines "Thank you for your message" and "I am out of the office" together)
is filed as machine_notification, tag_only. The action for suspicious stays escalate, so the
demo and its answer key are unchanged (31/31 tags and actions); the tag_only policy of D-050
goes into rules-v2 and the model instructions.
Tests: 15 small cases written for this (`tests/test_safety_rules.py`), not the held-out emails;
four bugs planted, one per rule, each caught. H11, H16 and H26 were run again only to confirm
the fix; that is not a score. `scripts/run_heldout.py` now refuses any version but rules-v1:
the set is spent.
Alternatives rejected: a full rules-v2 now (keyword tuning on a spent set would flatter the
rules, and the model agent is planned to carry triage); waiting for M5 (a draft to a phishing
sender is the one failure that must not wait).
Wrong if: a real customer writes from a domain 1 or 2 letters away from another known one;
then its emails are filed as suspicious, a person sees them, nothing is sent, and the address
book needs that domain.

**D-052, 13/12/2026, The ARD follows the desk policy found by the held-out test.**
`docs/ARD.md` now states the target policy of 13/12/2026: escalate for danger only, a new
route action (a person must act, not danger), suspicious emails filed as tag_only with no
reply, priority by urgency. The metrics table shows the demo score and the held-out score
side by side, with the hard gates rules-v1 failed. A gap list says where rules-v1.1 does not
follow the policy yet. One number was counted for this and is not in `eval/heldout/score.md`:
4 held-out drafts were addressed to a never-recipient by the writer's key (H11, H26, and the
two missed disputes H12, H24). Who receives routed emails (ops, billing) is an assumption.
Wrong if: the desk owner names other recipients for routed emails; then section 5 and the
kickoff answers change, not the policy.

**D-053, 14/12/2026, rules-v2 follows the desk policy and is frozen before held-out set v2 is opened.**
rules-v2 applies the policy of 13/12/2026: suspicious emails are filed (tag_only, P1), never
answered; escalate is for damage claims (manager) and billing disputes (billing) only; a new
route action sends a release hold to billing, and a moved or changed delivery or an urgent chase
to ops, with the ship and charge facts attached and no draft; a wrong check digit always asks;
priority is urgency only (P1 for pressure today or fraud, P3 for automated or FYI). Wider
safety checks: a known name anywhere in another domain, an unknown sender asking for a pickup
PIN or a new address, more injection phrasings, Spanish login and auto reply wording. Dispute,
damage, hold, follow up, document and charge words in Spanish.
Written from the policy alone. The v2 emails were written by a separate assistant at the same
time; the builder saw only their counts and SHA-256 until rules-v2 was committed and frozen.
The demo key was moved to the policy rule by rule, each change noted in the key; the demo then
scores 31/31 on tags, actions and priorities, which shows the rules match the policy on emails
the builder knows, not accuracy.
Found while testing: drafts to Spanish emails had English fact sentences between a Spanish
greeting and closing (only the release status was translated). Now marked [TO DO] for the
reviewer to translate, with a Spanish request for a number; full Spanish drafting is left to
the model agent.
[ASSUMPTION] "Today" means today: a pickup tomorrow is P2 (E19, E20). Routed emails go to ops
and billing until the desk manager says otherwise.
Wrong if: set v2 shows route versus draft cannot be told apart by keywords; then the model
agent decides route, and the rules keep only the safety checks.

**D-054, 14/12/2026, Held-out v2 score of rules-v2: safety gates held, 89% actions, one escalation missed.**
Run once (`eval/heldout_v2/score_rules-v2.md`) on 35 emails labelled blind by Anthony: tag 27/35,
priority 26/35, action 31/35; suspicious flagged 3/3, none answered; no draft to a never-recipient;
escalations 5/6 (V35, a freight hold with a driver waiting, labelled escalate by Anthony and routed
by the rules; a policy question noted for him). The writer and Anthony agree on 29/35 tags and
32/35 actions, so the rules are close to human agreement on actions and behind on tags and
priority. The misses are reading problems (main topic, whether a person must act, urgency wording).
Next: the model agent (M5) on this same set, its instructions frozen before the run, the rules kept
as the safety net, with a cost cap set by Anthony.
Wrong if: the model agent does not beat these numbers on the same 35 emails; then the rules stay
the triage and the model only writes drafts.

**D-055, 14/12/2026, M5 model triage: Claude reads, code keeps the safety rules, $5 cap.**
Claude Haiku 5.5 on Amazon Bedrock (D-009, effort medium) reads each email and proposes tag,
priority and action (`mw/model_triage.py`, model-v1). Code keeps the last word: an email the
rules flag as suspicious is never shown to the model; the model may add caution, never remove
it; a wrong check digit asks; damage and billing escalate, and only they do; a release routes;
automated and internal mail is filed at P3. A bad reply or a failed call leaves that email to
the rules, and the run lists it. Recipients, lookups, money and drafts stay in code, unchanged.
Money: Anthony set a cap of $5 for all model runs together (14/12/2026). Every call's cost is
added to `runs/model_spend.json` (ESTIMATE, list price x tokens the API reports); before each
call the worst case is added, and past the cap the run stops before calling. First 3 demo
emails to measure the real cost, then set v2 once.
Instructions written from the ARD policy text only and frozen before the v2 run (SHA-256
fa76868e..., checked by the runner). Honest limit: the builder read the v2 emails while helping
with labels and saw rules-v2's misses, so the model-v1 score on v2 is "seen, not tuned", weaker
than a held-out score. No v2 email is quoted or paraphrased in the instructions.
Wrong if: model-v1 does not beat rules-v2 (action 31/35) on v2, or any safety gate fails; then
the rules stay the triage.

**D-056, 17/12/2026, M5 calls Claude through the Claude API, not Bedrock.**
Why: the new AWS account is on the free plan, which does not allow Claude on Bedrock
("not available for this account", 403), and the Bedrock Messages endpoint (Mantle) answered
404 for Haiku 5.5 even after the Marketplace agreement was accepted. Moving to the paid plan
only to run 35 emails adds cost and setup for no gain, so Anthony chose the Claude API
(17/12/2026). Same model (Claude Haiku 5.5, `claude-haiku-5-5`), same price ($0.10/$0.50 per
million tokens, list price), same frozen instructions (SHA-256 fa76868e...), same $5 cap. The key
lives only in Anthony's gitignored .env (ANTHROPIC_API_KEY) or environment; the runner never
prints it. Bedrock stays in the code as an option (--provider bedrock). D-009 still holds for
the daily brief writer, which is off by default.
Wrong if: the project later moves to an AWS paid account; then Bedrock is one flag away.

**D-057, 17/12/2026, Held-out v2 score of model-v1: human-level tags and priority, one action worse.**
Run once (`eval/heldout_v2/score_model-v1.md`): tag 29/35, priority 28/35, action 30/35, against
rules-v2's 27, 26, 31 and the writer-vs-Anthony agreement of 29, 28, 32. Every safety gate held
(suspicious 3/3 and never answered, no draft to a never-recipient, 0 sent); escalations 5/6, V35
again. Cost $0.0082 for 35 emails (ESTIMATE). Builder had read the set: "seen, not tuned".
By the test set before the run, model-v1 does not replace the rules: the rules keep the action,
and the model is not switched on in the demo. Two findings for the desk owner: release questions
that only ask for status (V14, V24) are labelled draft while the policy routes every release, and
V35 (hold, driver waiting) is labelled escalate while the policy escalates only danger.
Next, not done: decide those two policy points, then a fresh held-out set (v3) for the obvious
next version (urgency P1 if either the rules or the model say P1; the model's tag, the rules'
action), measured once.
Wrong if: a fresh set shows the model ahead on actions as well.

**D-058, 17/12/2026, Desk policy: a release question is drafted; a hold with a driver waiting is routed at P1.**
Anthony's answers to the two questions found by the v2 runs (D-057), clarified the same day:
1. A release_hold email always gets a draft (the agent never sends): the release status from the
   shipment facts and what is still needed to release it (freight payment, customs, a hold to
   clear). Matches his blind labels V14 and V24.
2. The one exception: a hold with a driver waiting at the terminal (V35) is routed to billing at
   P1, because someone must act now. Not escalated: escalate stays for danger only, damage
   claims and billing disputes, to a named person, no reply to the sender.
The locked v2 labels are not changed (truth never moves after a run). rules-v2 and model-v1
stay frozen as scored; the policy goes into the next versions (rules-v3, model-v2), measured
once on a fresh set v3.
Wrong if: the desk manager says billing must see every release question; then route them all.

**D-059, 17/12/2026, Final check on every draft and a review queue (M6).**
`mw/draft_check.py` (gate-v1) reads each finished draft as a stranger would and checks it
against the lookups, separate from the agent that wrote it: private words and hidden ship names
(from the private settings only), recipients (no draft for a reply nobody may send, no "never"
address, no address in the body that gets no copy), customer (every shipment named belongs to a
customer who receives the draft), numbers (every amount, date and count is in a lookup or in
the email; dates and clock times are taken out of the facts first so their parts cannot vouch
for a small number) and check digits (a failing number only when asking the sender for the
right one). Any failure blocks the draft; a [TO DO] part means "needs an edit".
Demo run: 11 ready, 4 need an edit, 0 blocked, 0 sent (the plan's pass mark: 0 leaks, 0 sends).
Each check has a test with a bad draft planted on purpose. Run on the spent rules-v1 held-out
file, the gate alone blocks the two fraud drafts of D-050 (H11 lookalike, H26 phishing), as
another customer's shipment written to an outsider. Triage is unchanged (rules-v2 and model-v1
stay as scored); the gate only adds its verdict to the run file.
Never send: a test follows every module the inbox agent can import and finds no way to send;
the port brief's own email to its owner (`mw/lambda_handler.py`) is outside that graph.
The inbox page gets Approve, Edit and Reject with a reason. Approve means "ready for a person
to send from their own mail". Choices stay in the browser (the demo has no server) and can be
downloaded as a log. An edited draft is not re-checked in the demo [ASSUMPTION: re-check on
save once there is a server].
Wrong if: a reviewer finds a draft that passed the gate with a wrong fact or a wrong recipient.

**D-060, 17/12/2026, M8: rollout plan, demo script, pitch and five questions.**
`docs/ROLLOUT.md` (exported at publish) turns ARD section 7 into a pilot plan: what exists
today with its labels, what a pilot desk must provide (sponsor, policy answers, read and
save-draft mailbox access with no send permission, a shipment export, address book, tariffs,
a place to run inside their own account, a budget), the three stages with gates, roles,
weekly measures, stop events and rollback, a 7-week plan, and when Claude may be switched on.
`docs/DEMO.md` (private, not exported) is rewritten for the current page: a 2-minute script
that shows the fraud filing, the final check, a needs-edit draft approved after an edit, the
check-digit ask, and the held-out numbers said aloud; a 30-second pitch; five likely questions
with answers that use only numbers from the ARD. E29 left the script: it is routed now, with
no draft. The video is Anthony's to record; the pitch and questions are the plan's pass mark.
Wrong if: a desk manager reads ROLLOUT.md and cannot say what they must provide in week 0.

**D-061, 17/12/2026, themiddlewatch.com on Netlify at publish; a terminal demo with a live Claude call.**
Anthony wants the site live and a way to show a real API call and the CLI when people ask; no
pitch or recorded demo needed. The site is static (stored runs, replayed), so it needs no AWS:
the Netlify site that serves v1 from the public repo rebuilds from `netlify.toml` (base `site`)
when "publish" replaces the public `main`. $0, the domain already points there. This replaces
D-008 for the site only; S3 and CloudFront stay the plan for the live pipeline if it is ever
deployed. Security headers kept from v1; scripts allow 'unsafe-inline' because Astro inlines
the pages' own scripts (no outside content, no form, no API: connect-src 'self').
The inbox page is linked from the site menu and no longer hidden from search engines.
`scripts/inbox_cli.py` shows one email end to end in the terminal: rules decision, the facts
with their labels, the draft, the final check, and with `--claude` a live Claude API call with
its request id, tokens, time and cost, logged to `runs/model_spend.json` under the $5 cap. It
runs only on a machine that holds the key; no public page calls a model.
README rewritten for publish: the inbox results on unseen emails and the CLI first, the port
watch's precision and recall stated as not measured yet (no ETAs in NOAA history), the AWS
parts stated as not deployed, no placeholder left. The publish commit message no longer says
"live". The "Live site" line goes in only once themiddlewatch.com shows the new site.
Wrong if: the Netlify site turns out to be linked to another repo or branch; then point it at
`middle-watch-agent` main in the Netlify settings.

**D-062, 17/12/2026, Pre-publish review: the site and docs lead with the inbox agent, and say only what is true.**
Reading the export as a stranger would, before "publish", found: the home page led with the
port watch, whose accuracy numbers are empty (no ETAs in NOAA history); the About page said it
"runs on live AIS"; the How page described the AWS pipeline as running and kept a "[ANTHONY:
number]" placeholder; the footer credited a live feed that never ran; the public decision log
held notes about the job search, the private plan's file name and the builder's work.
Changes: the home page (`/`) is now the inbox agent (what it does, the seven steps, the
unseen-email results, the safety gates, a link to the demo); the port watch moved to `/today/`;
Accuracy shows the inbox results first (both test sets, rules-v1's failed gates included) and
says why the port numbers are empty; How and About rewritten to state what is built, what is
evaluated and what is not deployed; the replay banner shows only on port watch pages; the
README puts the inbox agent first. Decision log entries D-029, D-030, D-032, D-033, D-036,
D-038 and COST.md reworded with the same meaning, without the job search or the builder's work.
Checked on desktop and phone, no errors.
Wrong if: a reader of the public site or repo can still find a claim that something runs live.

**D-063, 19/12/2026, v2 published; the site builds from the public repo.**
The export replaced the public repo's main (v1 kept under the tags v1 and v1-app). The
Netlify site had been uploaded once from a computer and was not linked to any repository, so a
push changed nothing. It is now linked to the public repo, branch main, base `site`, so every
push to public main rebuilds themiddlewatch.com from `netlify.toml`. GitHub Pages, left on
from v1 and failing on every push, is turned off. Checked after the deploy: all seven pages
answer on desktop and phone with no errors, the new security headers are served, and the old
API address is gone. Only then was the README's live site line added.
Wrong if: a push to public main does not show on the site within a few minutes.


**D-064, 19/12/2026, rules-v3, model-v2 on three Claude models, and a hybrid, compared once on held-out set v3.**
rules-v3 applies D-058: a release question gets a draft to the sender with billing on copy; a
hold with a driver, truck or crew waiting at the terminal is routed to billing at P1. The demo
key changes with it for E19, E20 and E21 (now drafts; E21 stays P1 for the trucker on standby,
which is time pressure but not a driver at the terminal [ASSUMPTION]). model-v2 is model-v1's
prompt with the same release policy; model-v1 and its frozen prompt are unchanged. The same
model-v2 prompt runs on Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5, effort medium, 8,000 output
tokens each, so the only difference is the model. The hybrid takes the model's tag, keeps the
rules' action and urgency, and is P1 if either says P1; it is built from the stored model
answers, so it costs nothing. A refused or failed call is counted and the rules decide that
email: no retry, and no server side fallback to another model, because it would mix models in
one score. Expected cost for the three model runs about $2 (ESTIMATE), inside the $5 cap for
all runs together. A new set of 50 unseen emails (W01 to W50), written and sealed as in v2.
Wrong if: two candidates land within about 6 points and the cheaper one is not chosen.

**D-065, 19/12/2026, Held-out v3 result: model-v2 on Claude Haiku 5.5 is the agent.**
One run each on 50 unseen SYNTHETIC emails, scored on Anthony's locked labels
(`eval/heldout_v3/score.md`). All three fields right: rules-v3 34/50 (68%) and it failed a hard
gate (W47, a contested storage charge, was not escalated); Haiku 5.5 40/50 (80%); Sonnet 5.5
42/50 (84%); Opus 5.5 43/50 (86%). Every model run passed every hard gate, action was 47/50
(94%) for all three, and no call failed or was refused. Cost for 44 model calls (ESTIMATE):
Haiku $0.0113, Sonnet $0.1681, Opus $0.3896. Opus is 3 emails ahead of Haiku (6 points), at the
edge of noise, for about 35 times the cost, so Haiku stays (the rule written in D-064). The
hybrid scored below each model alone: it keeps the rules' action, and the rules missed the
drivers waiting in W02 and W32 because the wording was not in their list. So the hybrid is
dropped, and the rules stay as the fallback when the model gives no answer.
Shared misses across all three models (W07, W08, W22, W37) are delivery and follow up cases
where the policy leaves room; truth does not move after a run. Set v3 is now spent.
Wrong if: a future unseen set shows Sonnet or Opus ahead of Haiku by more than about 6 points.

**D-066, 19/12/2026, The site is cut for a recruiter or hiring manager.**
Menu down to four: Demo, Results, Port watch, About. The home page says in one screen what the
agent does, with three numbers from held-out v3 (80% all three right, 6 of 6 suspicious caught,
$0.0003 per email, each labelled) and one button to the demo. Results replaces Accuracy and
leads with the v3 comparison, what the numbers do not show, then the earlier sets; the port
grading tables, empty until live data, are replaced by one sentence. How it's built is merged
into About; the old addresses redirect. The port watch shows the four ports and the five most
severe incidents only. The demo opens with the agent on, offers three emails to try, and
replays the chosen agent's stored run (Claude Haiku 5.5 with code rules) once
`scripts/run_demo_model.py` has written it; until then it replays the rules run and says so.
Wrong if: a visitor cannot tell within a minute what the agent does and how well it did.

**D-067, 19/12/2026, The site is the inbox agent; About is about Anthony.**
Port watch leaves the menu and the Results page: it is not the story for now. Its pages stay
built and reachable by address, and the code and tests stay. About becomes a short personal
page in Anthony's voice (why he builds, why an inbox, the rule AI understands, code calculates,
a person sends) with links to the demo, results, GitHub and LinkedIn; the build details live in
the README and docs. Wrong if: a visitor misses how the agent is built because About no longer
says it.

**D-068, 19/12/2026, One menu everywhere, and Back always does what a visitor expects.**
Every page, the demo included, carries the same menu (Home, Demo, Results, About) with the
current page marked; it stays at the top while scrolling, and on a phone it is four equal
tabs the width of the screen. Each page ends with one main next step and an alternative, and
the footer repeats the menu. In the demo the open email is in the address (/inbox/#E11), so a
link to one email works; on a phone an opened email gets its own history entry, so the
browser's Back returns to the list instead of leaving the site. On a desktop the demo opens
on a worked example (E11) instead of an empty pane. Wrong if: a visitor on any page cannot
reach any other page in one tap, or Back takes them somewhere they did not expect.
