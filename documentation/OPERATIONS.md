# Operations

Running Cat-egory on one host with Docker Compose. Shorthand:

```bash
DC="docker compose -f deployment/docker-compose.yml --env-file .env"   # prefix with sudo if needed
```

## 1. First start

```bash
./deployment/scripts/generate-env.sh          # random secrets, mode 600
$DC up -d --build                              # 12 services; migrations + seed run in `migrate`
$DC ps -a                                      # migrate: Exited (0); others running/healthy
$DC exec api python -m backend.cli create-admin --email you@example.org --name "You"
$DC exec crawler python -m crawler.selftest    # sandbox, isolation, proxy (install the AppArmor profile first, see below)
```

**Admin UI sign-in.** Give an admin or moderator a password once, then sign in at the admin UI with email and
password (`POST /api/v1/admin/session`): it returns a short-lived key (12 h, or 30 days with "keep me signed in"),
revoked on sign-out. At most 5 wrong passwords per email per 15 minutes. Long-lived `cat_` keys still work for
scripts ("Use an API key").

```bash
$DC exec api python -m backend.cli set-password --email you@example.org    # prompts twice, min. 12 characters
```

**Second factor (TOTP).** Turn it on per account; sign-in then also asks for the 6-digit code from an authenticator
app (Aegis, Google Authenticator, 1Password ...), or one of 8 single-use backup codes. A code is accepted once and
within 30 seconds either side; wrong codes count towards the same 5-per-15-minutes limit. The secret is stored
encrypted with `CATEGORY_FINGERPRINT_SECRET` (changing that secret means enrolling again) and backup codes as Argon2
hashes. Once every staff account is enrolled, `CATEGORY_ADMIN_MFA_REQUIRED=true` refuses password sign-in without a
second factor. API keys are separate credentials and are not affected: revoke long-lived ones you do not use.

```bash
$DC exec -it api python -m backend.cli mfa-enroll --email you@example.org   # shows the key and backup codes, asks for a code
$DC exec api python -m backend.cli mfa-disable --email you@example.org --yes   # lost phone and backup codes
```

**Calibration.** `$DC exec -T api python -m backend.cli calibration` prints, per model, accuracy by stated-confidence
band with the expected calibration error (ECE) and Brier score: once over every reviewed answer (mostly unsure ones,
so lower by design) and once over the random verification samples only, with accuracy per main category and a 95 %
interval. *Add 20, Balanced by Category* in Quick Review samples published AI answers from the categories with the
fewest checks so far (random within each); those count per category and in the calibration report, never in the
overall published-AI figure on the accuracy page, which stays the uniform sample's.

**Publish thresholds by category (2026-11-20).** The first calibration report showed the model under-confident:
99 % of 99 randomly sampled published answers right, reviewed answers stated 0.80-0.89 right 96 % of the time (426)
and even 0.50-0.69 97 %. Its confidence barely separates right from wrong, so the thresholds mostly cost tokens and
reviews. Answers are now published from `CATEGORY_CONFIDENCE_AUTO_APPROVE_ORDINARY` (0.80) in ordinary categories;
`CATEGORY_CONFIDENCE_AUTO_APPROVE` (0.90) stays when the main or a secondary category is sensitive (restricted
content, banking, finance, government: `SENSITIVE` in `classification/confidence.py`). Below the threshold the
second model and people work as before. Watch the random verification samples for two weeks;
`CATEGORY_CONFIDENCE_AUTO_APPROVE_ORDINARY=0.90` in `.env` (passed to the workers) brings back one threshold.

Addresses (set `CATEGORY_PUBLIC_BIND` / `CATEGORY_ADMIN_BIND` in `.env`):

| Service | Default | Notes |
|---|---|---|
| Web UI (public) | `:3010` on `CATEGORY_PUBLIC_BIND` | no admin link; `/admin` answers 404. `CATEGORY_PUBLIC_API_URL` must be the API address browsers can reach; `CATEGORY_CORS_ORIGINS` must list the UI origin |
| API + Swagger (public) | `:8110` on `CATEGORY_PUBLIC_BIND` (`/api/docs`) | lookups, categories, feeds, community reports only: no `/api/v1/admin/*`, no `/metrics` |
| **Admin UI** | `:3012` on `CATEGORY_ADMIN_BIND` | admin console, review and moderation; talks to the admin API (`CATEGORY_ADMIN_API_URL`, `CATEGORY_ADMIN_CORS_ORIGINS`) |
| **Admin API** | `:8111` on `CATEGORY_ADMIN_BIND` | everything incl. `/api/v1/admin/*` and `/metrics` (Prometheus scrapes this one) |
| Grafana | `:3011` on `CATEGORY_ADMIN_BIND` | dashboards "Cat-egory overview", "Server" (the host) and "Containers" are provisioned |
| Prometheus | `:9091` | alert rules in `deployment/prometheus/alerts.yml`; `severity: critical` ones go to Telegram through Alertmanager |

**Public and admin are separate.** The admin pages and endpoints are not hidden behind a link: they do not
exist on the public containers (`CATEGORY_ADMIN_ROUTES=false` on `api`, no `UI_ADMIN` on `frontend`), so even a
leaked admin key cannot be used through the public address. The admin UI is the panel only: public pages redirect to `/admin`
(`frontend/proxy.ts`), except `/domain/*`, which the admin console links to. Keep `CATEGORY_ADMIN_BIND` private (`127.0.0.1` with an
SSH tunnel, a LAN address, or the VPN address); when the site goes public only `CATEGORY_PUBLIC_BIND` (behind the
TLS proxy) faces the internet. Admin CLI commands are unaffected (`$DC exec api python -m backend.cli ...`).

Optional: a service key for the UI so server-side renders are not limited like one anonymous visitor. Its scope
`visitors:forward` lets the site state the visitor's address for the demand counts (below); no other key has it unless
it is named:

```bash
$DC exec -T api python -m backend.cli create-user --email ui@localhost.invalid --name "web ui" --role contributor
$DC exec -T api python -m backend.cli create-key --email ui@localhost.invalid --name web-ui --scopes community:write,visitors:forward --rate-limit 6000
# put the printed key into .env as CATEGORY_FRONTEND_API_KEY=..., then: $DC up -d frontend
```

A key made before 2026-11-16 lacks `visitors:forward`: create a new one as above (the user exists, skip
`create-user`), put it in `.env`, `$DC up -d frontend`, then `revoke-key --prefix <old prefix>` (`list-keys` shows it).

### Chromium sandbox (crawler) — required before the first start

The crawler runs Chromium **with its own sandbox** inside a container without capabilities. Two profiles make
that possible: `deployment/seccomp/crawler.json` (Docker's default seccomp profile + `clone`/`unshare`/`setns`/
`chroot`) and `deployment/apparmor/cat-egory-crawler` (`docker-default` + `userns`). The seccomp profile is applied
by Compose; the AppArmor profile must be installed on the host once:

```bash
sudo cp deployment/apparmor/cat-egory-crawler /etc/apparmor.d/              # loaded automatically at boot
sudo apparmor_parser -r -W /etc/apparmor.d/cat-egory-crawler                # load now
$DC exec crawler python -m crawler.selftest                                 # expect: chromium sandbox : OK
```

Verified on Ubuntu (kernel 7.0, `apparmor_restrict_unprivileged_userns=1`, Docker 29) on 2026-11-07. Without
the AppArmor profile the crawler container does not start (safe failure). Hosts that cannot load it can opt
into the weaker mode with `-f deployment/docker-compose.nosandbox.yml`; do not crawl untrusted input then.

**After a reboot or host maintenance.** Scans that fail on our side (`sandbox_unavailable`, `internal_error`,
`storage_error`, `proxy_unavailable`) never mark a site unreachable and are retried after
`scan_retry_infra_hours` (6). Seen on 2026-11-09: ~180 failures until the stack was restarted, after the crawler hit
its `pids` limit (`fork rejected by pids controller` in the kernel log), most likely from unreaped Chromium
processes; the crawler now runs with `init: true`. Check `sudo aa-status | grep cat-egory` and `$DC exec crawler python -m crawler.selftest`, then
re-queue what failed instead of waiting:

```bash
$DC exec api python -m backend.cli retry-infra-failures          # dry run (last 48 h)
$DC exec api python -m backend.cli retry-infra-failures --yes
```

## 2. Scheduled work (Celery beat)

| Task | Every | What |
|---|---|---|
| `category.scan.dispatch` | 10 s | moves queued scans to the crawler (max `CATEGORY_MAX_IN_FLIGHT_SCANS`) |
| `category.scan.reap` | 5 min | re-queues or fails scans stuck in `running` |
| `category.scan.schedule` | 5 min | queues re-scans for domains whose `next_scan` has passed (≤ 500 per run) |
| `category.feeds.build` | 1 h | rebuilds feeds; only changed files get a new version |
| `category.ingest.sync_due` | 1 h | syncs approved third-party sources whose interval elapsed |
| `category.maintenance.purge_artifacts` | 1 h | deletes screenshots and page content past `artifact_retention_days` (180), as `/privacy` promises |
| `category.discovery.queue` | 15 min | first scans of domains from discovery sources, under a daily budget (failed, blocked and cancelled scans do not use it up; pauses after 20 failures on our side in an hour) |
| `category.maintenance.community_intake` | 15 min | accepts suggested domains within the community intake limits; they join discovery (`ADMIN_GUIDE.md`, Moderation) |
| `category.classify.community_opinions` | 15 min | the model's opinion on up to 10 pending category submissions, for the moderator |
| `category.threats.sgb_check` | 1 h | up to 30 threat domains checked against the national SGB/USOM list (internal; `THREATS.md`) |
| `category.threats.virustotal_check` | 15 min | up to 4 threat domains looked up on VirusTotal; off without `CATEGORY_VIRUSTOTAL_API_KEY` (internal; `THREATS.md`) |
| `category.threats.read_reports` | 6 h | reads new articles of the security teams in `threats/research_feeds.yaml` and learns the hosts to look for (`THREATS.md`, "Attacks on phones") |
| `category.threats.mobile_spreading` | daily | outside names that several unrelated sites suddenly load |
| `category.maintenance.distill_queue` | 15 min | closes the open reviews a measured rule answers; off without `CATEGORY_QUEUE_DISTILL=true` ("Distilling the queue") |
| `ct-watch` (service, not Celery) | continuous | certificate names → brand look-alikes → priority-3 scans |
| `category.maintenance.provider_health` | 5 min | configuration-level AI provider check (no paid call) |

Re-scan interval, chosen after every scan (settings `CATEGORY_SCAN_INTERVAL_*`):

| Situation | Next scan |
|---|---|
| active threat record | 1 day |
| low-confidence classification | 1, 3, 7, then 30 days after 1, 2, 3, 4+ unsure answers in a row (the first step is `CATEGORY_REANALYZE_DAYS`) |
| invalid classification | 1 day (`CATEGORY_REANALYZE_DAYS`) |
| page title or final host changed since the previous scan | 7 days |
| unreachable (DNS / connection / robots unavailable) | 7 days |
| classified, unchanged | 30 days |
| blocked (robots.txt or SSRF policy) | 30 days |
| human-verified, unchanged | 60 days |

**Unchanged pages keep their answer.** A scheduled re-scan does not ask the model again when the page is the same
as the one behind the domain's current AI answer: same text fingerprint (visible text with numbers, case and spacing
ignored; `crawler.result.content_fingerprint`), same title and same final host. The answer must also be valid,
confident (≥ the auto-publish level), free of risk claims, injection signs and review requests, agree with the
domain's main category, and be younger than `CATEGORY_RECLASSIFY_UNCHANGED_DAYS` (default 180; 0 always asks), so
prompt and model improvements still reach old answers. Manual, community, import and admin re-scans, domains with
an active threat, look-alike candidates and domains waiting for re-analysis always reach the model
(`classification/unchanged.py`). The scan records the kept answer (`scan_results.reused_prediction_id`); the
number shows as `category_ai_answers_kept_24h` and in the daily summary ("Sayfası değişmediği için sorulmayan").
The setting is a code default and is not passed through compose; add it to the `worker` environment to change it.
Scans made by a crawler older than this feature carry no fingerprint and always reach the model.

**Answers that published nothing are not repeated.** The same comparison (same fingerprint, title and final host as
the page behind the newest valid answer, a scheduled scan, no active threat, no injection signs, an answer younger
than `CATEGORY_RECLASSIFY_UNCHANGED_DAYS`) also stops two loops that used to ask the model about a page it had
already answered (`repeat_wait` in `classification/unchanged.py`, called from `backend/app/scan_tasks.py`):

- the model was unsure (below `CATEGORY_CONFIDENCE_HUMAN_REVIEW`, no risk claimed): the next check waits twice the
  answer's age, 3 to 30 days, instead of asking again tomorrow;
- a look-alike the model called parked and that is being watched (not sent to a person): the weekly check
  (`CATEGORY_LOOKALIKE_RECHECK_DAYS`) goes on without asking; a changed page asks at once.

