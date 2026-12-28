# Admin Guide

All commands assume the Docker stack (`deployment/docker-compose.yml`). Shorthand used below:

```bash
DC="docker compose -f deployment/docker-compose.yml --env-file .env"   # prefix with sudo if needed
API=http://127.0.0.1:8111                                              # the ADMIN API (CATEGORY_ADMIN_BIND)
```

## Users and API keys

```bash
$DC exec api python -m backend.cli create-admin --email you@example.org --name "Your Name"
$DC exec api python -m backend.cli create-user --email mod@example.org --name Mod --role moderator
$DC exec api python -m backend.cli create-key --email mod@example.org --name import-script --scopes domains:write --expires-days 90
$DC exec api python -m backend.cli list-keys [--active]
$DC exec api python -m backend.cli revoke-key --prefix abcdefghij
$DC exec api python -m backend.cli revoke-sessions [--email you@example.org]
```

`list-keys` shows each key as `active`, `expired` (past its expiry date; no longer accepted) or `revoked`;
`--active` lists only the keys that still work. Every admin UI sign-in creates a `web sign-in` key (12 hours,
30 days with "remember me"); `revoke-sessions` revokes all of them, signing every browser out.

The key (`cat_<prefix>_<secret>`) is printed **once**; only its hash is stored. Keep it in a password
manager or an environment variable, never in the repository. A key's effective permissions are its scopes
intersected with the user's current role, so demoting or deactivating a user takes effect immediately.

| Scope | Allows | Roles |
|---|---|---|
| `domains:write` | add / import domains | admin, moderator |
| `scans:read` | view the scan queue | admin |
| `scans:write` | queue / cancel scans | admin, moderator |
| `community:write` | community submissions (Phase 6) | all |
| `reviews:write` | human review decisions (Phase 4) | admin, moderator |

## Adding domains

> **Pasting keys:** some terminals wrap pasted text in invisible control sequences (bracketed paste) or add
> a `\r`. A header containing them is rejected by the HTTP server with `Invalid HTTP request received.`
> before the API sees it. Keep only the key itself:
> `CATEGORY_KEY=$(printf '%s' "$CATEGORY_KEY" | grep -oE 'cat_[a-z0-9]{10}_[A-Za-z0-9_-]{43}')` — a valid key
> is 58 characters long.

```bash
export CATEGORY_KEY='cat_...'      # your key
curl -s -X POST $API/api/v1/admin/domains -H "Authorization: Bearer $CATEGORY_KEY" \
     -H 'Content-Type: application/json' -d '{"domains": ["example.com", "bücher.de"], "scan": "new"}'
curl -s -X POST $API/api/v1/admin/domains/import -H "Authorization: Bearer $CATEGORY_KEY" \
     -F file=@domains.csv -F scan=new
```

- Formats: `.csv` `.tsv` (column named domain/url/host/site/website/"alan adı", else first column), `.txt`
  `.hosts` `.list` (one per line or hosts format), `.json` (list, `[{"domain":…}]` or `{"domains":[…]}`),
  `.xlsx` (first sheet). Limits: 5 MB, 10 000 entries per request.
- `scan`: `new` (default) queues scans for newly created domains, `all` for every valid entry, `none` for no scans.
- `source`: slug of an enabled data source (`manual`, `file-import`, ...). Private file imports are recorded
  with the `internal` licence and are not published as CC BY.
- The response lists invalid rows with their row number and a reason code.

## Scan queue

```bash
curl -s $API/api/v1/admin/scans/stats -H "Authorization: Bearer $CATEGORY_KEY"
curl -s "$API/api/v1/admin/scans?status=queued&limit=20" -H "Authorization: Bearer $CATEGORY_KEY"
curl -s -X POST $API/api/v1/admin/scans -H "Authorization: Bearer $CATEGORY_KEY" \
     -H 'Content-Type: application/json' -d '{"domain": "example.com", "priority": 1}'
curl -s -X POST $API/api/v1/admin/scans/<id>/cancel -H "Authorization: Bearer $CATEGORY_KEY"
```

The dispatcher (every 10 s) moves queued jobs to the crawler, at most `CATEGORY_MAX_IN_FLIGHT_SCANS` (default 4)
at a time. Job states: `queued` → `running` → `succeeded` / `blocked` (SSRF policy or robots.txt) / `failed`
(after 3 attempts for temporary errors). The result is visible in the database:

```bash
$DC exec postgres psql -U category -c "SELECT d.normalized_domain, j.status, j.error_code, r.http_status, r.page_title
  FROM scan_jobs j JOIN domains d ON d.id = j.domain_id LEFT JOIN scan_results r ON r.scan_job_id = j.id
  ORDER BY j.queued_at DESC LIMIT 10"
```

## Crawler checks

```bash
$DC exec crawler python -m crawler.selftest      # sandbox, isolation, proxy
$DC logs -f crawler egress-proxy                  # crawl results and proxy refusals
```

## Audit log

Every write (user/key creation, domain add/import, scan create/cancel) is stored in `audit_logs` with actor,
request ID and before/after data:

```bash
$DC exec postgres psql -U category -c "SELECT occurred_at, action, target_id, after FROM audit_logs ORDER BY id DESC LIMIT 10"
```