These scans record the earlier answer in `reused_prediction_id` as well, so they count in
`category_ai_answers_kept_24h`.

Classification runs right after every successful crawl (`category.classify.scan`). Domains crawled before the
classifier existed are classified on their next scan (Admin → queue → *Rescan*). Feeds can be rebuilt at once
from Admin → *Rebuild feeds now* (`POST /api/v1/admin/feeds/build`).

To hide domains that came only from one source (e.g. a test import), with an audit-log entry:

```bash
$DC exec api python -m backend.cli deactivate-source-domains --source file-import         # dry run
$DC exec api python -m backend.cli deactivate-source-domains --source file-import --yes   # do it
```

### AI provider

`CATEGORY_AI_PROVIDER` picks the model the workers ask: `evren` (the EVREN gateway, `documentation/EVREN_INTEGRATION.md`),
`openai` (any OpenAI-compatible chat-completions API, `ai_providers/openai_compat.py`) or `mock` (offline keyword
matcher, never published without a person). Only the classifying workers get the provider's settings and key.

**A local model with Ollama.** Run Ollama on the stack's `egress` network so the workers reach it by name, pull a
model, and point Cat-egory at it:

```bash
sudo docker run -d --name ollama --restart unless-stopped --network cat-egory_egress \
    -v ollama:/root/.ollama ollama/ollama
sudo docker exec ollama ollama pull qwen3:14b
# .env: CATEGORY_AI_PROVIDER=openai, CATEGORY_OPENAI_BASE_URL=http://ollama:11434/v1, CATEGORY_OPENAI_MODEL=qwen3:14b
sudo make up
```

A server on the host itself (Ollama installed with its own installer, LM Studio) is out of the containers' reach
while the container guard runs (`make container-guard`), by design; allow it there or run the server in a container
as above. OpenAI: `CATEGORY_OPENAI_BASE_URL=https://api.openai.com/v1` plus a key. Check the setup without a
page: `$DC exec worker python -c "from ai_providers.registry import report; print(report(probe=True))"` (one tiny
request).

What differs between models: the publish thresholds (0.80, 0.90 in sensitive categories) were calibrated against
people's decisions on EVREN's models. Another model's confidence can be spread differently, so watch the accuracy
page and the review queue for a while after switching; raise `CATEGORY_CONFIDENCE_AUTO_APPROVE_ORDINARY` if too many
wrong answers publish. Reasoning models are handled (their `<think>` block is dropped), but they are slower and use
more tokens. Images go only to models marked as vision models (`CATEGORY_OPENAI_SUPPORTS_IMAGES=true`).

After switching from the offline mock to a real model (`CATEGORY_AI_PROVIDER=evren` or `openai`), re-classify what the mock
answered. Its open review tasks are closed (so nobody approves a keyword guess) and the domains are re-scanned at
priority 3; human decisions are kept:

```bash
$DC exec api python -m backend.cli reclassify-provider --provider mock          # dry run
$DC exec api python -m backend.cli reclassify-provider --provider mock --yes    # do it
```

After a taxonomy change that redefines a category (2.0.0 split `gambling` into licensed `gambling` and
`illegal-gambling`), re-classify the domains filed under it. They are re-scanned at priority 3 and the model answers
again under the new definitions. Domains a person verified go back to a person if the new answer differs:

```bash
$DC exec api python -m backend.cli reclassify-category --category gambling          # dry run: lists them
$DC exec api python -m backend.cli reclassify-category --category gambling --yes    # do it
```

A narrow split need not re-ask the model about a whole category. For 3.0.0 (`piracy` out of streaming, video,
file sharing, software downloads and sports) only domains whose name, page title or description contains a piracy
hint ("izle", "dizi", "full hd", "torrent", "crack", "maç izle", ...; `HINTS` in backend/cli.py) are re-asked;
`--limit` keeps a run within the day's AI quota (~8,400 tokens a page):

```bash
$DC exec -T api python -m backend.cli reclassify-category --matching piracy \
    --category streaming-media,video,music,entertainment,sports,file-sharing,software-downloads    # dry run
```

**Sites closed to bots.** Some sites' robots.txt shuts out every bot: facebook, instagram, x, reddit and others.
They are never fetched. After such a blocked scan the model is asked once, from the domain name only
(`category.classify.name_only`). If it recognises the site (confidence ≥ 0.5), a `robots_blocked` review opens with
its suggestion. Nothing is published until a person approves it; threat claims are dropped. Unknown names create
no task. For sites blocked before this existed, run once:

```bash
$DC exec api python -m backend.cli suggest-robots-blocked          # dry run: lists them
$DC exec api python -m backend.cli suggest-robots-blocked --yes    # ask the model (answers land in the review queue)
```

When a later classification is applied automatically (≥ 0.90, or two models agree), open review tasks that only
said "the model was unsure" (or came from the mock) are closed as `skipped` with a note. Risk claims,
prompt-injection findings and model-requested reviews stay open for a person.

### Second opinion (0.70–0.89 band)

With `CATEGORY_EVREN_SECOND_MODEL` set (a different model than `CATEGORY_EVREN_MODEL`, e.g. `deepseek-v4.1-flash`),
an answer in the 0.70–0.89 band is shown to the second model; if both pick the same primary category it is
published (confidence = the lower of the two), otherwise it waits for a person as `model_disagreement`. Reviews
opened while no second model was set get one with (runs in the worker, which holds the key):

```bash
$DC exec worker python -m backend.cli second-opinion          # dry run
$DC exec worker python -m backend.cli second-opinion --yes    # queue them (category.classify.second_opinion)
```

### Comparing models on the evaluation sets

To see how other EVREN models would classify the evaluation sites (`classification/evaluation_set.yaml`,
`evaluation_holdout.yaml`), ask them about the stored scans. It runs in the worker (the key lives there), needs
migration `0009` (applied by `$DC up -d`), and changes nothing public: answers go to `model_comparisons` only.

```bash
$DC exec -T worker python -m classification.evaluation compare --models qwen3.8-flash-next,glm-5.3   # dry run
$DC exec -T worker python -m classification.evaluation compare --models qwen3.8-flash-next,glm-5.3 --yes \
    > model-comparison-$(date +%F).md
```

The bundled sets are small (36 and 30 sites) and every current model gets nearly all of them right. Two sets
drawn from the database separate the models better, with a person's decision as the answer:
`--set verified:120` (random person-checked sites) and `--set hard:60` (sites where a person changed the AI's main
category). `--seed` (default 2026) fixes which sites are drawn. In `verified`, the person saw the production
model's answer first, which can favour that model; say so when quoting the figures.

The dry run prints how many EVREN calls a real run makes; pairs with a valid answer are skipped on re-runs (so
an interrupted run resumes). A model that hits a rate limit (EVREN allows one or two requests at a time per model,
and a timed-out request can still hold a slot) sits out the rest of the run while the others go on; the run then
exits with 2, and running the same command later asks that model again. Calls are sequential and count towards `CATEGORY_AI_DAILY_TOKEN_CAP`. Details and
the report's contents: [EVREN_INTEGRATION.md](EVREN_INTEGRATION.md#comparing-models-on-the-same-sites).

### Yaş Mama, the local classifier (shadow mode)

Yaş Mama, a CPU-only classifier (`classification/yasmama.py`), learns the main category from the labels we already have:
people's decisions (weighted ×3) and AI answers that were published at ≥ 0.90 (unless
`CATEGORY_LOCAL_TRAIN_ON_AI_LABELS=false`; EVREN allows training on its answers, confirmed 2026-11-16). Domains
with an active threat and registry-rule labels are left out. Categories are weighed against their size
(`CATEGORY_LOCAL_CLASS_BALANCE`, default 0.5 since 2026-11-17): a category with 100 times the pages weighs 10 times
more, not 100, so news and government do not drown out tobacco or VPNs (0 = off, 1 = every category the same). Each
model records its setting and its **category average** (held-out recall averaged over categories, each counting the
same); compare it with earlier models in the admin tab before keeping the setting. In **shadow mode** (`CATEGORY_LOCAL_SHADOW=true`) it
guesses after every AI answer and stores the guess in `local_predictions`. It never publishes, never opens a
review and never says anything about threats; a failure in it never affects the classification.

Switch on: set `CATEGORY_LOCAL_SHADOW=true` in `.env` and `$DC up -d`. The daily check at 05:00 (Türkiye) trains the first
model and then a new one every week. By hand:

```bash
$DC exec -T worker-train python -m classification.yasmama train < /dev/null    # over an hour at 40,000 labelled pages
$DC exec -T worker python -m classification.yasmama report < /dev/null         # any time; --days 7 for a shorter window
$DC exec -T worker python -m classification.yasmama use 20261208-054708 < /dev/null   # go back to a kept model
```

- **Training data** lives in `training_examples`: label, origin, title, description and the first 2,000 characters
  of the visible text of each labelled domain. It outlives the 180-day retention of crawl artefacts on purpose (a
  label without text teaches nothing), stays internal (no API, feed or export reads it) and goes with its domain.
- **Held-out pages:** a fixed fifth of all domains (by a hash of the id) is never trained on. The report shows, on
  those pages and separately for people's and AI labels, how often the model is right and, per confidence threshold,
  how many pages it would answer alone and how many of those correctly; then recall and precision per category,
  and the categories with too few pages to learn.
- **Live:** agreement with confident AI answers over the last 30 days (Türkiye days, today included), per threshold
  and per day (with the model each day used), and with people's later decisions on the same domains.
- **Admin tab "Yaş Mama"** (admin UI, `scans:read`): the same numbers as charts: agreement per day with new models
  marked, pages compared per day, held-out accuracy of every weekly model, and the current model per threshold and
  category. The admin API serves them at `GET /api/v1/admin/yasmama?days=`; the public API has no such route.
- **Model:** hashed word and character n-grams, TF-IDF, logistic regression; ~15 MB of weights per version in the
  object store (`models/yasmama/`, the last 4 and the one in use kept), loaded without pickle.
- **Training** runs in a container of its own, `worker-train` (queue `train`, 2.5 GB, one core, no AI key, no internet),
  so it takes neither memory nor a slot from classification. It learns from at most `CATEGORY_LOCAL_MAX_TRAIN` pages
  (32,000), people's labels first, then the AI's filled up from the smallest categories; the held-out fifth comes on top and
  is never cut. Measured on 2027-01-02 on a busy host: 32,000 pages took 80 minutes and 1.3 GB, 16,000 took 38 minutes and
  0.85 GB. No database transaction is open while it computes.
- **Why the balance stays at 0.5:** tried on 2027-01-02 with 32,000 pages to learn from and the same 8,143 held-out pages.
  At 0.7 the category average rose from 53 to 61 %, but the model could answer 1,010 of those pages alone instead of 1,711,
  equally reliably (99.9 and 99.8 % right). At 0.9 it was not sure enough to answer any. The small categories that gain are
  not ones it may answer alone, so EVREN would only get more work.
- **When:** `category.maintenance.yasmama_check` runs once a day and starts a training when the newest model is
  `CATEGORY_LOCAL_TRAIN_HOURS` (168) old. A training lost to a restart or a power cut is made up the next day.

**A new model has to earn its place.** Two checks, both shown in the admin tab under *Weekly models*:

- **In the exam.** The model in use sits the same held-out pages as the new one. If the new one is right on over a point less
  of them, or of those it is at least 0.8 sure of, it is stored but not used, and the old one stays (`EXAM_SLACK` in
  `classification/yasmama.py`).
- **In real work.** Every day the check looks at the pages the model in use may answer alone but EVREN was asked too (the
  audit sample below). Under 95 % the same answer on at least 150 pages, the model is set aside and the newest earlier
  one that was not takes over. If there is none, the model stays in shadow mode only and EVREN answers everything until
  the next training (`LIVE_MIN_*`).

Letting it answer on its own is a separate decision, taken from these numbers: the cascade below.

#### Faz 3: the tiered cascade (off by default)

With `CATEGORY_LOCAL_CASCADE=true` Yaş Mama answers some pages itself instead of EVREN
(`cascade_classify` in `classification/yasmama.py`, called from `backend/app/classify_tasks.py`). A category
**graduates** when the current model's held-out pages show, at the ALONE threshold, at least
`CATEGORY_LOCAL_CASCADE_MIN_SAMPLES` (25) guesses with a precision of at least `CATEGORY_LOCAL_CASCADE_MIN_PRECISION`
(0.97). Sensitive categories (`classification/confidence.SENSITIVE`) graduate only when listed in
`CATEGORY_LOCAL_CASCADE_SENSITIVE` (default `["illegal-gambling","adult-content","piracy"]`, `[]` for none), and then
under a stricter gate (`SENSITIVE_*` in `classification/yasmama.py`): at least 100 held-out guesses at confidence
0.97 with a precision of at least 0.99. Models trained before this gate existed carry no such figures, so sensitive
categories wait for the next training. Graduation is recomputed from the current model's metrics, so a weekly model
that falls below the gate takes the category back to EVREN.

A page is answered locally only if all of these hold; otherwise EVREN is asked as before:

- the domain is not human-verified, has no active threat record, and did not come from a threat or look-alike watch
  (`ct-brand-watch`, `octryx`, `phishing-candidates`); a numbered mirror from `ct-mirror-watch` may be answered
  only as `illegal-gambling`, `piracy` or `parked-domains`, what that watch looks for;
- the page was fetched, has text, and shows no prompt-injection signs;
- the scan is not in the audit sample: a fixed `CATEGORY_LOCAL_CASCADE_AUDIT_RATE` (0.05) of eligible scans, chosen
  by a hash of the scan id, still goes to EVREN so drift stays visible;
- the model's top category has graduated and its calibrated confidence is at least `CATEGORY_LOCAL_CASCADE_THRESHOLD`
  (0.90);
- for a sensitive category also: confidence at least 0.97, outside a larger audit sample (10 %), and for
  `illegal-gambling` neither a licensed betting or lottery brand in the name (`LICENSED_BETTING`: nesine, bilyoner,
  misli, iddaa, ...) nor any lean (1 % or more) of the guess towards legal `gambling`.

The local answer then goes through the same decision code as an EVREN answer (confidence policy, review queue,
publication): it is stored as an AI prediction with provider `yasmama` and prompt version `yasmama-cascade-v1`,
no tokens, and the guess is also kept in `local_predictions`. It never carries secondary or risk categories, so the
risk hints EVREN would add to such a page are not made; the page-proof detector still runs after it. Any error in the
cascade falls back to EVREN. The admin tab "Yaş Mama" shows whether the cascade is on, the graduated categories and
the EVREN calls saved (predictions by `yasmama` in the chosen window).

The cascade never grades or teaches itself: a published label whose prediction came from `yasmama` is not a
training label (`snapshot` skips it unless a person or the community later decided the domain), so held-out
precision and graduation are measured only against EVREN's answers and people's decisions; and the live agreement
leaves out the cascade's own guesses, which point at its own answer instead of EVREN's. People's later decisions
on cascade-answered domains still count in the live "people" numbers.

Switch on: check the graduated categories in the admin tab (or `python -m classification.yasmama report`) for the
current model, set `CATEGORY_LOCAL_CASCADE=true` in `.env`, then `$DC up -d`. Switch off the same way; nothing has
to be undone. Pages answered locally keep their answer until a re-scan asks EVREN again (an unchanged page keeps it up
to `CATEGORY_RECLASSIFY_UNCHANGED_DAYS`, like any AI answer).

### Demand: what visitors look up (admin "Yönelim" tab)

The public API counts which registrable domains are looked up (`/domain`, `/url`, `/lookup`) and which feeds are
downloaded, as daily totals with an approximate number of distinct callers; nothing records who asked
(`backend/app/demand.py`). Site visitors are told apart only when the UI's key has `visitors:forward` (above);
otherwise every site visitor counts as one caller. During the day the counts live in Redis (at most
`CATEGORY_DEMAND_MAX_NAMES_PER_DAY` = 50,000 names a day); `category.maintenance.demand_rollup` (00:20 Türkiye time)
moves finished days into `demand_daily` / `feed_downloads_daily` / `usage_daily`, deletes the Redis keys, and drops domain rows older
than `CATEGORY_DEMAND_KEEP_DAYS` (90; feed and usage totals stay).

Unknown names that at least `CATEGORY_DEMAND_MIN_CALLERS` (3) distinct callers looked up on one day are added with the
`demand` data source, at most `CATEGORY_DEMAND_DAILY_CAP` (100) a day, most wanted first; discovery scans them before
the popularity lists, within its own budget and token cap. One firewall or one script is one caller and can never
push a name in. The admin tab "Yönelim" shows the most looked-up known and unknown domains (with *Add and Scan*), list
downloads (requests include the "not modified" checks of polling firewalls; visitors is the better measure) and
per-day totals. Cloudflare may answer some feed downloads from its cache; those are not counted.
**People.** Most look-ups come from crawlers that walk through the domain pages (December 2026: a few addresses made
thousands a day), so they do not say how many people use the site. The site therefore counts those apart: a page that
stays in view for two seconds sends one request without a body to `/visit` (`frontend/components/VisitCount.tsx`), and
the site's server passes it on to `POST /api/v1/visits` with the visitor's address, which only a key with
`visitors:forward` may do. Known crawlers, automated browsers and browsers that send Global Privacy Control or Do Not
Track are left out, and a visitor counts for at most 30 pages a minute. `usage_daily` keeps one row a day: people, pages,
domain pages, networks that took any list, browsers that synced the extension. "People" are distinct addresses, so a
household is one and a phone that changes networks is two. Without JavaScript nobody is counted.

`CATEGORY_DEMAND_COUNTING=false` switches counting off. These settings are code defaults, not passed through compose.

### Outside hosts of scanned pages (ad and tracker measurement)

The crawler notes the host name and request type (script, image, iframe, xhr ...) of every request a home page makes,
at most 200 hosts a page, never a path or query string (`crawler/browser.py` `note_host`). When the scan is stored,
the site's own names (the scanned name and where it redirected) are dropped and the rest go to `third_party_hosts`,
one row per site and outside host (`backend/app/third_party.py`). A host not seen again on that site for
`CATEGORY_THIRD_PARTY_KEEP_DAYS` (90) is dropped at the site's next scan. Pages scanned for a threat list (one URL)
are not measured. Nothing is published, blocked or categorised: this measures which ad networks, trackers and CDNs
Türkiye's sites load, before deciding whether to build an ad and tracker list.

    $DC exec -T worker python -m backend.cli third-party-hosts --turkish --min-sites 10 < /dev/null
    $DC exec -T worker python -m backend.cli third-party-hosts --days 14 --limit 2000 --tsv < /dev/null > hosts.tsv

The admin tab "Dış alan adları" (`/admin/outside-hosts`, from `GET /api/v1/admin/trends/outside-hosts`) shows the
same table with period, minimum-sites and Turkish-only filters and a TSV download. The command and the tab list
registrable names by how many sites loaded them in the period, with how many of those are
Turkish (`.tr` or in the CrUX Türkiye list), how many host names under it were seen, the request types and examples.
CDNs, fonts and payment widgets show up too: a high count alone does not make a name an ad server.
`CATEGORY_THIRD_PARTY_HOSTS=false` switches recording off. These settings are code defaults, not passed through compose.

### Türkiye ad and tracker lists (decisions on outside hosts)

The same tab is where the measurement becomes lists (`backend/app/adtech.py`, `/api/v1/admin/adtech/*`). The
automatic pipeline below decides, checks and removes entries by itself; the tab shows what it did. A person may decide
over it at any time, and then it leaves the name alone.

- **Candidates** ("Kararsız kalanlar") are names that at least `CATEGORY_ADTECH_MIN_TURKISH_SITES` (5) Turkish
  sites loaded in 30 days with a script, frame, request, beacon or image, and that nobody has decided on (neither
  the name nor a host under it). Never candidates: `NEVER_LIST` in `adtech.py` (CDNs, big platforms, captchas,
  consent tools, payments: blocking them breaks pages), names Cat-Egory classifies as CDN, cloud, search or hosting,
  and names seen only as fonts and styles.
- **Deciding**: pick the whole name or one host under it (for platforms that also serve content, such as
  `mc.yandex.ru`), then Reklam / Pop-under / İzleyici (listed) or Altyapı / Yok say (never listed, no longer a
  candidate). A whole name on `NEVER_LIST` cannot be listed, only hosts under it. A name no scanned site loaded in
  30 days cannot be decided on. Each decision keeps the measurement it was made on and is in the audit log
  (`adtech.decide`, `adtech.withdraw`, `adtech.undecide`, `adtech.expire`).
- **Listeden çıkar** takes a listed name off the lists (a reported false positive) but keeps it decided; "… kararını sil" under **Değiştir**
  forgets the decision, and the name can be a candidate again. A listed name no scanned site has loaded for
  `CATEGORY_ADTECH_STALE_DAYS` (90) is withdrawn at the next hourly feed build.