## Review queue (AI classifications)

Every page shares one frame: a sidebar on wide screens, a bar at the bottom on phones, both with the counts of waiting
work. **Ctrl K** (⌘ K) opens a box that goes to a page by name, or, for a typed or pasted domain, opens its page or adds
and scans it.

Admin UI (`:3012` on `CATEGORY_ADMIN_BIND`): `/admin/reviews` (enter an admin or moderator key). The page opens in **quick mode**: one item at a
time, keys `A` approve, `S` type a category then Enter, `R` reject, `N` skip (shortcuts are off while a text field
has focus; there is deliberately no Enter-to-approve). A click on one of the model's other categories makes it the
main one (the model's main category becomes a secondary one; a click on that chip undoes it); `A` or Enter then
applies it. *Add 20 published AI answers to verify* queues a random
sample of AI classifications that were published without a person (reason `verification_sample`): approving or
correcting them makes them human-verified data and feeds the calibration report. `?view=list` shows the old list. API:

```bash
curl -s "$API/api/v1/admin/reviews?limit=10" -H "Authorization: Bearer $CATEGORY_KEY"
curl -s -X POST $API/api/v1/admin/reviews/<id>/decision -H "Authorization: Bearer $CATEGORY_KEY" \
     -H 'Content-Type: application/json' -d '{"action": "approve"}'          # accept the model's categories
#    {"action": "set", "primary": "news", "secondary": ["sports"], "risk": ["phishing"], "note": "..."}
#    {"action": "reject"}
curl -s $API/api/v1/admin/providers -H "Authorization: Bearer $CATEGORY_KEY"       # add ?probe=true for a live call
curl -s $API/api/v1/admin/calibration -H "Authorization: Bearer $CATEGORY_KEY"     # accuracy per confidence band
```

A decision makes the domain `verified`; confirmed threats become public risk flags and enter the threat feeds.

## Moderation (community)

Web UI: `/admin/moderation`. API: `GET /api/v1/admin/submissions`, `POST /api/v1/admin/submissions/<id>/moderate`
with `{"action": "accept" | "reject" | "spam" | "threat_review", "primary": "...", "secondary": [...], "note": "..."}`.
Accepting a report of the *primary* category requires the new primary category.

**Send to threat review** (on every card except threat reports and new-domain suggestions): a visitor sometimes
writes "phishing, scam" under "this category is wrong", where a threat cannot be reported. The card warns when the
comment names a threat. The button opens a `community_threat` review of the domain in the threat queue, scans its
page again (priority 3) and closes the report as accepted with the note "sent to threat review". The model looks at
the new page, never at the comment; the reviewer sees the comment under the page, marked unverified, with the
national list and VirusTotal answers. The review stays a threat question whatever the model says next, and nothing
is flagged or recategorised until you decide. The public report form now has its own "The site is dangerous"
choice, so most threat reports arrive as threat reports.

**Change category** (on every card except threat reports): when the site is real but the proposal is wrong
(nextdns.io offered as "business"), pick the main category and up to five secondary ones and accept with them; they
are published as checked by a person. On a new-domain suggestion this publishes the category at once (otherwise a
new domain is only added and scanned, and the proposal is never applied); the scan still runs.

**New domains wait less.** Every 15 minutes `category.maintenance.community_intake` accepts suggested domains
without a moderator, within limits (per Türkiye day): a submitter's first 20 suggestions
(`CATEGORY_COMMUNITY_INTAKE_PER_SUBMITTER`), 200 in all (`CATEGORY_COMMUNITY_INTAKE_DAILY`, 0 turns it off), at most
3 community names under one registrable domain (`CATEGORY_COMMUNITY_INTAKE_PER_REGISTRABLE`), never for a submitter
with a submission marked spam, and only names that resolve to public addresses. A `www.` name whose bare name is
known or suggested, a name already listed, and a name that does not resolve are rejected with a note; a temporary DNS
failure is tried again next run. Everything else stays here for you. An accepted name is not published: it joins
discovery (right after the names visitors looked up, under discovery's budget and the AI token cap), and its scan
decides the category. These decisions have no moderator, so they never count towards a contributor's trust. Marking
one submission as spam stops intake for that submitter (account or hashed IP).

**The model's opinion.** A category correction, a wrong or missing category report and a confirmation get the
model's view of the site's latest page before you decide (`category.classify.community_opinions`, every 15 minutes,
10 at a time): agrees, partly or disagrees, with its categories, how sure it is and its one-line description of the
site. A page older than 14 days (`CATEGORY_COMMUNITY_OPINION_MAX_AGE_DAYS`) is scanned again first (priority 6);
after two days without a new page the old one is used. The answer the page already got is reused, so most opinions
cost no tokens; a new question is skipped while EVREN's daily limit or the token cap is used up. The model sees the
page only, never the submitter's comment. **Apply the model's categories** accepts with them (as **Change category**
would); **Apply the submitter's proposal** is the plain accept. Nothing is applied on its own, and threat reports
get no opinion: those stay with a person.

## Feeds

Built hourly by `category.feeds.build`; build now with
`$DC exec worker celery -A backend.app.worker:celery_app call category.feeds.build`. Index: `GET /api/v1/feeds`.