- **Automatic decisions** (`backend/app/adtech_auto.py`, on unless `CATEGORY_ADTECH_AUTO=false`). Every ten
  minutes `category.maintenance.adtech_auto` sends the crawler the next candidates, most Turkish sites first: up to
  `CATEGORY_ADTECH_PROBES_PER_HOUR` (12) in any hour and three at a time (`IN_FLIGHT`), so site scans keep most of
  the crawler. The crawler (`category.crawl.adtech_probe`, `crawler/probe.py`) opens
  `CATEGORY_ADTECH_PROBE_SITES` (5) Turkish sites that loaded the name in the last 7 days twice, as they are and
  with every request to the name aborted, reads their `ads.txt` and the name's own home page (robots.txt honoured,
  through the egress proxy, nothing stored but the numbers). The result goes through
  `category.scan.adtech_handoff` on the scan worker, because the crawler's Redis user may only write to the scan
  and fast queues (`deployment/redis/crawler.acl`). `category.classify.adtech_judge` then runs on the core worker's
  maintenance queue (the classify queue can hold hundreds of site classifications) and works out:
  - the **breakage test**: a site is broken without the name when its page fails, lands on another host, returns
    an error, or keeps less than 70% of its visible text or of its links to the site itself (an ad widget's links
    going away is the point of blocking it); the test is ok when at least two sites dropped the name's requests and
    none broke;
  - **ads.txt**: how many of the sites name it among the companies they sell ads through;
  - the **model's answer** (the configured provider, EVREN in production): ads, popunder, tracking,
    infrastructure or unknown, with a confidence. Judgements have their own budget,
    `CATEGORY_ADTECH_DAILY_TOKENS` (1M a day, ~2k tokens each), apart from `CATEGORY_AI_DAILY_TOKEN_CAP`, which
    site classification fills by the evening; they still stop while EVREN's daily limit is used up.

  It lists the name when the model says ads, popunder or tracking with at least `CATEGORY_ADTECH_AUTO_CONFIDENCE`
  (0.90) and the breakage test is ok, or, for ads, the test could not tell (no site asked for the name that visit)
  but at least one site's `ads.txt` names it; it marks it infrastructure when the model says so with that
  confidence. Anything else stays a candidate, with the judgement shown under it, and is looked at again after
  `CATEGORY_ADTECH_RETRY_DAYS` (30). The next day instead: a failed probe (crawler error, EVREN's daily limit), and
  a sure answer only the breakage test held back (inconclusive or a broken site; at most three judgements in those
  30 days). Nothing is
  decided when the name's own page aims text at a model, nor over a person's decision. Each judgement is kept in
  `adtech_judgements` (the probe, the answer, the tokens).
- **What a listed name blocks** (`adtech_hosts.scope`, worked out by `adtech.blocks` at each build): `registrable`
  the name and its subdomains, `host` one host, `hosts` only the hosts under the name that sites load. The pipeline
  lists a tracker as `hosts` unless at least half of its sites load the bare name (or its `www`): the telemetry of
  `visualstudio.com` comes from `dc.services.visualstudio.com`, the rest is where people work. Ad networks are listed
  whole. A person who picks the whole name in the tab lists it whole. Hosts under a listed name count when at least
  two sites loaded them in the last 90 days (the most loaded one always). `.adblock` and `.rpz` cover subdomains, so
  they carry the shortest names; `.txt` and `.hosts` block only what they spell, so they carry every such host too.
- **The second look.** What an outside host does cannot be seen by opening it, as a site's category can, so a person's
  audit added little and was replaced on 2026-12-29. An automatic entry is published only once another model
  (`CATEGORY_ADTECH_SECOND_MODEL`, `deepseek-v4.1-flash` on EVREN; `*_SECOND_MODEL` or the first model itself elsewhere)
  has been asked, on the same evidence and without the first answer, what a visitor would lose if the name were blocked
  everywhere, and says "nothing" with at least 0.8. "Something", or infrastructure, drops the entry; "unknown" leaves it
  listed but unpublished ("İkinci modeli bekleyen") until it is asked again after 30 days. Names that 500 Turkish sites or
  more loaded when they were listed (`WIDE_SITES`) have to pass on two different days.
- **New tests.** Every published entry is probed again after `CATEGORY_ADTECH_RECHECK_DAYS` (30), on other sites than the
  last time where there are enough, and gets a second look again. One failure (a site broke, or the second model objects)
  means another test the next day; two in a row take the name off (`adtech.drop` in the audit log), and it is a candidate
  again after 30 days. Entries that wait to be published are tested before new candidates; both share the hourly limit.
- **Names that carry a site's own code** (tag managers, form and pop-up builders, the ad SDK of video players) are on
  `NEVER_LIST` with the CDNs; automatic entries on names that join it are dropped at the next run.
- **Publishing** is off until `CATEGORY_ADTECH_LISTS=true` (in `.env`, then `make up`): the hourly build then writes
  `tr-ads` (ads, pop-unders), `tr-trackers` and `profile-dns` (both plus every confirmed threat) in the four list
  formats, CC0; `/api/v1/adtech` and the `/feeds/adtech` page list every entry with its evidence; the custom builder
  takes `ads=true` and `trackers=true`. Decisions made before that are kept and published then.

### Monthly infographic (admin "İnfografik" tab)

`GET /api/v1/admin/infographic?month=YYYY-MM` (default: the last finished month, Türkiye time; `scans:read`) returns
one month's figures, defined as the KPI report of 2026-11-20 asks: unique domains apart from events, stocks apart
from monthly flows, and every rate with its numerator and denominator.

The tab draws six 1080×1350 cards, one idea on each, in Turkish or English (`frontend/components/InfographicCards.tsx`;
the dressed cat is `CostumedCat.tsx`, apart from the site's own cats). It saves them as PNG in the browser, one by one
or together, and writes a post text that says the AI's share first. Cards can be left out; one whose number is missing
that month is not offered.

| Card | What it says | How it is counted |
|---|---|---|
| The month | websites with a published category, and how many got their first one this month | unique registrable domains, at the snapshot |
| Illegal gambling | how many of every 100 published websites | of `totals.listed`: published, confirmed threats left out. Mirrors are searched for on purpose, and the card says that this is not the share of the whole internet |
| Threats | new threat sites and the five brands named most | confirmed by a person, the page detector or Octryx (`own_domains`) |
| Copies | the most names behind one page | threats of the month whose last scan has word for word the same text (`threats/campaigns.py` `clone_groups`): one per registrable name, error pages and texts that harmless sites show as well left out. A shared server or name server does not count |
| .tr websites | the five largest categories | of `totals.tr_listed` |
| Who decides | the share a person checked, and where the lists can be used | `verified` ÷ `published` |

The endpoint also returns figures no card shows: the discovery funnel, the review flow, AI quality with its Wilson
interval, the crawler, and usage (downloads and lookups are requests, not users). Not measured: the delay from a
certificate log entry to our detection, and API response times.

Only what is published anyway goes in: never a looked-up name, the national (USOM) list or VirusTotal answers.
The site address printed on the cards is `CATEGORY_PUBLIC_SITE_URL` (also passed to the admin UI).

### Two review queues

`GET /api/v1/admin/reviews?queue=categories|threats|all`. *Threat candidates* are look-alikes (`brand_lookalike`,
`lookalike_of:<site>`) and model threat claims (`risk_claim`); everything else is a category review. Quick Review
has a selector, the dashboard counts them apart (`pending_reviews`, `pending_threat_candidates`).

**Secondary categories.** A card shows the model's secondary categories as removable chips; `E` adds one (up to 5).
Approve saves the model's main category with the chips shown (an `approve` when they are the model's own, a `set`
otherwise); Set Category (`S`) saves the chosen main category with them.

**Taking a decision back** (`POST /api/v1/admin/reviews/{id}/undo`, `U` or the Undo button in Quick Review, up to the
last 10 decisions of the session, newest first). Every decision records what it changed in its `review.decide`
audit row (`after.undo`: category rows closed and opened, the domain's fields before and after, threat records added
or re-flagged or withdrawn, evidence marked verified; `backend/app/services/review_undo.py`). Undo puts that back,
deletes the rows the decision added (so a mistaken threat flag no longer counts as a person's verdict for the
detector), opens the task again and writes `review.undo`. Refused (409) for someone else's decision
(`not_yours`), after 24 hours (`too_old`), when anything touched the domain since (`changed_since`: other category
rows, fields, those threat records, or another review of the domain opened or decided) and for decisions made before
2026-12-04 (`no_record`). Feeds follow at the next hourly build.

### Distilling the queue

Measured on 2026-12-30 over 15,015 decisions: 3,064 reviews were open, about 455 came a day, and most repeated a question
that is always answered the same way. `classification/distill.py` sorts the open reviews; with
`CATEGORY_QUEUE_DISTILL=true` (default off) the worker closes these every 15 minutes:

| Rule | Closed when | People's decisions since 2026-12-07 |
|---|---|---|
| `clean_name` | a certificate-log look-alike, but the model claims no threat, our detector found nothing, VirusTotal is clean **also 48 hours later**, the brand is not a word of the host, no free hosting. Category published from 0.90, else the site is watched weekly | 14 of 592 flagged, 11 only "suspicious" |
| `restricted` | the model says illegal gambling, adult or piracy (≥ 0.50) and saw the page; no threat claim, or only "suspicious" with a clean VirusTotal answer. Category published | 0 of 1,003 categories changed, 9 flagged |
| `repeat` | a person flagged the site, the re-scan claims a threat again, same main category. The flag stays | 121 of 123 flagged again |
| `mirror` | parked mirror of a betting family with a betting name and a claim from the name only | 49 of 57 labelled as the rule does |
| `emptied` | a flagged site's page is now parked. The flag stays | 17 of 18 kept |
| `unranked` | an unsure answer about a site outside the top 10,000, not .tr, not asked about by visitors. Nothing is published; next scan in 30 days, or a person once three visitors ask on one day | 239 of 2,101 categories changed |

No rule sets a threat flag. Text aimed at classifiers, community reports, detector hits and answers against a person's
category always stay with a person. A closed review is `skipped` with the note `distilled: <rule>`; each run writes one
`reviews.distill` audit row with the names. Look first, then act:

```bash
$DC exec api python -m backend.cli distill-queue                     # dry run: counts by rule
$DC exec api python -m backend.cli distill-queue --list clean_name   # every name of one rule
$DC exec api python -m backend.cli distill-queue --yes               # close them now
```

VirusTotal is asked about waiting look-alikes before it is asked again about old threats
(`threats/listings.py` `due`): the free quota does not cover a 72-hour cycle of every confirmed threat. A look-alike
without a second answer after 14 days goes to a person.

What is left is shown in Quick Review: **Today** (`CATEGORY_REVIEW_DAILY_TARGET`, 50 cards a day, the riskiest first, two
threat candidates to one category review), **Bulk confirm** (kinds people flagged 675 of 682 times: list-named pages
VirusTotal also knows, concrete threat claims about real pages; twelve to a page with screenshots, each its own undoable
decision, popular and official sites refused), the two full queues, and **Random check** (published answers drawn at random
for the accuracy figure; 20 at a time, never settled by a rule, not counted towards the day's 50). `GET /api/v1/admin/review-counts` has the numbers.
Measure again before widening a rule.

### Illegal-betting mirrors without review

Numbered mirrors of published illegal-betting families (`ct-mirror-watch`, integrations/mirror_watch.py) skip the
review queue in two cases (`classification/engine.py` `mirror_rule`), unless the model claims a threat, the page
shows prompt-injection signs, or a person already set the domain's category:

- **The AI says `illegal-gambling`** at 0.50 or more: published as the AI's answer, although gambling otherwise needs
  0.90. In the week to 2026-12-06 reviewers kept all 187 such answers on mirrors (372 of 372 from any source).
- **The page is parked and the name says betting** (`bet`, `bahis`, `casino`, `kasino`, `slot`, `rulet`, `poker`,
  `iddaa`, `jackpot`): published as `illegal-gambling` by a **rule** (origin `rule`, source
  `cat-egory-mirror-rule`), not as the AI's answer. Families keep reserve mirrors parked until the live one is
  blocked; the reviewer labelled 139 of 178 such parked names illegal-gambling from the name alone, and chose to
  label all of them (2026-12-06). Outside the mirror families the words decide nothing (22 of 31 stayed parked).
  When a later scan finds a real page, a confident AI answer replaces the rule's label.
- **The page ends on a decoy**: the mirror redirects to a popular or protected site (Google, Facebook), Google's DNS
  page (`dns.google`) or a registry's holding page (`registrypool.com`). The AI then describes the decoy ("search
  engine", "web hosting"), which says nothing about the domain. The family's category from the mirror-watch label
  (`illegal-gambling` or `piracy`) is published by the same **rule**; a mirror without a family label needs a
  betting name. A redirect to the family's next numbered mirror is no decoy: the AI sees the betting page there.
  On 2026-12-15, 2,539 family mirrors redirected somewhere else; 12 were published as their decoy.

Reviews opened before the rule: `$DC exec -T worker python -m backend.cli settle-mirrors` shows how many it would
publish; `--yes` publishes them and closes their reviews (audit `reviews.settle_mirrors`). It also relabels mirrors the
AI published as their decoy (`decoy_published`); a person's category is never changed.

### Registry allocation rules (.gov.tr, .edu.tr, …)

Some Turkish suffixes are only allocated to one kind of holder after a document check (TRABİS, "belgeli alan
adları"): `gov.tr`, `bel.tr`, `pol.tr`, `tsk.tr` → government; `edu.tr`, `k12.tr` → education; `av.tr` → legal;
`dr.tr` → health-information; `kep.tr` → email. When a scan of such a domain fails or is refused although the name
resolves (several public sites drop requests from any user agent containing "bot"), and nothing else has
classified it, the category is taken from this rule (origin `rule`, source `cat-egory-registry-rules`, no
confidence). A later AI, human or community classification replaces it. Rules: `classification/registry_rules.py`.
For domains scanned before the rules existed:

```bash
$DC exec api python -m backend.cli apply-registry-rules          # dry run
$DC exec api python -m backend.cli apply-registry-rules --yes
```

### Certificate-transparency brand watch (phishing early warning)

`certstream` (certstream-server-go v1.10.1, MIT, pinned by digest) reads the public CT logs Chrome trusts, classic
and static-ct/tiled, and relays new certificate names over the internal `ct` network. **Bandwidth ~35 Mbit/s
continuously (~375 GB/day), almost all of the host's inbound traffic; nothing is stored.** With every operator it
was ~52 Mbit/s (~4,100 certificates/s at 1.6 KB each, measured 2026-12-03; the earlier estimate of 15 Mbit/s was
wrong). Sectigo's logs are left out (`excluded_logs`): Chrome and Apple require logs of at least two operators for
every certificate, so one operator can go without losing any; without Sectigo the relay reads ~3,100
certificates/s and downloads a third less. Never
exclude a second operator. Per-log rates: Prometheus job `certstream` (`certstreamservergo_certs_by_log_total`).
Nothing on disk — read-only file system, no volume, recovery/catch-up and Kafka
forwarding off (`deployment/certstream/config.yaml`). `ct-watch` (our image, no internet access) matches every name
against `integrations/ct_watchlist.yaml` (look-alike folding: Turkish letters, Cyrillic/Greek look-alikes, 0/1/l,
rn→m; official domains and .gov.tr/.edu.tr/… never match) and adds matches from the source `ct-brand-watch` with a
priority-3 scan. Each name at most once per 30 days, at most `CATEGORY_CT_WATCH_MAX_PER_HOUR` (5; one reviewer's
pace) per hour. **These domains go to the threat-candidate queue (reason `brand_lookalike`)**, however confident
the model is: a phishing copy of a bank would otherwise be published as "banking". The one exception: the model
says the page is parked / for sale / a placeholder, however sure (since 2026-12-06; before, 0.90 or a second
model from 0.70: reviewers kept "parked" on all 400 such pages in two weeks), and claims no risk beyond the name itself (only
`lookalike-domain` or the vague `suspicious`, which add nothing to what our own detector already established; the model's own `requires_human_review` is not
used here, only our injection detector) — then nothing is published, no review
is opened, and the domain is re-checked every 7 days (`lookalike_recheck_days`); once the page changes it comes
back to a person. (About 80 % of look-alike names are parked.) No threat flag is set on a watched parked name: the
reviewer's flags on such pages were inconsistent (none, "suspicious", or "look-alike"), and the page proves nothing
yet, so a flag waits for a person when the page changes. Older open reviews:
`$DC exec api python -m backend.cli triage-lookalikes [--yes]` (the dry run says why the rest stay open; an unsure
"parked" that a later answer contradicted stays with a person).

**Names a person already judged harmless.** A short brand token can match an unrelated owner everywhere: "teb"
(TEB) matched every subdomain of teb.pl, a Polish school group, and each one went to review. Once a person has
decided `HARMLESS_AFTER` (3) certificate-log look-alikes under one registrable name and none of them was flagged,
new names under it are not queued again (`classification.engine.harmless_registrable`; checked before the hourly
budget is used), and `triage-lookalikes` closes the open ones. A threat record under that name, active or
expired, brings it back to people; a withdrawn one does not (a person took it back). Shared hosting platforms missing from the public suffix list (`temporary.site`, `mybluehost.me`, …:
`SHARED_HOSTING`) are never judged as a whole, as every subdomain there is a different customer's site. Liveness: heartbeat `ct-watch.stream`, alert
`CtWatchStopped`. To pause it: `$DC stop certstream ct-watch`.

Parsing the CT logs costs about one CPU core, so one host should run one relay. `certstream` also joins the
internal network `ct-relay` (fixed name), where other projects on the same host connect to
`ws://certstream:8080/domains-only` instead of running their own (Octryx: `docker compose --profile ct-shared`).
They never share a network with ct-watch or anything else of ours. Stopping `certstream` stops their CT feed too;
they reconnect when it is back.

ct-watch reads into a bounded queue (50k messages), matches in a separate task and writes hits in a third, so a
burst never makes certstream skip certificates ("client's buffer is full" in certstream's log means ct-watch fell
behind). Every minute it logs `stream alive` with `messages_last_minute`, `names_last_minute`, `hits_last_minute`,
`queued_last_minute`, `dropped_last_minute` (a warning if > 0) and `backlog`. Load-tested at ~5000 messages/s on
one core with zero drops (the live stream is ~1000/s).

### Look-alike domains (homographs and typos of popular sites)

`integrations/lookalike.py` protects the top `CATEGORY_LOOKALIKE_TOP_N` (1000) domains of `majestic-million-top`
without a hand-written list: a name whose label reads the same once look-alike characters are folded
(`аmazon.com` with a Cyrillic а, `amaz0n.net`, `googIe.com`) or differs by one letter with the same suffix
(`amazom.com`, `gooogle.com`, labels ≥ 6 characters) is a look-alike. TLD swaps (`amazon.de`) are not flagged:
they are usually the owner's own sites. Checked on certificate names (ct-watch) and whenever any domain is
classified; a hit always goes to the review queue (reason `lookalike_of:<target>`), where the reviewer can confirm
the risk category **`lookalike-domain`** (taxonomy 1.1.0, code 908; feed `lookalike-domain` and the RPZ). Owners
often register their own look-alikes defensively, so nothing is flagged without a person.

## 3. Third-party sources

Nothing is synced until a maintainer has read the licence and recorded it:

```bash
$DC exec api python -m integrations.cli list
$DC exec api python -m integrations.cli register urlhaus
$DC exec api python -m integrations.cli approve urlhaus --license-slug <SPDX> --license-name "<name>" \
    --license-url <url> --redistribution yes|no --commercial yes|no --attribution-required yes|no \
    --reviewer you@example.org --notes "read terms on YYYY-MM-DD"
$DC exec api python -m integrations.cli sync urlhaus
```

### Discovery (popular-site lists)

Entries with `discover: true` in `integrations/sources.yaml` only bring domains in; syncing never scans. The
`category.discovery.queue` task then queues their first scans slowly at priority 8 (after manual and scheduled
work): first the names visitors looked up while we did not know them, then suggested domains accepted by the
community intake (`ADMIN_GUIDE.md`, Moderation), then by the source's `discover_priority` (1 `crux-top-tr`: what people in Türkiye open; 2 `majestic-million-tr`;
3 `majestic-million-top`: the world's popular sites), then most popular first within it. A domain in several lists
takes its best place. Popularity is the row in the source file, so both Majestic cuts agree, or the source's own rank
(CrUX gives buckets: 1000, 5000, 10000, 50000; random order inside a bucket). Half of
each batch (`CATEGORY_DISCOVERY_THIN_SHARE`, 0.5; 0 turns it off) goes to names that hint at a thin category, one
with fewer than `CATEGORY_DISCOVERY_THIN_TARGET` (150) domains: vpn, proxy, anydesk, muzayede, radyo, emlak, vape ...
(`THIN_HINTS` in `backend/app/discovery.py`). The thinnest category goes first and each category takes one name in
turn, so the block lists and Yaş Mama get examples of rare categories without waiting for the whole popularity
order. A category drops out once it has enough domains. Limits:
- at most `CATEGORY_DISCOVERY_BATCH_SIZE` (15) per run;
- at most `CATEGORY_DISCOVERY_DAILY_BUDGET` (1,000) per day, Türkiye time;
- nothing while `CATEGORY_DISCOVERY_MAX_QUEUED` (30) scans are waiting;
- nothing once this EVREN day's tokens reach `CATEGORY_AI_DAILY_TOKEN_CAP`. That count covers every task, not just
  discovery, and starts again with EVREN's own day (`CATEGORY_EVREN_QUOTA_RESET_UTC_HOUR`, 00:00 UTC = 03:00
  Türkiye time); 0 means no cap;
- nothing while EVREN's daily limit itself is used up (see *EVREN's daily token limit* below).

One classification uses ~7k EVREN tokens on average, so 1,000/day is ~7M tokens. Agreed on 2026-11-15: Cat-Egory
may use 60 % of the account's quota. Since 2026-12-01 the account has a daily limit of about 10M tokens for all its
keys together, so the cap belongs below it, e.g. `CATEGORY_AI_DAILY_TOKEN_CAP=8000000`: the rest is left for
visitors' lookups, re-scans and the account's other apps. The cap is the real limit; the domain budget only spreads
the work over the day.

To watch usage, see `category_ai_tokens_today` (this EVREN day), `category_ai_daily_token_cap` and
`category_ai_quota_paused_seconds` on `/metrics`.

#### EVREN's daily token limit

Since 2026-12-01 (the end of the free period) EVREN refuses every request once the account's tokens for the day are
used up: HTTP 429 "Günlük token limitiniz aşıldı (tüm API anahtarlarınızın toplamı)". About 10M tokens were allowed
on 1 and 2 December, and the limit starts again at 00:00 UTC. It covers every key of the account, so other apps on
the same account are refused too.

When the gateway says so, the worker stores a pause in Redis until the next reset (`ai_providers/quota.py`):

- no EVREN request is sent until then, by any worker or task; a classification records one `quota: ...` error row
  and stops without spending its retries (the old behaviour asked four times in 30 minutes, then gave up);
- discovery queues nothing;
- at 00:15 UTC (03:15 Türkiye time) `category.maintenance.requeue_quota_deferred` queues the classification of
  every scan the limit held back in the last 7 days, from the stored page, without a new crawl. A scan is skipped
  when the domain was answered or scanned again since. Each scan is queued at most once a day.

**Open requests per model.** The gateway also limits how many requests the account may have open on one model at a
time, and lowers it when the model is busy: 429 "Model şu an yoğun; hesabınız bu modelde en fazla 1 eşzamanlı istek
açabilir" (normally 2; 1 on the afternoon of 2026-12-06, when it refused about 60 calls an hour). This is not a
pause. Every worker takes a slot per model in Redis before calling (`ai_providers/quota.py`
`RedisConcurrencyGate`, `CATEGORY_EVREN_MAX_CONCURRENT`, default 2), and the limit the gateway states in that 429 is
learned for 30 minutes, so our own calls queue instead of being refused. A refused call waits (3, 6, … 15 s) and
asks again with the same Idempotency-Key within its deadline (270 s); only then does it fail as `rate` and the
task retries later. Kulvar shares the account, so a few refusals remain possible.
To queue the held-back scans by hand after the reset (dry run without `--yes`):

```bash
$DC exec -T worker python -m backend.cli requeue-quota --yes < /dev/null
``` Large CSV feeds are streamed (a 1M-row list
needs ~15 MB), so run syncs in the `worker` container.

The first discovery sources are two views of the Majestic Million (CC BY 3.0, licence read on its download page
on 2026-11-08): `majestic-million-top` (first 20,000) and `majestic-million-tr` (all `.tr` names). After reading
the licence yourself:

```bash
for s in majestic-million-top majestic-million-tr; do
  $DC exec -T worker python -m integrations.cli register $s
  $DC exec -T worker python -m integrations.cli approve $s --license-slug CC-BY-3.0 \
      --license-name "Creative Commons Attribution 3.0 Unported" \
      --license-url https://creativecommons.org/licenses/by/3.0/ --redistribution yes --commercial yes \
      --attribution-required yes --reviewer you@example.org --notes "read majestic.com/reports/majestic-million"
  $DC exec -T worker python -m integrations.cli sync $s     # or wait for the hourly sync
done
```

Since 2026-11-17 Türkiye comes first: `crux-top-tr` is the Chrome UX Report's list of the origins Chrome users in
Türkiye open most (CC BY 4.0, Google; a monthly cache of the public BigQuery table at github.com/zakird/crux-top-lists,
the newest month found by trying `{yyyymm}` back four months). The top 50,000 origins become ~40,000 sites
(`registrable_only`: www.x.com and m.x.com are x.com); the top 10,000 are ~8,100. After reading the licence on
https://developer.chrome.com/docs/crux/methodology:

```bash
$DC exec -T worker python -m integrations.cli register crux-top-tr
$DC exec -T worker python -m integrations.cli approve crux-top-tr --license-slug CC-BY-4.0 \
    --license-name "Creative Commons Attribution 4.0 International" \
    --license-url https://creativecommons.org/licenses/by/4.0/ --redistribution yes --commercial yes \
    --attribution-required yes --reviewer you@example.org --notes "read developer.chrome.com/docs/crux/methodology"
$DC exec -T worker python -m integrations.cli sync crux-top-tr
```

**Threat lists as candidates** (THREATS.md, phase 1). Phishing.Database, OpenPhish and URLhaus are
`candidates_only`: their hosts go to `threat_feed_entries`, a few an hour are scanned and judged by us. URLhaus needs
the abuse.ch Auth-Key in the worker (`CATEGORY_ABUSECH_AUTH_KEY`; `.env` may call it `URLHAUS_AUTH_KEY` or
`ABUSECH_AUTH_KEY`); it is put into the download path at run time and never stored. After reading each list's terms:

```bash
for s in phishing-database phishing-database-links openphish urlhaus; do
  $DC exec -T worker python -m integrations.cli register $s
  $DC exec -T worker python -m integrations.cli approve $s --license-slug "terms-$s" --license-name "$s terms" \
      --redistribution no --commercial no --attribution-required yes --reviewer you@example.org \
      --notes "candidates only: hosts are scanned and judged by us; nothing of the list is published"
  $DC exec -T worker python -m integrations.cli sync $s
done
```

Then `category.threats.feed_candidates` (every 15 minutes) queues `CATEGORY_THREAT_FEED_CANDIDATES_PER_HOUR` (6)
an hour: names resembling a watched Turkish brand first, then .tr names (`CATEGORY_THREAT_FEED_MIN_RELEVANCE`, 1),
and `CATEGORY_THREAT_FEED_GLOBAL_PER_HOUR` (12) worldwide phishing candidates, newest first, judged by our detector
without the AI (THREATS.md, "Worldwide candidates and one-page scans"). Where a phishing list gives the page's link,
that page is scanned (`CATEGORY_THREAT_PAGE_SCANS`, on). `phishing-database-links` (the same project's full links,
~66 MB a day, `watched_only`: only Türkiye-related names and look-alikes of watched brands are kept) is approved
like the others. Phishing.Database is ~390,000 names (11 MB, synced daily); the table keeps them all so the detector
can say which of its positives a list also names.

**A list that stops changing.** A sync can succeed every day while the publisher no longer updates the file:
Phishing.Database's GitHub lists froze on 2026-10-02, and its ~1,900 Türkiye-related names were all picked by
2026-11-26, after which the Türkiye share of the candidates stayed at 0. Each sync now records a digest of the whole
list and when it last changed (`changed_at` in the `source.sync` audit row); `category_threat_list_unchanged_seconds`
shows it per enabled list synced in the last 3 days, and the `ThreatListUnchanged` warning (Prometheus only, not
Telegram) fires after 7 days. Then check the publisher; while it is frozen, either leave it (worldwide picks skip
hosts first seen more than `CATEGORY_THREAT_FEED_GLOBAL_MAX_AGE_HOURS`, 72, ago) or turn the source off
(`UPDATE data_sources SET enabled = false WHERE slug = '…';` in psql; `integrations.cli approve` turns it on again).
A disabled list is neither synced nor picked from; its entries stay for the review card's "listed by" either way.

After changing the detector's rule (`threats/detector.py`, THREATS.md), measure the change on the pages already
judged before trusting it — read-only, nothing is stored or flagged:

```bash
$DC exec -T worker python -m threats.detector replay < /dev/null    # --from-rule page_proven_v1 (default)
```

Sources with `--redistribution no` are used internally only: their threat flags are not shown by the API and
never enter feeds.

## 4. Backups

```bash
make backup                                    # now, through the systemd unit: the nightly settings (BACKUP_DIR, ...)
sudo ./deployment/scripts/backup.sh [dir]      # the script alone: BACKUP_DIR or ./backups, on the system disk
sudo ./deployment/scripts/restore.sh /mnt/yedek/cat-egory/postgres-<stamp>.dump   # destructive, asks for confirmation
```

Nightly at 02:30 with a systemd timer (`make backup-timer`, again after the unit changes; check with
`systemctl list-timers cat-egory-backup.timer` and `journalctl -u cat-egory-backup.service`). A run that was missed
while the host was off starts at the next boot. `make backup` starts the same unit and waits for it; it refuses
while the installed unit differs from `deployment/systemd/` (run `make backup-timer` first), since the script run
alone falls back to `./backups` and wrote a 26 GB repository to the system disk once (2026-12-18).
`make restore-test` verifies the checksums and restores the newest dump into a throwaway container with no network;
the live stack is not touched; pass the directory (`sudo ./deployment/scripts/restore-test.sh /mnt/yedek/cat-egory`).

Every night writes a full dump and a snapshot of the object store into a restic repository beside the dumps
(`restic-objects/`, same pinned image as the off-site copy, no network, no password: it sits next to the unencrypted
dumps in a root-only directory). The object store was 24.8 GB on 2026-12-17 and grows ~1.2 GB a day while artefacts
are kept 180 days; a whole-archive tarball each night (until 2026-12-18) wrote all of it again and would have reached
~200 GB a night. restic writes only what changed since the last snapshot, yet each snapshot restores on its own.
After the snapshot it forgets the oldest beyond `KEEP_OBJECTS`, prunes, and reads back 5 % of the data. The nightly
unit keeps all of it off the system disk:

| Setting (unit) | Value | Meaning |
|---|---|---|
| `BACKUP_DIR` | `/mnt/yedek/cat-egory` | written straight to the backup disk (three sets on the system disk had taken ~75 GB) |
| `BACKUP_REQUIRE_MOUNT` | `/mnt/yedek` | not mounted: the run fails (BackupStale) instead of filling an empty directory on the system disk |
| `KEEP` / `KEEP_OBJECTS` | 14 / 14 (default) | dumps / object-store snapshots kept; the off-site copy keeps the longer history |
| `BACKUP_COPY_OPTIONAL` | `/mnt/yedek-usb/cat-egory` | the USB stick, a spare: a failure is only a warning |
| `KEEP_OPTIONAL` / `KEEP_OPTIONAL_OBJECTS` | 3 / 0 | dumps only there: the object store no longer fits on it (1 would mirror the repository) |

`BACKUP_COPY_TO` (copies the dump to further disks and mirrors the repository with rsync, the source then keeps
`KEEP_LOCAL` dumps, 3) still works but is not used. The `objects-*.tar.gz` archives from before the repository are no
longer pruned: once a night has written its snapshot, remove them with
`sudo sh -c 'rm /mnt/yedek/cat-egory/objects-*.tar.gz'`. All of these are
on this machine, so a fire or theft takes them all: set up the off-site copy below.
The dump/restore round trip was tested against PostgreSQL 18. To restore the object store, stop `storage` and empty
the volume, then (`latest` or a snapshot ID from `snapshots`; tag `dump-<stamp>` names the dump of the same night):

```bash
sudo docker run --rm --network none -v /mnt/yedek/cat-egory/restic-objects:/repo \
  restic/restic:0.19.1 --repo /repo --insecure-no-password --no-cache snapshots
sudo docker run --rm --network none -v /mnt/yedek/cat-egory/restic-objects:/repo -v cat-egory_objectdata:/data \
  restic/restic:0.19.1 --repo /repo --insecure-no-password --no-cache restore latest:/objects --target /data
```

### Object store on another disk

The object store (screenshots, page HTML, feeds) heads for ~200 GB with 180 days of artefacts, more than the system
disk holds next to Docker's images and the database. `move-object-store.sh` puts the volume's data on another disk as
a bind mount; the volume's name stays, so compose, `backup.sh`, `offsite-backup.sh` and restore are unchanged:

```bash
sudo ./deployment/scripts/move-object-store.sh --check /mnt/yedek/cat-egory-objects   # looks only
sudo ./deployment/scripts/move-object-store.sh /mnt/yedek/cat-egory-objects
sudo rm -rf /var/lib/docker/volumes/cat-egory_objectdata/_data.before-move            # after checking the site
```

It copies once while everything runs, stops `storage`, copies what changed, compares entries and sizes, then puts an
immutable empty directory where the data was, adds the bind mount to `/etc/fstab` (`nofail`: a missing disk never
stops the boot) and a Docker drop-in (`docker.service.d/20-cat-egory-object-store.conf`) that starts Docker after the
mount, and starts `storage` again. Any failure after the stop puts everything back and starts `storage` on the old
data. If the disk is missing at boot, Docker and the other projects start; only `storage` cannot write (the empty
directory is immutable), so nothing lands on the system disk by mistake. Undo by hand: stop `storage`, `umount` the
volume path, `chattr -i` and remove the empty directory, copy the data back, delete the two fstab lines and the
drop-in, `systemctl daemon-reload`.

### Off-site backup (encrypted)

After each nightly backup, `deployment/scripts/offsite-backup.sh` copies the newest dump and the object store to
a storage bucket with restic (pinned image, run through Docker).
- **Encryption:** everything is encrypted on this machine first, so the provider only ever holds ciphertext. The
  dumps contain e-mail addresses and password hashes.
- **Uploads:** the object store is backed up file by file, so each night uploads only what changed.
- **Retention:** 14 daily, 8 weekly and 12 monthly snapshots.
- **Checks:** every run verifies the repository structure.
- **Failure:** a failed upload is only a warning in the nightly run. It has its own heartbeat, and the
  **OffsiteBackupStale** alert fires after 36 hours without a successful upload.

Setup (once; Cloudflare R2 shown, B2 works too, see `deployment/offsite.env.example`):

1. In Cloudflare, go to R2 and create the bucket `cat-egory-backup`. Then under Manage API tokens, create a token
   with **Object Read & Write** on that bucket only.
2. Put the settings in a root-only file outside the repository:
   ```bash
   sudo install -d -m 700 /etc/cat-egory
   sudo install -m 600 deployment/offsite.env.example /etc/cat-egory/offsite.env
   sudo nano /etc/cat-egory/offsite.env      # account ID, access key ID, secret access key
   ```
3. Run `make offsite-init`. It creates the encryption password (`/etc/cat-egory/offsite.password`) and the
   repository. **Copy the password into your password manager**: without it the off-site copy cannot be read, and the
   password itself is not in the backup. To show it, run `sudo cat /etc/cat-egory/offsite.password`.
4. Run the first upload by hand (it can take a while): `sudo ./deployment/scripts/offsite-backup.sh backup`. Then run
   `make offsite-check`, which lists the snapshots and reads back 5 % of the data.

Restore drill, the "restore drill once" item in the checklist below. It does not touch the live stack. The whole
snapshot comes back (about 18 GiB in December 2026, 28 minutes from Drive), so restore onto a disk with room for it,
not into `/tmp`: on recent Ubuntu releases `/tmp` is a RAM disk (tmpfs, here 16 GB) and the snapshot does not
fit. Keep it clear of the 02:30 backup and the 03:30 patch run:

```bash
sudo ./deployment/scripts/offsite-backup.sh restore latest /mnt/yedek/offsite-restore
sudo ./deployment/scripts/restore-test.sh /mnt/yedek/offsite-restore     # restores the dump into a throwaway database
sudo rm -rf /mnt/yedek/offsite-restore
```

**Google Drive (or another rclone remote) instead of a bucket.** restic reaches Drive through rclone: with
`RCLONE_REMOTE` set in `offsite.env`, every command starts the official rclone image (pinned) next to restic, on a
Docker network of its own, and stops it afterwards. The token stays on this machine in
`/etc/cat-egory/rclone/rclone.conf` (root only). Drive gets the same ciphertext a bucket would.

1. Create the remote. Over SSH, forward the sign-in port from the machine with the browser first:
   ```bash
   ssh -L 53682:127.0.0.1:53682 <server>
   sudo ./deployment/scripts/offsite-backup.sh rclone-config
   ```
   rclone's shared client ID stops working during 2026, so create your own first (once): in the Google Cloud
   console make a project, enable the **Google Drive API**, set up the OAuth consent screen (External) with the
   scope `.../auth/drive.file`, **publish it to *In production*** (while it is in *Testing*, Google ends the sign-in
   after 7 days and the nightly copy stops; `drive.file` needs no verification), and create an OAuth client of type
   **Desktop app**. Then answer: `n` (new remote), name `gdrive`, storage `drive`, your client ID and secret, scope
   **`drive.file`** (rclone sees only the files it created, never the rest of the Drive), no service account, no
   advanced config, **`y`** to use a web browser. Open the URL it prints in the browser on the other end of the
   tunnel; Google warns that the app is unverified (it is yours: Advanced, then continue) and asks for access. Then
   `n` (no shared drive), `y`, `q`.
2. Add the target to `/etc/cat-egory/offsite.env` (`sudo nano`): `RCLONE_REMOTE=gdrive:cat-egory-backup`. A
   `RESTIC_REPOSITORY` line in the file is then only the old target for `copy-old`.
3. Moving from a bucket: `sudo ./deployment/scripts/offsite-backup.sh copy-old` creates the repository on Drive with
   the same password and chunking, copies every snapshot from `RESTIC_REPOSITORY` (the bucket keeps them too) and
   checks the result. Run it away from 03:00, when the nightly backup locks the repository. Starting fresh instead:
   `make offsite-init` (the existing password is kept).
4. `make offsite-check`. From now on the nightly copy goes to Drive only; delete the bucket and its token when a
   few nightly runs and a restore drill have passed.

Files restic prunes go to the Drive trash and leave it after 30 days, so the space used is a little more than
the repository itself.

The bucket token (or the rclone token) sits on this server, so someone who takes over the server could also delete
the off-site copies. For that case, copy a backup to a disk kept elsewhere every few months.

## 5. Monitoring

**Telegram alerts.** Set `CATEGORY_ALERT_TELEGRAM_TOKEN` (from @BotFather) and `CATEGORY_ALERT_TELEGRAM_CHAT_ID` in
`.env`, then `$DC up -d alertmanager prometheus`. Only critical alerts are sent, grouped, at most once a day per alert
while it lasts, plus a message when it ends. Messages are in Turkish: each rule's `telegram` annotation
(`deployment/prometheus/alerts.yml`), falling back to its English `summary`. Send a test:
`$DC exec alertmanager amtool alert add alertname=Test severity=critical --annotation=telegram="deneme" --alertmanager.url=http://127.0.0.1:9093`.

**Daily summary.** With the same two settings, the main worker sends one Turkish message a day at 09:00 Türkiye time:
yesterday's newly categorised sites, scans, AI answers and tokens against the cap, the
review queue, threats added and removed, community reports waiting (with what the model makes of
them, and how many suggested domains intake accepted), the newest feed build, the
age of the backups, and what the CVE watch and the nightly patch found (below). It only reads the database and
Redis. Preview it, or send it now:
`$DC exec worker python -m backend.cli daily-report [--send]`. Turn it off with `CATEGORY_DAILY_REPORT_ENABLED=false`.
The token reaches the alertmanager and the main worker only.

**What visitors use.** Prometheus scrapes three targets: the admin API (`/metrics`, everything below), the public
API (`api:9100`, request counters and process memory only; the port is not published and the tunnel does not forward
it) and the public site (`frontend:3000/healthz`). **PublicApiDown** and **SiteDown** fire after 5 minutes without
an answer; the 5xx alert counts both API instances, including crashes (an unhandled error is answered with the
normal error envelope and counted). Prometheus runs on the same machine, so it cannot report the machine or the
home connection being down: for that, turn on Cloudflare's *Tunnel health* notification (Notifications → Add) or any
external uptime check of the public address.

`/metrics` on the admin API exports HTTP metrics and database-derived gauges (cached 30 s):
`category_domains{status}`, `category_scan_jobs{status}`, `category_open_reviews`,
`category_pending_submissions`, `category_active_threats`, `category_ai_predictions_24h{status}`,
`category_feed_age_seconds`, `category_fast_lane_oldest_seconds`, `category_db_metrics_up`, and from Redis
`category_task_last_success_timestamp_seconds{task}` (written by the worker after every successful Celery task)
with `category_heartbeats_up`. Alerts: API down, public API down, site down, DB metrics down, scan backlog, stale feeds, > 20 % invalid AI
answers, API 5xx, **scheduler stopped** (no scan dispatch for 5 minutes: beat or the worker is down), scheduler
never ran, discovery stopped for an hour, heartbeats unreadable, **fast lane stuck** (a suspected threat waited
over 20 minutes).

**The host.** Grafana's **Server** dashboard shows the machine every project shares: CPU by kind and load, memory and
swap, used space and days until the system disk is full at the current pace, disk throughput and busy time, network
per interface, temperatures, out-of-memory kills, clock sync, Linux pressure (PSI: time tasks waited for CPU, memory
or disk), and the top ten programs by CPU and by memory. Sources: `node-exporter` (in the host's network namespace,
listening only on 10.250.62.1:9101, the gateway of the internal `hostmetrics` network; nothing published) and
`process-exporter` (the host's `/proc` read-only, no Docker socket, so it names programs, not containers; groups in
`deployment/prometheus/process-exporter.yml`). Alerts: **HostDiskFull** (system disk > 90 %, critical), disk > 80 %
(system or backup disk), memory < 10 % available, host metrics not scraped, and a stale Docker cleanup (warnings).

**Containers.** Grafana's **Containers** dashboard lists every container on the host (all projects; filter by
project): state, health, restarts, uptime, CPU in cores and against its limit, memory (working set) and against its
limit, OOM kills. The source is `deployment/scripts/container_metrics.py`, a root service on the host
(`cat-egory-container-metrics.service`, installed by `make container-metrics`, which copies the script to
`/usr/local/lib/cat-egory/`: run it again after changing the script; `make container-metrics-check` prints
what it writes). It asks Docker for names, state and restart counts (`docker inspect`) and reads CPU and memory from
each container's cgroup v2, every 30 seconds, into node-exporter's textfile directory (`containers.prom`). Not
cAdvisor: no container gets the Docker socket. The service has no network, no capabilities and a read-only file
system except the textfile directory. Alerts, warnings and Cat-egory's containers only (the outages they lead to
already page): restart loop (3 in 15 minutes), unhealthy for 10 minutes (Docker does not restart unhealthy
containers), not running for 10 minutes (`migrate` excluded), an OOM kill, memory above 90 % of the limit for 15
minutes, and the metrics not written for 5 minutes.

OOM kills in the crawler are Chromium renderers of pages that eat memory. Each page's JavaScript heap is capped at
512 MB (`JS_HEAP_MB`, crawler/browser.py), so such a page crashes on its own (`page_crashed`, not retried) before the
container's 2 GB limit is reached; what is left is memory outside the heap (images, WebAssembly). To see which pages:
`SELECT d.normalized_domain, j.finished_at FROM scan_jobs j JOIN domains d ON d.id = j.domain_id WHERE j.error_code
IN ('page_crashed', 'browser_crashed') ORDER BY j.finished_at DESC LIMIT 20;`

**Pinned Python packages.** The images install `requirements/constraints.txt`: the exact version of every package
(taken with `pip freeze` from a crawler image that worked, so it also holds Playwright). Dependabot proposes updates to
it weekly; CI builds the images from it, checks it for known vulnerabilities (`pip-audit`), scans the built images
with Trivy (fails on a critical finding that has a fix) and keeps a CycloneDX SBOM of each image for 30 days. To
change a dependency on purpose: edit `pyproject.toml`, rebuild, and refresh the file from the running crawler:
`$DC exec -T crawler pip freeze --exclude-editable | grep -v '^cat-egory' > requirements/constraints.txt`.

**Crawler credentials.** The crawler opens hostile pages, so it does not hold the core's secrets. Its Redis user
(`crawler`, rules in `deployment/redis/crawler.acl`, password `REDIS_CRAWLER_PASSWORD`) may take jobs from `crawl` and
`crawl-fast`, write results to `scan` and `fast` and the task heartbeat, and nothing else: no reading the core's keys,
no other queue, no admin command (`tests/unit/test_crawler_redis_acl.py` starts Redis the way compose does and runs a
real Celery worker against it). Its object-store key (`S3_CRAWLER_ACCESS_KEY` / `S3_CRAWLER_SECRET_KEY`, the
storage service's `crawler` identity) may only write into the artefact bucket. Gossip, mingle and worker heartbeat
events are off in the crawler (Dockerfile), since its user may not use those keys. `python -m crawler.selftest` in the
crawler container checks both. Older `.env` files need the three new values (32, 20 and 40 random letters and digits);
`generate-env.sh` writes them for new installs. Residual risk: Celery keeps unacknowledged messages of every queue in
one `unacked` hash, which the crawler's user must be able to use.

**Crawler exit through a VPS** (`deployment/vps-exit/`). The pages the crawler opens (phishing kits, malware hosts)
would otherwise see, log and block the home address, or answer it with something else. With the exit on, egress-proxy
runs in the network namespace of a `wg-exit` container (`docker-compose.vps-exit.yml`): its default route is a
WireGuard tunnel (preshared key on top) to a rented VPS, and an nftables kill switch drops everything else, so when the
tunnel is down crawling fails instead of leaving from home. Its DNS goes to unbound on the VPS through the tunnel. The
crawler still uses `egress-proxy:3128` (an alias of wg-exit on `crawl`); the SSRF checks are unchanged. The VPS
(Ubuntu 24.04, `setup-vps.sh`) keeps no data and no application secret: WireGuard, nftables that forward only new
tcp 80/443 from the tunnel to public addresses (never private, CGNAT, link-local/metadata), unbound for the tunnel
peer, key-only SSH and unattended upgrades (reboot at 04:30 when needed).
- **Test first, without the VPS:** `make wg-exit-selftest` (sudo) builds throw-away network namespaces, runs the
  real `wg-exit.sh` and the VPS ruleset, and checks that the site sees the VPS address only, that other ports,
  private addresses and UDP/DNS do not get out, that 3128 answers the crawl side only, and that nothing leaves when
  the tunnel is gone.
- **Set up:** an SSH key for the VPS (`ssh-keygen -t ed25519 -f ~/.ssh/vps_exit_ed25519`, its `.pub` added when the
  VPS is ordered), then `make wg-exit-vps VPS=<ipv4> [VPS_USER=root] [SSH_FROM=<home ip>/32]`: it makes the keys in
  `/etc/cat-egory/wg-exit/` (root, 0600), configures the VPS over SSH (the preshared key on standard input only) and
  writes `wg-exit.env`. From then on `sudo make up` adds the overlay. `make wg-exit-check` shows the handshake and the
  address the crawler leaves from (asks api.ipify.org through the proxy).
- **Health:** wg-exit is healthy while the last handshake is under 3 minutes old (ContainerUnhealthy after 10
  minutes; a dead tunnel also stops crawling, so CrawlerOutage pages). Recreating wg-exit needs egress-proxy
  recreated too (`make up` does both).
- **Metrics and alerts:** `container_metrics.py` (`make container-metrics` after changing it) reads the tunnel inside
  wg-exit with `wg show wg0 latest-handshakes` and `transfer`, never the commands that print keys:
  `category_wg_exit_peers`, `…_latest_handshake_timestamp_seconds`, `…_received_bytes_total` (the pages fetched)
  and `…_sent_bytes_total`; the Containers dashboard's "VPS exit tunnel" row shows them. Warnings:
  WgExitHandshakeStale (no handshake for 10 minutes), WgExitPeers (not exactly one peer), WgExitTrafficUnusual
  (over 1 MB/s and four times the week's hourly average for 30 minutes). These see the tunnel only; what happens on
  the VPS itself (logins, its own traffic) needs a look there: SSH accepts only the home address, key only.
- **Turn off:** remove `/etc/cat-egory/wg-exit/wg-exit.env` and `sudo make up`: egress-proxy is back on the
  `egress` network and leaves from home again.

**Docker housekeeping.** Every rebuild leaves build cache behind; on 2026-11-17 it had reached ~130 GB and the system
disk 85 %. `deployment/scripts/docker-cleanup.sh` keeps the build cache to 20 GB (most recently used layers) and
removes dangling images; it never touches containers, volumes, networks or tagged images. `make cleanup-timer` installs
it as a weekly timer (Sunday 04:00) and creates `/var/lib/node_exporter/textfile`, where each run records its time and
the space it freed (the Server dashboard; **DockerCleanupStale** after 8 days). The same target installs a **disk guard**
(`docker-cleanup-guard.timer`, every 15 minutes, `docker-cleanup.sh --if-above 80`): quiet while the system disk is
at most 80 % full, above that it cleans at once and keeps only 5 GB of build cache. A day of rebuilds once took 33 GB
(2026-11-19), so the guard acts before **HostDiskFilling** (80 %, 30 minutes) would. The two never run at the same time
(`/run/docker-cleanup.lock`). Run it now:
`sudo ./deployment/scripts/docker-cleanup.sh`. Images a stopped project no longer needs stay until removed by hand
(`sudo docker image prune -a --filter until=168h`).

**CVE watch.** `deployment/scripts/cve_watch.py` scans every image the compose project runs (ours and the
third-party ones: Postgres, Redis, SeaweedFS, cloudflared, Prometheus, Grafana, …) with Trivy every morning at
08:30 and sends what is **new** to the alert Telegram chat in one message; a day with nothing new sends nothing.
- **What counts:** every CRITICAL finding, and HIGH ones that already have a fixed version. A finding (CVE,
  package, installed version) is sent once. Accepted ones go into `/etc/cat-egory/cve-ignore.txt`, one CVE ID per
  line with a `#` comment saying why. Name the images after the ID to accept it only there
  (`CVE-2026-6653 crawler`, short names as in the message); a bare ID mutes it in every image, so the same CVE in
  another image would never be reported.
- **Accepted now:** `CVE-2026-6653 crawler`: Debian 13's libxml2 has no fix. In the crawler only `libllvm19`
  (Mesa's software renderer, part of Playwright's Chromium dependencies) uses it; Chromium parses pages with its
  own copy, so crawled content never reaches it. Drop the line once Debian ships a fix.
- **Accepted now:** `CVE-2026-124851 cloudflared`: libzstd1 in Cloudflare's own image (2026.11.2, the newest on
  26.11.2026); our backend and crawler images already take Debian's fix at build time. Drop the line and update the
  image once Cloudflare ships one with `1.5.7+dfsg-1+deb13u1`.
- **How:** each image is read once into a package list (CycloneDX, per image ID, in `/var/lib/cat-egory/cve-watch`);
  the daily run compares the lists with Trivy's fresh database, so images are exported again only after they
  change. Trivy runs pinned by digest, without the Docker socket and without capabilities.
- **Setup:** `make cve-timer` installs the timer. Then run `make cve-check`: it prints the message and the full
  list without sending or remembering anything. The first real run (`sudo systemctl start cat-egory-cve-watch`)
  sends one summary of everything already known; after that only new findings arrive.
- **Health:** the full list of the last run is in `/var/lib/cat-egory/cve-watch/last.txt`. The daily summary shows
  when the watch last completed, and **CveScanStale** fires after 3 days without a complete run
  (`journalctl -u cat-egory-cve-watch`).
- **In the daily summary:** a complete run leaves its counts in Redis (`category:security-summary`, field
  `cve_scan`): open findings, how many are CRITICAL and new, and who can close them: the nightly patch (OS package
  with a fix in our image), a code change (library pin, Dependabot), a new third-party image tag, or nobody yet (no
  fix published). Accepted findings (`cve-ignore.txt`) are not counted. Numbers older than 36 hours are left out.
- **Fixing:** for our images, rebuild after the base image or `requirements/constraints.txt` moves (`make up`); for
  third-party images, raise the tag in `deployment/docker-compose.yml`. Dependabot proposes both. When the fix is
  only a newer OS package (the tag did not move), `make up` reuses the cached upgrade layer and changes nothing:
  run `make rebuild SERVICES=postgres` (or the image the message names; no `SERVICES` rebuilds all of ours).
  The nightly patch below does exactly this on its own for our images.

**Nightly patch.** `deployment/scripts/auto_patch.py` runs at 03:30 and does the `make rebuild` step above by itself
when it is safe, so OS-package fixes reach our images without waiting for a person.
- **What it touches:** only images this repository builds (`cat-egory/*`: backend, crawler, frontend, postgres,
  certstream, process-exporter, wg-exit) and only HIGH/CRITICAL findings Trivy files under OS packages with a fixed
  version. Library pins (`requirements/constraints.txt`, `package-lock.json`) need a code change and third-party
  images a new tag: the message only counts them, Dependabot proposes the change.
- **When it does nothing:** while the backup runs (it waits, and starts no rebuild after 04:20); when the working
  tree has uncommitted or untracked changes, or `HEAD` is not the commit `make up` / `make rebuild` last deployed
  (`.deployed-commit`), so a half-finished change never ships at night. A skipped night sends one message per set of
  waiting findings, not one every night.
- **How:** each image is tagged `:rollback`, the builder service is built with `--pull --no-cache`, and the new image
  is scanned **before** anything restarts. If it fixes nothing (the distribution has no package yet) the old image is
  put back, nothing restarts and those findings wait seven days. Otherwise the services on it restart with
  `--no-deps` (one-shot `migrate` is left for the next `make up`) and must pass: every container running, Docker
  health `healthy` where defined, `/readyz` of `api` and `admin-api` (database and Redis), and the crawler
  self-test. If one fails, the old images return and the message names the failed check. Postgres is included: a
  restart takes seconds, the apps reconnect (`pool_pre_ping`) and the queue is empty at that hour.
- **Messages:** one Telegram message when something changed, was rolled back, failed or was skipped; a night with
  nothing to fix is silent. The compose files are chosen like the Makefile's (`docker-compose.public.yml` once
  `.env` has a tunnel token, `docker-compose.vps-exit.yml` once `/etc/cat-egory/wg-exit/wg-exit.env` exists); the
  CVE watch uses the same files now, so the wg-exit image is scanned too.
- **Setup:** `make patch-timer`, then `make patch-check` to see what tonight's run would rebuild (changes nothing).
  Run `make up` once afterwards so `.deployed-commit` exists.
- **Health:** the daily summary shows when it last completed; **AutoPatchStale** fires after 3 days without a
  complete run (a rollback or a failed build records none). Logs: `journalctl -u cat-egory-auto-patch`.
- **In the daily summary:** every run leaves the night in Redis (`category:security-summary`, field `auto_patch`):
  how many findings closed and how many OS findings with a fix stay open in our images ("dağıtımda paket yok": the
  distribution has no package yet). A skipped night, a rollback or a failed run shows its reason with ⚠️.

**Monitor watch.** A stopped Prometheus sends no alert about itself: after a power cut (07.12.2026) Docker brought
the stack back but left `prometheus` and `alertmanager` exited, and nothing alerted for 13 hours.
`deployment/scripts/monitor_watch.py` runs on the host every 5 minutes (and 5 minutes after boot), outside the stack.
- **Healthy:** both containers running and Prometheus answering `/-/ready` on its published port
  (`CATEGORY_ADMIN_BIND` / `PROMETHEUS_PORT`).
- **When not:** after two failed checks in a row (so the restarts of `make up` pass quietly) it runs
  `docker compose start prometheus alertmanager` and checks again a minute later. `start` only starts containers
  that exist: after `make down` it does nothing. A container stopped on purpose with `docker compose stop` is started
  again, so use `make down` or `systemctl stop cat-egory-monitor-watch.timer` for maintenance.
- **Messages:** one Telegram message per incident, saying whether the start fixed it; if it did not, one more when it
  is over. Nothing while all is well. Same bot and chat as the alerts.
- **Setup:** `make monitor-watch`; `make monitor-check` prints the current state (starts, sends and remembers
  nothing). State: `/var/lib/cat-egory/monitor-watch/state.json`. Logs: `journalctl -u cat-egory-monitor-watch`.

**Container guard.** Every Docker network, internal ones included, has an address on the host (its gateway). A
container that is taken over can open any port the host listens on for all addresses (nginx and the projects behind
it, dev servers, SSH, the DNS admin page), and one on an ordinary bridge also reaches the home network, the VPN peers
and other projects' published ports. `deployment/scripts/container-guard.sh` (iptables, IPv4) leaves containers DNS
to the host and the router, node-exporter from the `hostmetrics` network, the internet, other containers and the
published ports listed in `ALLOW_PUBLISHED`; everything else towards the host, private ranges and published ports is
logged and, in enforce mode, refused. SSH, WireGuard, LAN clients and replies are untouched (they never arrive from a
Docker interface).
- **Install:** `make container-guard`: the script goes to `/usr/local/sbin`, a unit runs it after Docker and again
  whenever Docker restarts, settings in `/etc/cat-egory/container-guard.env` (`GUARD_MODE`, `ALLOW_PUBLISHED`,
  `LAN_DNS`). It starts in `audit`: blocks nothing and logs what it would block.
- **Audit, then enforce:** read `sudo journalctl -k -g container-guard --since today` after a day; every line is a
  connection a container made towards the host or the home network. Expected ones go into `ALLOW_PUBLISHED` (a
  published port) or are a reason to change the service; then `GUARD_MODE=enforce` and
  `sudo systemctl restart container-guard`.
- **Undo:** `sudo systemctl stop container-guard` (or `sudo container-guard.sh remove`); `container-guard.sh print`
  shows the rules without applying them.

**Threat fast lane.** Scan jobs at priority 0–2 (`CATEGORY_FAST_LANE_MAX_PRIORITY`): CT look-alikes, Octryx
findings, and scans a person queues at that priority. They may use one crawl slot above
`CATEGORY_MAX_IN_FLIGHT_SCANS` (`CATEGORY_FAST_LANE_EXTRA_SLOTS`). Their scan and classification steps run on
the `fast` queue, which the `worker-fast` container works through on its own. Routine scanning also has its own
`worker-scan` container (queue `scan`: dispatch, DNS pre-check, storing results), and the weekly training of Yaş Mama its
`worker-train`. Long AI calls on the main
`worker` cannot starve it; on 2026-11-15 they did, and scanning stopped for an hour (**scheduler stopped** alert). The crawler reads `crawl-fast`
before `crawl`.

Celery beat stores its last-run times in the `beatdata` volume, so a restart or rebuild does not delay hourly
tasks (feeds, source syncs) by up to an hour.

### Maintenance page (home server offline)

When the home server is off (power or internet cut) Cloudflare cannot reach the tunnel and shows its own error 1033.
`deployment/maintenance-worker/` is a small Cloudflare Worker on `cat-egory.org/*` that passes every request to the
origin unchanged. Only when the origin cannot answer (530, 52x, or 502/503/504 while `make up` restarts the
containers) does a page load get a self-contained maintenance page: status 503 with `Retry-After: 60`, Kostüm
asleep, Turkish and English, reloading itself every minute. Scripts, styles and data requests keep the origin's
own error. The page loads nothing, because the origin with the real stylesheet is the thing that is down.

`api.cat-egory.org` has no Worker on purpose. Pi-hole, AdGuard Home and the other list tools treat a failed download
as "keep the last list". An HTML page with status 200 in its place could break someone's list.

- **Test:** `node --test deployment/maintenance-worker/test/*.test.mjs` (Node 22, no packages). Open
  `src/maintenance.html` in a browser to see the page.
- **Deploy** (Cloudflare account; `npx` fetches wrangler):
  `cd deployment/maintenance-worker && npx wrangler@4 login && npx wrangler@4 deploy`. Then, in the dashboard,
  Workers Routes → `cat-egory.org/*` → *Request limit failure mode*: **Fail open**. The Free plan allows 100,000
  Worker requests a day. Past that, fail open sends requests straight to the origin, so the site keeps working and
  only the maintenance page is missing that day.
- **Check after deploying:** the origin must still see visitors' own addresses, because the rate limits use them.
  Open the site, then confirm that the origin logged your own public address for that request, not a Cloudflare
  one. To see the page itself, stop the tunnel for a minute: `sudo $DC stop cloudflared`, then
  `sudo $DC start cloudflared`. This takes the API offline for that minute too.
- **Too many requests:** if the site gets near 100,000 requests a day, add a route `cat-egory.org/_next/*` with
  *Worker: None*. Static files then skip the Worker. A page load is what needs the maintenance page.
- **Undo:** delete the route in the dashboard, or `npx wrangler@4 delete` in that folder.
- Only one Worker can serve a route. If another Worker is ever put in front of this site, the fallback has to
  move into that Worker.

## 6. Upgrades

```bash
git pull
$DC up -d --build        # `migrate` applies new Alembic migrations before api/worker start
```

Roll back a migration with `$DC run --rm migrate alembic downgrade -1` (take a backup first).

## 7. Production checklist

- [ ] Publish through Cloudflare Tunnel; the admin side stays on a private address (see "Going public" below).
- [x] UI CSP `connect-src` allows only this container's API origin (`frontend/proxy.ts`).
- [x] **Chromium sandbox**: crawler AppArmor profile installed in `/etc/apparmor.d`, `crawler.selftest` reports OK.
- [x] Request bodies are capped (1 MB on the public API), wrong API keys are throttled, the site's fetch cache
      cannot grow with visitor input (pre-launch review 2026-11-15, `tests/integration/test_hardening.py`).
- [x] Public containers off the `edge` network (`docker-compose.public.yml`, added by `make up`; step 5 below).
- [ ] Host firewall: drop egress to private ranges from the Docker bridge networks (defence in depth): the container
      guard (`make container-guard`, section 5), in audit mode until its log is quiet, then enforce.
- [ ] Off-host backups (`offsite-backup.sh`, set up per section 4); restore drill once.
- [ ] Daily CVE watch installed (`make cve-timer`, section 5).
- [ ] Nightly patch installed (`make patch-timer`, section 5).
- [ ] Container metrics service installed (`make container-metrics`, section 5).
- [x] Alertmanager wired to Telegram (`CATEGORY_ALERT_TELEGRAM_CHAT_ID`; test message received 2026-11-09).
- [ ] EVREN: terms questions answered (`EVREN_INTEGRATION.md`), live checklist done. (Project-specific key: done 2026-11-08.)
- [ ] Legal review of the data licence (CC BY 4.0 for own data) and of each enabled source.

### Going public

**Search engines.** Each domain page has its own title and description (main category, or the warning when it is
flagged) and a canonical address; only classified and verified domains may be indexed (unknown, pending and
www.x → x pages say `noindex`). `/robots.txt` points to `/sitemap.xml`: the public pages, every category and every
published domain, read from `/api/v1/feeds/all.json` without being counted as a download. Both need
`CATEGORY_PUBLIC_SITE_URL` (default `https://cat-egory.org`); the admin UI says `noindex` and lists nothing. Pages
are not cached at Cloudflare on purpose: they depend on the visitor's language and count lookups per visitor; the
static files are (`/_next/static`), and the API's fixed reads are cached inside the site. Register the sitemap in
Google Search Console and Bing Webmaster Tools.

The Cloudflare Tunnel dials out, so no port is opened at home. `cloudflared` sits on the `tunnel` network with only
`frontend` and `api`, and has a fixed address, the only one whose `CF-Connecting-IP` header the public API believes.
Its way out to Cloudflare is a network of its own (`tunnelout`), shared with nothing. Admin containers never join
either network.

1. In Cloudflare Zero Trust create a tunnel and copy its token to `CATEGORY_TUNNEL_TOKEN` in `.env`. Public hostnames:
   the site to `http://frontend:3000`, the API to `http://api:8000`. Nothing else: no hostname for `admin-ui`,
   `admin-api`, Grafana, Prometheus or `api:9100`.
2. In `.env`: `CATEGORY_PUBLIC_API_URL` and `CATEGORY_CORS_ORIGINS` to the HTTPS origins (no trailing slash),
   `CATEGORY_CONTACT_EMAIL` and `CATEGORY_OPERATOR_NAME` set, and a `CATEGORY_FRONTEND_API_KEY` (section 1).
3. The admin side stays on a private address and is never given a tunnel hostname. Either the home network
   (`CATEGORY_ADMIN_BIND=<LAN address>`, reachable from home only) or the VPN: `make docker-after-vpn`, then
   `CATEGORY_ADMIN_BIND=<VPN address>`, `CATEGORY_ADMIN_API_URL=http://<VPN address>:8111`,
   `CATEGORY_ADMIN_CORS_ORIGINS=["http://<VPN address>:3012"]`.
4. `$DC --profile public up -d --build`, then `$DC restart prometheus` (new scrape jobs and alerts). `make up` adds
   `--profile public` by itself once `.env` has a tunnel token (`make up PUBLIC=` leaves it out).
5. The public containers leave the `edge` network (`docker-compose.public.yml`). `make up` adds that file together
   with `--profile public`, so it holds whenever `.env` has a tunnel token. From then on `:3010` and `:8110` no
   longer answer on the server's own address (use the public one), and a compromised public container has no route
   to the home network or the internet. It can still open the host's own ports at its networks' gateway addresses;
   the container guard below closes that. By hand:
   `$DC -f deployment/docker-compose.public.yml --profile public up -d`; a later `$DC up` without the extra `-f`
   puts them back on `edge`, so prefer `make up` (or `$DC restart <service>`, which keeps the networks).

Check from outside: `/admin` on the site is a 404; `/metrics` and `/api/v1/admin/me` on the API are 404; `:3012`,
`:8111`, `:3011` and `:9091` do not answer from the internet; `https://<api>/readyz` says `ok`. In Prometheus
(Status → Targets) all three jobs are up.

**Cloudflare settings** (dashboard, not in this repository):

- SSL/TLS: *Always Use HTTPS* on. The site and the API already send `Strict-Transport-Security`.
- A rate-limiting rule on the site's hostname (Security → WAF → Rate limiting rules), for example 120 requests per
  10 seconds per IP → block. Page renders on the server use one service key for all visitors, so the API's
  per-visitor limit does not apply to them; this rule is the per-visitor limit for pages. The API hostname has its
  own limits (60 reads and 10 writes a minute per visitor, 20 wrong keys a minute).
- Notifications: *Tunnel health* to your e-mail. It is the only alert that still works when the server is off.
- Two-factor authentication on the Cloudflare account: whoever controls it controls where the tunnel points.
- Indexing is a choice, not a default here: there is no `robots.txt`, so search engines may index every
  `/domain/<name>` page they find a link to.

**Limits that protect the public API** (defaults; `common/config.py`): request bodies over 1 MB are refused with 413
before they are read (`CATEGORY_MAX_REQUEST_BYTES`; the admin instance allows uploads up to
`CATEGORY_MAX_UPLOAD_BYTES`); after 20 wrong API keys in a minute a client gets 429 instead of 401
(`CATEGORY_AUTH_FAILURE_LIMIT_PER_MINUTE`). These are not passed through `docker-compose.yml`; add them to the `api`
service's environment if you ever need other values.

## 8. Performance (measured 2026-11-07)

Local, single uvicorn worker, PostgreSQL 18, load generator on the same 4-core host, 20 concurrent clients:

| Endpoint | req/s | p50 | p95 |
|---|---|---|---|
| `/healthz` (no DB, framework baseline) | 339 | 46 ms | 130 ms |
| `/api/v1/domain/{domain}` | 142 | 137 ms | 196 ms |
| `/api/v1/url?url=…` | 130 | 149 ms | 211 ms |
| `/api/v1/categories/{id}/domains` | 172 | 113 ms | 161 ms |
| `/api/v1/stats` | 102 | 190 ms | 267 ms |

These are modest single-process numbers. Scale-out path: several API replicas behind the proxy, HTTP caching
(responses carry `ETag` / `Cache-Control`; a CDN can serve lookups and feeds), Redis read-through cache for hot
domains, and `/stats` precomputed by a beat task. Bulk import measured at ≈ 2.5 s per 10 000 domains.
