# Changelog

All notable changes to Cat-Egory. Versions follow [Semantic Versioning](https://semver.org/); until 1.0 any
release may contain breaking changes.

## [Unreleased]

### Classification
- **A site the state closed is not a government site.** The notice that police, a ministry or a court puts in a site's place
  ("Bu İnternet Adresi Erişime Kapatılmıştır", "This website has been seized") was read as `government` because of its
  emblems. Our own rule now records such a site as `parked-domains`, and a threat flag on it ends like that of any site
  taken down. A page that only says access is banned publishes nothing. Names only public bodies can register are left alone.
- **A confirmed imitation no longer takes the category of the site it copies.** Confirming phishing or a look-alike in the
  review queue strikes the model's category out, and any threat strikes out `government`. One click keeps it.
- **The radar counts a brand only when the name names it.** It looked for the letters anywhere, so "mobiletyres" was Obilet
  and "axisbank" İş Bankası. The brand now has to be a word of the name, or proven on the page. The same count feeds the
  home page, the monthly report, the RSS and MISP feeds and the brand in reports to USOM. What is scanned does not change.
  "Vodafone TR" is shown as Vodafone, since many of those sites are after customers in Italy and Spain.

- **Yaş Mama learns from twice the pages.** Our own classifier learns from 32,000 pages instead of 16,000 and is examined on
  every page set aside for the exam, 8,000 instead of 4,000. Training runs in a container of its own (`worker-train`), so
  classification does not wait for it.
- **A new Yaş Mama has to earn its place.** It sits the same exam as the one in use and is not used if it does worse. One
  that disagrees with EVREN too often in real work is set aside for the one before it. A training missed because of a
  restart or a power cut is made up the next day.

### Website
- **A new home page.** It was a dashboard for the maintainer: tiles, bars, a scan chart. Now it shows what a visitor can do:
  the categories as a shelf, a clothes rail that leads to the setup that fits, the brands on the hooks, who decides and how
  often that is right, and what is new. The scan figures moved to `/accuracy`.
- **Menu and footer follow the features.** Setup is in the menu; company DNS, the API, bulk lookup, the ad and tracker
  evidence and the releases are in a grouped footer that shows the version.
- **One size setting.** Every length is in `rem`, so the root font size scales the page: 87.5 % on wide screens, 81.25 % in
  the admin panel, unchanged on phones. Text stays at 12 px or more.
- **The first screen shows what the page is for.** The whole shelf fits under the search box (two boards on a low laptop
  screen). On `/setup` the scene is lower, so the steps are in view as soon as the clothes are picked. On phones the cats
  stand beside the text instead of above the content, and `/categories` starts with links to its groups.
- **The moderator has a name.** Labels say "Confirmed by Ahmet" instead of "a reviewer" or "a person", and "who decides"
  counts the 68 sites settled by visitors' reports apart. Turkish text writes "zeka".
- **People are counted, crawlers are not.** A page kept open for two seconds counts as a visit, as daily totals without a
  cookie and without saying who or which page (migration 0032, admin "Yönelim" tab). Browsers that send Global Privacy
  Control or Do Not Track are left out. The privacy page explains it and names Google Drive as the place of the encrypted backups.
- **Phones get their own drawings.** The network on `/setup` was cut off at both sides; on a phone the internet now stands above
  it and every label is in the picture. The hooks on the home page show all five names instead of three.
- **Mr Kostüm swims on the home page.** With a mask, a snorkel and flippers he follows four fish behind the hooks. He stays still
  for visitors who prefer reduced motion, and on phones the names hang a little lower to leave him room.
- The suggestion form has labels and says what really happens to a suggestion; the file button of the bulk lookup speaks the
  page's language and no longer sticks out on phones.
- Links no longer prefetch. One look at `/categories` made 62 requests, and three pages opened within seconds ran into the
  per-visitor limit at Cloudflare. It is 9 now.
- **The radar** opens with the count and the daily chart, says whose name the sites use and what they do, and gives attacks
  on phones a place of their own. **The categories** stand on boards by group with the number of sites in each, found by
  name or description; a category's page says which ready-made lists block it. **Accuracy** starts with the answer: how
  often the AI is right and who decides. **Changes** shows one row per site.
- **One setup page.** `/setup` replaces the router, company and developer pages. The visitor picks who they are from a
  clothes rail, Mr Kostüm puts the clothes on, and only the steps that fit are shown, for the list they choose. New: a
  recipe that matches a DNS log with the threat list, and an invitation for internet providers. Every guide says whether
  it ran in our lab or follows the vendor's documentation. Old addresses, `#fortigate` and the like included, lead to the
  right place.
- **The page of one site** says what kind of site it is and which of the four ready-made lists block it, tells its history as
  a timeline and asks what is wrong before it shows a form. A dangerous site opens with a full red warning, and its
  category is no longer shown as "confirmed": the subject of a fake page does not make it a real one.
- **The lists page** compares the four profiles in one table. Single lists are folded by group, and the format, licence and
  setup stand beside them.
- **Why is this name blocked?** The evidence for the ad and tracker lists was 24,000 pixels of table. It can be searched (a
  host such as `stats.g.doubleclick.net` finds its rule), filtered and opened in pieces.
- The list builder's "Family + social networks" and "School" templates named categories that do not exist and left social
  networks out.
- Outdated text: unsure answers go to a person only for well-known, .tr or asked-about sites; most suggested sites join the
  queue without a moderator; the setup page lists the DNS filter.

### Admin
- **Mail the owner of a broken-into site from the panel.** The row of a site on "Mobile threats" has a field for the owner's
  address. The notice can be read and edited, then it is sent, and the site counts as told once it has left. Answers go to the
  public contact address. Hosts in the text are written so that no mail program links to them. Migration 0031.
- **The monthly infographic is redrawn.** Six cards with one idea each replace eight cards of tables: the shelf of
  published sites, illegal gambling in every 100 websites, the brands on the bait, one page behind many names, the .tr
  street, and who decides. Turkish and English, saved as PNG one by one or together. The post text says the AI's share
  first.
- **"Campaigns" no longer count a shared server.** The old card chained any two threats that shared an address or name
  servers. On 2026-12-31 its largest "network" had 224 sites, held together by the shared addresses of Netlify and
  Vercel. The new card counts only threats whose pages have word for word the same text. The addresses of Netlify,
  Vercel, Framer, Shopify, AWS Global Accelerator and two parking services no longer link threats in the campaigns tab
  and on review cards either.
- A review card says when only two VirusTotal vendors (CRDF, Gridinsoft) flag a site: weak evidence on its own. Of 790
  proven threats 94 % were flagged by others too, while 586 of our flags had only those two behind them. 73 unsupported
  flags of December were withdrawn.

### API
- `GET /api/v1/domain/{domain}` (and `/url`) has `blocked_by`: the ready-made lists that block the site, by the rules the
  files are built with.

### Operations
- The tests no longer read a local `.env`: switches turned on for the live instance made four of them fail.

### Project
- **The roadmap is rewritten.** It still listed the public site, the remote backup and the container scans as open. The next
  steps are about being dependable: a backup the server cannot delete, lists that do not need our machine, signed lists,
  1.0, then a count-only month, a pilot and a panel that operators run themselves.

## [0.7.0] – 2026-12-31

### Feeds
- **The ad and tracker lists decide on their own.** Deciding on outside names turned out to need evidence a person
  does not have at hand, so a pipeline now does it, up to 12 candidates an hour, three at a time. The crawler opens
  five Turkish sites that load a candidate twice, as they are and with the name blocked, and reads their `ads.txt`
  and the name's own home page; an AI model (EVREN in production) judges from that evidence. A name is listed only
  when the model says ads, pop-under or tracking with at least 0.90 confidence **and** no site broke without it (its
  page failed, moved, or lost 30% of its text or of its links to the site itself); for an ad name, sites naming it
  in their `ads.txt` also count when no site asked for it during the test. A confident "infrastructure" takes it off
  the candidates. Anything else stays a candidate and is looked at again in 30 days, or the next day when only the
  breakage test held back a sure answer. A person can decide over any name at any time;
  `/feeds/adtech` and `GET /api/v1/adtech` show who decided each entry. Judgements have their own daily token budget
  (`CATEGORY_ADTECH_DAILY_TOKENS`). `CATEGORY_ADTECH_AUTO=false` turns it off.
- **Türkiye ad and tracker lists.** The outside-host measurement now feeds three new lists: `tr-ads` (ad networks
  and pop-unders), `tr-trackers` (analytics, pixels, marketing tags) and `profile-dns` ("DNS Filter": both plus every
  confirmed threat), in the four list formats and under CC0 like the threat lists. A name is listed by the automatic
  pipeline above or by a person in the admin tab "Dış alan adları". Candidates are names at least 5 Turkish sites
  loaded in 30 days with a script, frame, request or pixel; CDNs, big platforms, captchas, consent tools and payment
  widgets are never listed whole, though one ad host under them can be. Each decision keeps the measurement it was
  made on, a listed name can be withdrawn, and one no site has loaded for 90 days is withdrawn on its own.
  `/feeds/adtech` and `GET /api/v1/adtech` list every entry with its evidence and where to report a mistake; the
  custom builder takes `ads=true` and `trackers=true`. Off until `CATEGORY_ADTECH_LISTS=true`.
- **The ad and tracker lists check themselves.** Whether an outside host serves ads cannot be seen by opening it, so the
  weekly audit by a person is gone. An entry is published only once a second model, asked what a visitor would lose
  without the name, agrees that it is nothing; names that very many sites load have to pass on two days. Every entry is
  tested again each month on other sites and comes off after two failures in a row. Google Tag Manager, Adobe's tag
  manager, Tealium, two form and pop-up builders and Google's video-ad SDK are never listed whole: sites also run their
  own code through them. `GET /api/v1/adtech` says when each entry was last tested and how many were taken off.
- **A tracker is listed by the hosts sites load, an ad network whole.** Read before publishing, the first 258 automatic
  entries were all whole names, among them `visualstudio.com` for its telemetry host and `bik.gov.tr` for its
  analytics: the breakage test opens the sites that load a name, not the name's own site. A tracker is now blocked only
  on the hosts seen under it, unless sites load the bare name itself. Migration 0025 converts the entries made before.
- The `.txt` and `.hosts` files of the ad and tracker lists spell out the hosts sites load. These formats do not cover
  subdomains, so `doubleclick.net` alone would have blocked none of the ads served from `ad.doubleclick.net`.
- Every list file names its homepage and update interval (`Homepage:`, `Expires: 1 day`), which AdGuard, uBlock
  Origin and Pi-hole front ends read. The headers reach a file with its next content change.

### Crawler
- **Outside hosts of scanned pages are measured.** The crawler now notes which outside hosts a home page loads
  (host names and request types only, never paths or query strings), and the core worker keeps them per site in
  `third_party_hosts`. `backend.cli third-party-hosts` lists the names Türkiye's sites load most, as the first step
  towards a Türkiye ad and tracker list, and the admin tab "Dış alan adları" shows the same table with filters and a
  TSV download. Nothing is published or blocked.

### Classification
- **Mirrors behind a decoy.** Some illegal-betting mirrors redirect a crawler to a harmless site: Google's DNS page,
  Facebook, a registry's holding page. The AI described the decoy, and 12 mirrors were published as "search engine"
  or "web hosting". The mirror rule now records the family's category (illegal gambling or piracy) when a mirror
  ends on a popular or protected site or a known decoy page. A redirect to the family's next numbered mirror is
  judged as before. `backend.cli settle-mirrors` also relabels mirrors already published as their decoy; a person's
  category is never changed.

### Community
- **Threats named in a comment reach a person.** Visitors wrote "Phishing, scam" under "this category is wrong",
  where a threat cannot be reported, and moderation could only change categories. Moderation now has **Send to
  threat review**: the domain gets a threat review (`community_threat`), its page is scanned again, the model looks
  at the page (never the comment), and the reviewer sees the comment beside it. It flags nothing by itself and stays a
  threat question whatever the model answers next. Cards whose comment names a threat say so. The report form gains
  "The site is dangerous (phishing, scam, malware…)".

### Admin
- **The review queue is distilled.** Most cards repeated a question people always answer the same way. Six rules, each
  measured on past decisions, now close those reviews every 15 minutes (`CATEGORY_QUEUE_DISTILL=true`, off by default;
  `backend.cli distill-queue` shows first what they would do); none of them sets a threat flag. The rest comes as a
  "Today" list of 50 cards, the riskiest first, and a "Bulk confirm" screen for the kinds people flag 99 % of the time,
  with screenshots and an undo. The random checks behind the accuracy figure have their own tab.
  VirusTotal is asked a second time about new look-alikes, 48 hours after the first.
- **A new frame for the admin panel.** Wide screens get a sidebar and use their whole width; phones get a bar at the
  bottom (the wrapped row of ten links took a third of the screen) with the other pages behind "Menu". Both show live
  counts of the work that waits, updated after each decision. **Ctrl/⌘ K** goes to any page, opens a domain's page or
  adds and scans a domain. The overview lists what waits, most urgent first, beside the state of the AI and the crawler.
- **Outside hosts reports instead of asking.** The page opened on a table of candidates that need nothing from a person,
  with five unexplained buttons per row. It now says how a name gets on the lists, what the pipeline did last in plain
  sentences, and shows the names that are blocked, waiting, undecided and not blocked; every choice says what it does.
- **Charts and figures.** One set of charts for the panel (lines with a readout under the pointer, columns, rings, ranked
  bars), drawn at their real width: on a wide screen the old ones blew their labels up. The overview shows the last 14
  days of scans and categories; Trends starts with its chart and folds names one visitor asked for once; Lazer Pointer
  shows the three steps towards flagging by itself and its table against people's decisions; Yaş Mama is in four parts
  instead of one page of tables.
- The abuse-report drafts are gone (tab, API, hourly job and settings): they were not used. Reporting to USOM is unchanged.
- On a phone the review buttons stay in reach at the bottom and the next card starts at its top; the tables of scans,
  threats and outside hosts become cards. On a wide screen the letter to USOM stands beside the list.
- A moderation card points at one action instead of three. The long explanations on each page are folded away. The sign-in
  happens once, and an expired one is noticed at the next click.
- Dark theme: the tabs and the model's category chips had dark text on a dark ground.
- The category boxes in quick review suggest categories as you type, Turkish or English names, with or without
  Turkish letters ("cevrim" finds "Çevrimiçi Topluluklar"): ↑/↓ to choose, Enter sets it. They no longer rely on
  the browser's `<datalist>`, which some browsers do not show (none with autofill turned off).
- **Review: pick the main category from the model's own.** A click on one of the model's secondary categories
  makes it the main category (the model's main one becomes secondary); approve or Enter applies it, a click on the
  main chip undoes it. Before, the category had to be typed.

### Website
- The home page and the other fixed pages (`/feeds`, `/radar`, `/accuracy`, `/about`…) name their canonical
  address, as domain and category pages already did. Google Search Console listed 4 pages as duplicates without a
  chosen canonical: the same page reached with extra parameters.
- The easter egg on the site's own domain page (Kostüm and friends) also plays on `/domain/api.cat-egory.org`, the
  API's page.

### Threats
- **Attacks on phones are looked for in every scan.** Exploit kits for iPhones and Android phones are planted in ordinary
  websites. Each scanned home page is searched for published traces of such kits, in its requests, scripts and frames
  (never in links or readable text, so an article about a kit is no finding). A site with a trace is a victim: it gets no
  threat flag, is on no list and is not named. The admin tab "Mobil tehditler" gives a person the text for its owner and
  the mail to USOM, and daily scans show when it is clean. A week after the owner was told, a person may let the site's
  page warn visitors while the trace is still there; the note goes away with the trace.
- **New list `mobile-threats`** (the four list formats and CSV, CC0): confirmed threats whose page hands out an Android
  app, and names a person confirmed as the attacker's own. Threat Radar shows how many sites had a trace, were told and
  are clean again, without names. Both are off until `CATEGORY_MOBILE_THREATS_LIST=true`.
- **New attacks are learned from published research.** Every six hours the worker reads the feeds of twelve security
  teams that publish their own findings, and the lists of names they keep beside their articles. The hosts an article
  marks as the attacker's become traces that every scan looks for. Code takes the names out and the model only picks
  among them; popular sites and hosts many sites load are refused. An article can only make us look: nothing learned
  this way enters a list by itself. `CATEGORY_THREAT_REPORTS=false` turns it off.
- **Names that spread suddenly.** An outside name that several unrelated sites begin to load within two weeks is noted,
  and waits for a person only when a threat list or our own records speak against it too.
- **Lazer Pointer `page_proven_v6`.** People decided 219 of v5's positive verdicts: 200 right, 19 wrong (91 %,
  the gate needs 99 %). All 19 were someone's own login page (a repair shop's admin, a florist, a Webuzo mailbox, a
  German home-security app called HGS) whose host only its name made suspect, with no threat list behind it. On that
  path a brand claim now also needs the brand as a word of the address, a Turkish page for a Turkish brand (airlines
  excepted), a social platform outside a lone subdomain, and an address that is not the page's own name when the
  page claims another brand (Meta Solutions naming Google).
  Hosts a threat list names are judged as before (186 of 186 right). On v5's stored signals v6 keeps 192 right and
  none wrong. The new rule name starts the gate's count afresh.
- **Lazer Pointer `page_proven_v7`.** Of v6's positive verdicts people decided 220: 216 right, 4 wrong (98.2 %, the
  gate needs 99 %). The 4 again had no threat list behind them, only a name like a brand's, and asked for a password
  alone: two addresses of one Outlook server (`toki.pet` resembles TOKİ), a shop's test site offering PayPal, and
  Appie.run, read as Apple. On that path the brand a page names now has to be the one its address imitates (or one of
  the same list, as kits are reused), and a near miss that is the site's own name is no claim. Everything else is
  judged as before, among it the hosts a threat list names (199 of 199 right). The gate's count starts afresh.
- `threats.detector replay` keeps the list reason a page had when it was judged. Lists drop old hosts (OpenPhish
  within days), and the first v6 replay counted 88 such pages as never suspect.
- The Lazer Pointer tab lists its wrong positives (pages it called a threat that a person decided were not, every
  rule version), so they can be read without a database query. A verdict the new checks stopped says why.

### Operations
- Go 1.27.5 for the images we build with Go (`gosu` in the PostgreSQL image, certstream, process-exporter) and
  cloudflared 2026.12.2: the CVE watch reported CVE-2026-97050 in Go's standard library on 2026-12-18. The other
  images it named (Grafana, Prometheus, Alertmanager, node-exporter, Redis, SeaweedFS) wait for their own releases.
- certstream is built with go-chi/chi v5.3.0: the CVE watch reported GHSA-rjr7-jggh-pgcp in v5.2.5 on
  2026-12-19. The busybox finding of the same day (CVE-2026-124747) in the Grafana, Redis and SeaweedFS images
  waits for their releases; our PostgreSQL image took the fix with the nightly patch.
- **The system disk no longer holds backups or the object store.** Each nightly set is a full dump plus the whole
  object store (24.8 GB on 2026-12-17, ~1.2 GB more a day while artefacts are kept 180 days), and three of them on the
  system disk had taken ~75 GB of it. `backup.sh` now writes straight to `BACKUP_DIR` (the backup disk, checked with
  `BACKUP_REQUIRE_MOUNT` first, so an unmounted disk fails the run instead of filling the system disk) and keeps
  `KEEP_OBJECTS` object archives apart from `KEEP` dumps: the nightly timer keeps 14 dumps and 3 archives, the off-site
  copy already keeps the store's history. The USB stick takes the dumps only (`KEEP_OPTIONAL_OBJECTS=0`): one archive
  alone no longer fit, and the copy had failed since 2026-12-16. Install with `make backup-timer`.
- **`deployment/scripts/move-object-store.sh`** moves the `cat-egory_objectdata` volume's data to another disk as a
  bind mount from `/etc/fstab`; the volume, the compose file and the backup scripts stay as they are. Two copies (the
  second with `storage` stopped, compared before anything changes), an immutable empty directory under the mount, a
  Docker drop-in that waits for the mount, and a full roll-back on any failure. `--check` looks without changing
  anything.
- **The object store is backed up incrementally.** Instead of the whole store as one tarball each night (written
  in full again every time, ~200 GB a night at 180 days), `backup.sh` keeps a restic repository beside the dumps
  (`restic-objects/`, the off-site copy's pinned image, no network) that takes only what changed; each snapshot still
  restores on its own. `KEEP_OBJECTS` now counts snapshots (default `KEEP`, 14), and the nightly unit keeps 14.
- **`make backup` runs the nightly unit.** It ran the script with no settings, which writes to `./backups` on the
  system disk; it now starts `cat-egory-backup.service` (the same directory, mount check and retention as the timer)
  and refuses while the installed unit is missing or older than `deployment/systemd/` (`make backup-timer` first).

### Browser extension
- **Cat-Egory Guard 0.3.2 speaks English.** The warning page, the popup and the settings were Turkish only, though
  the extension is on three stores worldwide. They now follow the browser's language: Turkish in a Turkish browser,
  English everywhere else (`_locales/`).
- **"Back to safety" goes back to the last safe page.** It used to step back in the tab's history, which is the
  blocked address itself: Brave showed its own blocked-page error, and Firefox could open the site from its
  back-forward cache. The extension now remembers the last page each tab showed that was not blocked (session
  storage, cleared when the browser closes, never sent anywhere) and returns there; without one, such as a link
  opened in a new tab, the tab closes.
- "I understand the risk, continue for this session" needs one click again when the site redirects to its `www.` or
  another subdomain. The browser's own allow rule already covered subdomains, but the extension's second check only
  knew the exact host and showed the warning a second time. The session permission now covers the listed name and
  everything under it, the same as the browser's rule.
- Opening the same blocked address again within five seconds showed the browser's bare error page instead of the
  warning: the check that keeps one blocked navigation from warning twice was too wide. It is now one second.
- 0.3.1 was never published; 0.3.2 includes it.

## [0.6.0] – 2026-12-09

### Community
- **Suggested domains no longer wait for a moderator** when they are within limits: a submitter's first 20 a day,
  200 a day in all, at most 3 community names under one registrable domain, nothing from a submitter with a
  submission marked spam, and only names that resolve to public addresses. They join discovery right after the
  names visitors looked up, under its budget and the AI token cap; the scan decides the category and nothing is
  published before it. A `www.` copy, an already listed name and a name that does not resolve are rejected with a
  note; the rest waits for a moderator as before. On 9 December one visitor suggested 104 domains in two hours.
- **The model gives its opinion on category submissions** before the moderator decides: agrees, partly or
  disagrees, with its categories and description of the site's latest page (scanned again first when older than 14
  days). It sees the page, never the submitter's comment. The moderation card can apply the model's categories or
  the submitter's proposal; nothing is applied on its own, and threat reports get no opinion.
- The daily summary shows what the model makes of the waiting submissions and how many suggestions intake accepted.

### Threats
- Certificate-log look-alikes under a registrable name a person already judged harmless (3 decided, none flagged)
  are no longer queued: "teb" matched every subdomain of the Polish school group teb.pl. An active or expired
  threat record under the name lifts it (a withdrawn one does not); shared hosting missing from the public suffix list (temporary.site, mybluehost.me, …) is never
  judged as a whole. `triage-lookalikes --yes` closes the open ones.
- A certificate-log look-alike whose page the model calls parked is watched (re-checked weekly) instead of reviewed,
  however sure the model is; before, it needed 0.90 or a second model from 0.70. Reviewers kept "parked" on all
  400 such pages in two weeks. No threat flag is set automatically; a page that turns into something comes back
  to a person, and an unsure "parked" that a later answer contradicted stays open. `triage-lookalikes --yes`
  settles the open queue.

### Browser extension
- **Cat-Egory Guard 0.3.0 blocks before the page loads.** The list goes to the browser's own blocker
  (`declarativeNetRequest`, one dynamic rule with the list's names; subdomains included, the allow list and
  cat-egory.org excluded), so a listed site gets no request at all, not even for its favicon, and the warning page
  replaces the browser's "blocked" page. 0.2.x hashed each visited name and redirected the tab afterwards, so a fast
  site could start loading. "Proceed anyway" adds a session rule for that site; turning protection off removes the
  rule. Tested in Chromium: direct, subdomain and redirect navigations blocked with zero requests, one count each;
  10,000 names load into the rule in about 25 ms. The new permission makes Chrome ask once when updating.
- `GET /api/v1/feeds/guard.json?format=domains` returns the names instead of SHA-256 prefixes (the default,
  `format=prefixes`, stays for 0.2.x). Same public list; nothing about the browser is sent either way.
- Cat-Egory Guard 0.2.2 is published on all three stores: Chrome Web Store, Firefox Add-ons and Microsoft Edge
  Add-ons (2026-12-05). The README, `extension/README.md` and the site's setup page link to them.

### Operations
- The off-site backup can go to Google Drive (or any rclone remote) instead of a bucket: `RCLONE_REMOTE` in
  `offsite.env` runs the official rclone image (pinned) next to restic for the length of each command.
  `offsite-backup.sh rclone-config` sets up the remote (scope `drive.file`: only its own files), `copy-old` moves
  every snapshot over from the bucket. Still encrypted on this machine first.
- The daily summary shows the numbers behind the CVE watch and the nightly patch, not only when they ran: open
  findings (critical, new) and who can close them (nightly patch, code change, third-party image, no fix yet), and
  how many findings the night closed and how many stayed open. The host scripts leave them in Redis
  (`category:security-summary`).
- Maintenance page: a Cloudflare Worker (`deployment/maintenance-worker/`, deployed by hand with wrangler) shows a
  page with Kostüm asleep instead of Cloudflare's error 1033 when the home server is offline. It is on the site only.
  `api.cat-egory.org` keeps failing with an error, so list tools keep their last list.
- The crawler's VPS tunnel is in Prometheus: `container_metrics.py` reads the last handshake and the bytes inside
  wg-exit (`wg show … latest-handshakes`/`transfer`, never commands that print keys) as `category_wg_exit_*`, the
  Containers dashboard has a "VPS exit tunnel" row, and three warnings watch it (WgExitHandshakeStale, WgExitPeers,
  WgExitTrafficUnusual). Run `make container-metrics` to install the new collector.
- `make up` now tells Prometheus and Alertmanager to reload their bind-mounted files (SIGHUP). Until now a changed
  `alerts.yml` was not loaded until Prometheus restarted, so ThreatListUnchanged (2026-12-04) never ran.
- Monitor watch (`make monitor-watch`): a host timer checks every 5 minutes that Prometheus and Alertmanager run.
  After a power cut on 2026-12-07 Docker left both exited and nothing alerted for 13 hours. On two failed checks in a
  row it runs `docker compose start` for them and sends one Telegram message (one more if the start did not help).

### Classification
- The classification prompt's system message is now the same on every call (prompt version `2026-12-07.1`): the
  per-request marker code moved to the first line of the user message. EVREN can then read the ~3,000-token system
  message from its prompt cache instead of at full price. Cached input tokens are stored (`cached_input_tokens`,
  migration 0020) and count 3 % towards the daily token total, as EVREN counts them.
- `CATEGORY_EVREN_THINKING` sends EVREN's thinking switch (unset: the key's default), and `evaluation compare`
  takes `MODEL:nothink` / `MODEL:think` to measure both ways of asking one model side by side.
  `evren_probe cache` shows whether the prompt cache works; `evren_probe quota` prints the credit header.
- EVREN's "model busy" 429 ("en fazla 1 eşzamanlı istek") no longer loses calls: all workers share request slots
  per model through Redis, learn the limit the gateway states (2 normally, 1 when busy), and a refused call waits
  and asks again with the same Idempotency-Key within its deadline. On 2026-12-06 about 60 calls an hour failed
  this way and the AiInvalidAnswers warning was pending. `CATEGORY_EVREN_MAX_CONCURRENT` (2) is the default limit.
- Illegal-betting mirrors from `ct-mirror-watch` no longer fill the review queue: an `illegal-gambling` answer is
  published from 0.50 confidence (reviewers kept 187 of 187 in a week), and a parked mirror whose name says betting
  is labelled `illegal-gambling` by a rule (origin `rule`, source `cat-egory-mirror-rule`), as the reviewer chose.
  Threat claims, prompt injection and a person's category still go to review. `backend.cli settle-mirrors [--yes]`
  applies it to reviews opened before. The accuracy page's "Registry rule" is now "Rule (registry, betting mirror)".

### Site
- The setup page (`/integrations`) has a "Browser" section with the three stores' official badges, unmodified
  and linked to the listings (`frontend/public/badges/`, sources and rules in `SOURCES.md` there).
- Accuracy page: "Who decided" is now "Who set the main category" and says it counts content categories, not threat
  flags (a reader took the AI's share there for the security list's). The threat-flag panel shows who confirmed the
  active flags: a reviewer, Octryx or the page detector, the only sources in the threat lists, and states that no AI
  model is among them. `GET /api/v1/accuracy` adds `threats.active_domains_by_source`.

### Admin console
- "Keep me signed in" now lasts 30 days instead of 7. Without it a sign-in still ends with the tab (at most 12 hours).
- Moderation: "Change category" accepts a submission with another main category and up to five secondary ones
  (threat reports excepted), for a real site with a wrong proposal. On a new-domain suggestion the chosen category is
  published at once; the scan still runs.
- Monthly infographic: a new card, **Proof on the page** (pages the detector judged and found proof on, campaigns of
  the month's own threats). The AI card now shows what was answered without the AI (Yaş Mama's answers, unchanged
  pages that kept their answer) and keeps failed calls (the daily token limit, timeouts) out of the valid-format
  rate; the local classifier is no longer listed as an AI model. Pages that crash the browser count with the policy
  refusals, not as technical errors. The usage card shows Cat-Egory Guard browsers a day, and the post text names
  the savings, the campaigns and Guard.

### Feeds
- `guard.json` (as `guard-<profile>.json`, `custom` for a category set) and `custom.{fmt}` downloads are counted like
  the other lists: daily totals and a distinct-caller sketch, never who asked. Until now the extension's syncs and
  the list builder's lists were not counted at all.

### Dependencies
- filelock 4.4.1 (Dependabot advisories for 4.3.x), Next.js and nine Python packages to their latest minor and
  patch releases.

## [0.5.0] – 2026-12-04

### Browser extension
- **Cat-Egory Guard** (`extension/`, Manifest V3, 0.2.2) for Chrome, Edge, Brave and Firefox. Once an hour it
  downloads `guard.json` (below, `ETag`/304); every top-level navigation's hostname and its parent names are hashed in
  the browser (SHA-256, first 16 hex characters) and compared with that list, so no visited URL or hostname leaves
  the device. A hit opens a local warning page (back, the domain's Cat-Egory record, or proceed for this browser
  session). Options page: profile (security, family, business, or any Cat-Egory list URL from the custom list
  builder, turned into its `guard.json` form), a personal allow list (covers subdomains); the popup shows today's and
  total blocks, the number of prefixes and the last sync, and pauses protection. `extension/package.sh` builds the
  store ZIPs (`dist/`, ignored; the Firefox build uses background scripts and declares no data collection). Live on
  Microsoft Edge Add-ons since 2026-12-02; Chrome Web Store and Firefox Add-ons are reviewing it.
- Guard 0.2.1: saved settings now survive service-worker restarts. When the browser stopped the idle worker,
  the hourly sync woke a fresh one and ran with the defaults, so a family, business or custom profile was replaced by
  the security list (1,123 prefixes instead of 4,524), and until the next restart that worker also ignored a paused
  state and the allow list. Every listener now waits for the stored settings first, and a list that does not match
  the saved profile is fetched again on the next wake, which repairs installs the bug already hit.
- Guard 0.2.2: HTTP redirects no longer slip past the check. Only the first URL of a navigation was checked, so a
  shortener or open redirect that led to a listed domain opened it; the committed URL is now checked too (a host
  already checked for that navigation is skipped, so a block is counted once). The warning page is no longer a web
  accessible resource, so sites cannot detect the extension or frame its "proceed" button. Smaller: "proceed" only
  opens http/https URLs; allow-list entries pasted as URLs (`https://ornek.com/yol`) or with a port are reduced to
  the hostname; the custom profile with an empty URL shows an error instead of silently using the security list.

### Feeds
- `GET /api/v1/feeds/guard.json`: the extension's index, the sorted 16-hex SHA-256 prefixes of a list's domains with
  `version`, `profile`, `license` and `count`. `?profile=security` (default; the confirmed own threats, CC0 1.0),
  `family` or `business` (the router profiles' categories, CC BY 4.0), or `?cats=a,b&security=true|false` for a
  custom set. `ETag`/304, `Cache-Control: max-age=900`, `HEAD` supported.
- `GET /api/v1/feeds/custom.{txt,hosts,rpz,adblock}?cats=&security=`: one list built on request from up to 25
  content or risk categories, with or without all confirmed threats. Content categories follow the published-list
  rules (no flagged domains); unknown ids and an empty selection answer 422.
- `/feeds`: a custom list builder with presets (family, business, security only) that writes the list URL for a
  router, a DNS filter or the extension.

### Threats
- **Campaigns:** confirmed own threats of the last 1–90 days that share a page text fingerprint, an origin IP (big
  CDN and PaaS ranges left out) or dedicated name servers (mass-market DNS hosts left out) are grouped
  (`threats/campaigns.py`). Admin threat page tab "Kampanyalar", `GET /api/v1/admin/threats/campaigns?days=&min_size=`
  (`reviews:write`).
- Review cards list up to eight confirmed threats on the same infrastructure or template as the reviewed page
  (`related_threats`). A hint for the reviewer only: nothing is flagged because of it.
- Threat lists that stop changing are noticed. Phishing.Database has not updated its GitHub lists since 2026-10-02
  (its site is down), yet our daily sync kept succeeding, so for two months it re-read a frozen copy and the
  Türkiye-related candidates quietly ran out. Each sync of a candidate list now records a digest of the whole list
  and when its content last changed (`changed_at` in the `source.sync` audit row); Prometheus exposes
  `category_threat_list_unchanged_seconds{source}` and the `ThreatListUnchanged` warning fires after 7 days.
- The crawler's Chromium caps each page's JavaScript heap at 512 MB (`--js-flags=--max-old-space-size`). A page that
  ate memory (renderers of ~1.9 GB) filled the crawler's 2 GB limit and the kernel killed Chromium processes, those of
  the other scan running beside it too (15 OOM kills by 2026-12-03). Such a page now crashes on its own and the scan
  ends as `page_crashed`, which is not retried: the same page would crash again.
- Worldwide candidates come only from hosts a list first named within `CATEGORY_THREAT_FEED_GLOBAL_MAX_AGE_HOURS`
  (72; 0 = any age). At 24 an hour the picker used up OpenPhish's daily new names and fell back to the frozen
  Phishing.Database copy, whose pages are mostly gone.

### Classification
- AI provider `openai`: any OpenAI-compatible chat-completions API, so OpenAI or a local model behind Ollama, vLLM,
  LM Studio or llama.cpp (`CATEGORY_OPENAI_*` in `.env.example`; Ollama in Docker in OPERATIONS.md "AI provider").
  It drops a reasoning model's `<think>` block before reading the JSON, switches to `max_completion_tokens` when a
  newer OpenAI model asks for it, retries 429/5xx (honouring `Retry-After`), and supports a second-opinion model.
  Until now Cat-Egory could only classify with EVREN, so it could not be self-hosted outside Türkiye.
- **Yaş Mama Faz 3, the tiered cascade** (off by default, `CATEGORY_LOCAL_CASCADE`): for ordinary categories whose
  held-out precision at the ALONE threshold has passed the gate, a confident local answer is published without
  calling EVREN; everything else, and a fixed sample of the rest, still goes to EVREN. Settings and rules:
  documentation/OPERATIONS.md. The admin Yaş Mama tab shows whether it is on, the categories that passed and the
  EVREN calls saved.
- The cascade as first committed could never answer: every page raised inside it (the prompt-injection check got
  the whole input instead of its texts, the watch-source check imported a model that does not exist, and the answer
  lacked its `domain`) and quietly fell back to EVREN. Fixed and covered by an end-to-end test.
- The cascade does not learn from or grade itself: its published answers are no training labels (unless a person
  decides the domain later), and the live agreement leaves out its own guesses, which would always agree.

### Site
- Threat Radar: Kostüm sits beside a little radar screen, watching a fly that loops round it and swatting at it,
  always a moment too late (`CatHunt`). Decorative, hidden from assistive technology, still without motion.
- Buttons keep readable text on hover across the site (light and dark), including the language switch and sub-tabs.
- Home page, daily scanning table: a "Categorized" column, the sites that got their first category that day
  (`daily_categorized` in `GET /api/v1/stats`, Türkiye time).
- Home page, daily scanning chart: newly categorised domains as a second (blue) line beside successful scans, with
  a legend (the dashed ends are today, still running), each line's busiest day and today's values beside the dots.
- Header: a "GitHub" link to the repository with the GitHub mark (icon only on mid-size screens, in the menu
  on phones). It does not ask for stars, and shows no star count, so visitors' browsers never contact GitHub.
- Dark theme: the language switch's unselected language was dark on dark (a site-wide button rule overrode it).
- Phones: the header (with the menu button) now stays at the top while scrolling, as it does on wider screens.
- The site's own domain page (`/domain/cat-egory.org`, or the operator's own domain) has an easter egg: Kostüm
  chases the mouse along the bottom of the window, a laser pointer's red dot leads him back, he peeks in from the
  right edge now and then and the radar page's fly loops over the top (`CatPlayground`). A fixed layer under the
  header that never takes a click; hidden from assistive technology, without motion and in print.

### Fixes
- Lazer Pointer `page_proven_v5`: the ClickFix rule no longer flags pages that only talk about ClickFix. An article
  with "Win + R", "Ctrl + V" and "powershell" in its text was judged `clickfix_malware`; now one of the page's own
  `<script>` blocks must write to the clipboard and carry the shell command itself (a code sample in `<pre>` or a
  copy button for other text does not count). The rule id stays `page_proven_v5`, so the gate's count is kept.
- Lazer Pointer: a script now ends at `</script` followed by anything up to `>` (`</script foo>`, as browsers read
  it). Stopping only at `</script>` let the ClickFix check read on into the page's text, so a code sample after a
  harmless copy button could look like a payload (CodeQL `py/bad-tag-filter`).
- Admin review queue: the page took 45-80 s to load since related threats were added to the cards (it read every
  recent own threat and its full scan row again for each of the 20 cards). The threats' pivots are now read once per
  page (`RelatedIndex`, only the fingerprint, address and nameserver columns) and each card is looked up in them.
- Admin review queue (quick mode): the next 50 cards are fetched in the background when 15 are left and added
  to the end, so a long session no longer needs a page reload after every 50. Skipped cards come back on the next
  full load.
- Hosts seen through Microsoft Defender for Cloud Apps' rewriting proxy (`ziraatbank.com.tr.mcas.ms`, also
  `admin-mcas`, `-gov` and `-df` variants) are no longer catalogued: they are other sites' pages under Microsoft's
  name, and the certificate watch kept queuing them as look-alikes of the banks they carried. Intake refuses them
  (`proxy_copy`), the certificate watch skips them, and migration 0019 hides the ones already catalogued, cancels
  their queued scans and closes their open reviews. The proxies' own domains (`mcas.ms`, ...) stay ordinary domains.

### Admin console
- **Overview** (`/admin`): pending category and threat reviews, moderation, USOM queue, abuse report drafts, today's
  decisions and scan states in one place (`GET /api/v1/admin/overview`, any admin or moderator scope). The navigation
  is grouped and shows live counts next to the queues; the key bar has a sign-out button.
- Quick review: click the screenshot for a full-size view (Escape closes it), and a risk box with a
  "phishing + look-alike" preset and a clear button, open by default for threat and look-alike cases.
- Quick review: secondary categories. The model's secondaries show as removable chips and `E` adds more (up to 5);
  approve and set both save what the card shows. Before, setting a category always cleared the secondaries.
- Quick review: **undo** (`U`, or the Undo button next to the last decision's message), up to the last 10 decisions
  in a row. `POST /api/v1/admin/reviews/{id}/undo` puts back the categories, threat flags (added, re-flagged or
  withdrawn), status and verified evidence the decision changed and opens the task again; it is refused when the
  domain changed since, for another person's decision, after 24 hours, and for decisions made before this release.
- Yaş Mama's daily chart: the "new model" labels sit in their own strip above the plot, one row per crowded
  group, so labels of models a day apart no longer overlap each other or the lines.

### EVREN daily token limit
- Since 2026-12-01 EVREN refuses every request once the account's daily tokens (about 10M, all keys together)
  are used up, until 00:00 UTC. Cat-Egory now pauses all EVREN calls until then instead of asking again: a
  classification records one `quota` error and does not spend its retries, discovery waits, and at 00:15 UTC the
  scans held back in the last 7 days are classified from their stored pages (also `backend.cli requeue-quota`).
  Before, each refused page was asked four times in 30 minutes and then left without a category until its next
  scan; about 2,000 domains were held back like this on 1–2 December and are queued by the first run.
- `CATEGORY_AI_DAILY_TOKEN_CAP` counts EVREN's day (`CATEGORY_EVREN_QUOTA_RESET_UTC_HOUR`, 00:00 UTC) instead of
  the Türkiye calendar day, so it lines up with the limit it protects; so does `category_ai_tokens_today`. New
  metric `category_ai_quota_paused_seconds`.

- Fewer EVREN calls for answers that publish nothing. In the week to 2026-12-04 a domain the model was unsure about
  (confidence below 0.50) was asked again every day about the same page, and a parked look-alike under watch every
  week: about a fifth of all tokens. A scheduled re-scan that finds the same page (text fingerprint, title, final
  host) no longer asks: an unsure page waits twice the answer's age (3 to 30 days), a parked look-alike keeps its
  weekly check without the call, and any change to the page asks at once. When the page did change, unsure answers
  in a row now wait 1, 3, 7, then 30 days instead of 1 day each time.
- The Yaş Mama cascade may also answer `illegal-gambling`, `adult-content` and `piracy`
  (`CATEGORY_LOCAL_CASCADE_SENSITIVE`), which together took about a fifth of EVREN's tokens, under a stricter gate
  than ordinary categories: held-out precision of at least 0.99 on 100 or more guesses at confidence 0.97, the
  same 0.97 for each answer, 10 % of such pages still sent to EVREN, and an `illegal-gambling` guess goes to EVREN
  when the name holds a licensed betting or lottery brand or the guess leans at all towards legal `gambling`.
  Shadow guesses at 0.97 or more agreed with EVREN on 373 of 374 illegal-gambling pages. Numbered mirrors from
  `ct-mirror-watch` may now be answered by the cascade, but only as `illegal-gambling`, `piracy` or
  `parked-domains`. Models trained before this release carry no 0.97 figures, so the sensitive categories start
  with the next training.

### Deployment
- `CATEGORY_TRUSTED_PROXIES` for the public API can now be set from `.env`, so a reverse proxy placed between
  cloudflared and the API (with a fixed address on the tunnel network) can pass on the visitor's IP. Unset, it stays
  the tunnel's address only; a value replaces that default rather than adding to it.
- Per-container metrics: a Grafana "Containers" dashboard (every project's containers: state, health, restarts,
  uptime, CPU and memory against their limits, OOM kills) and six warnings for Cat-egory's own containers (restart
  loop, unhealthy, not running, OOM kill, memory near its limit, metrics stale). `deployment/scripts/container_metrics.py`
  runs on the host as a root service (`make container-metrics`), reads `docker inspect` and each container's cgroup
  every 30 seconds and writes node-exporter's textfile directory; no container gets the Docker socket, and the service
  has no network or capabilities.
- certstream: Prometheus now reads its per-log certificate counts (job `certstream`, over the internal `ct`
  network). The relay was found to download ~570 GB/day (~52 Mbit/s, almost all of the host's inbound traffic;
  the documented 15 Mbit/s was wrong): that is the real CT volume, ~4,100 certificates/s at 1.6 KB each. Sectigo's
  logs are now left out (every browser-trusted certificate is also in another operator's log): ~35 Mbit/s,
  about 185 GB/day less.
- Crawler exit through a VPS (`deployment/vps-exit/`, off until set up): egress-proxy moves into a `wg-exit`
  container whose only way out is a WireGuard tunnel (with a preshared key) to a rented VPS, behind an nftables kill
  switch, with DNS through the tunnel; the VPS forwards only tcp 80/443 to public addresses. `make wg-exit-selftest`
  tests it end to end in network namespaces; `make wg-exit-vps VPS=…` sets up the VPS over SSH; `make wg-exit-check`
  shows the address the crawler leaves from.
- Images: Grafana 13.2.7, Alertmanager 0.35.1 and SeaweedFS 4.56 (the CVE watch's open HIGH findings: Go standard
  library, x/net, OpenSSL, BusyBox); Redis 8.6.8-alpine is the same tag rebuilt on newer Alpine packages, so pull it.
  Prometheus 3.16.0 keeps an x/net finding until 3.16.1 or 3.17.0 (only the 3.13 LTS line has the fix so far).
- Settings that never reached the containers: the Yaş Mama cascade switch and its four thresholds,
  `CATEGORY_LOCAL_CLASS_BALANCE` and `CATEGORY_EVREN_QUOTA_RESET_UTC_HOUR` were documented in `.env.example` but not
  passed by compose (each service gets only the variables it names), so setting them changed nothing. They are passed
  now, and a test fails when `.env.example` names a setting compose does not.
- Backups: with the backup-disk copy configured, the system disk keeps the newest 3 sets instead of 14 (the copy
  keeps 14). Each set is a full dump plus the whole object store, ~7 GB; the 14 local ones had taken ~100 GB and
  were filling the system disk by ~6 GB a day.

## [0.4.1] – 2026-11-29

### Fixes
- `/api/v1/radar`: accept `?days=7|30|90` query strings cleanly (Pydantic v2 `Literal[7, 30, 90]` rejected string query
  values with HTTP 422), and accept `HEAD` requests on `/api/v1/feeds/threats.rss` and `/api/v1/feeds/misp/*`.
- Lazer Pointer `page_proven_v5`: ignore brand matches sitting only inside a public suffix (`*.github.io`), exclude
  cloud/CDN asset hosts (`amazonaws.com`, `googleusercontent.com`, ...) from logo-hotlink brand claims, and rename
  ambiguous watchlist entries (`Getir` -> `GetirYemek`, `Param` -> `ParamKart`, `Passo` -> `Passolig`, `Phantom` ->
  `Phantom Wallet`) so common words do not interfere with body-text brand detection.

## [0.4.0] – 2026-11-29

### Threat Radar & SOC feeds
- Public **Threat Radar** page (`/radar` and `GET /api/v1/radar?days=7|30|90`): live public view of Cat-Egory's own
  confirmed domain threats (CC0 1.0), daily trend chart, most impersonated brands, abused suffixes, `.tr` content
  categories and defanged recent threats (private imports, non-redistributable feeds, URL threats and withdrawn
  flags are excluded).
- **RSS 2.0** confirmed-threat feed (`GET /api/v1/feeds/threats.rss`, filterable by `?type=` and `?brand=`, defanged
  titles, internal `/domain/...` links, `ETag`/304).
- **MISP** threat feed (`GET /api/v1/feeds/misp/manifest.json` and `/api/v1/feeds/misp/{event_uuid}.json`, daily
  events over the last 30 days, deterministic UUIDv5 IDs, `tlp:clear`, `CC0-1.0`, `to_ids`, `ETag`/304).

### Company DNS & enterprise firewall guides
- Multi-arch `cat-egory-dns` container image (`linux/amd64`, `linux/arm64`) built in CI and published to
  `ghcr.io/l4zyk0ala/cat-egory-dns` on version tags with build provenance attestation; `dns/README.md` and `/business`
  updated to pull the pre-built image.
- Enterprise integration guides on `/business` for FortiGate External Connectors, Palo Alto Networks PAN-OS EDL,
  Sophos Firewall, MikroTik RouterOS DNS Adlist, Squid Proxy, and MISP/RSS SOC feeds.

### Lazer Pointer & Certificate Transparency
- **Numbered mirror watcher (`ct-mirror-watch`):** watches CT logs for newly-issued numbered mirrors of known
  `illegal-gambling` and `piracy` domains (`brand741.com` -> `brand742.com`) using an anti-false-positive stem index,
  a separate Redis hourly cap (`CATEGORY_CT_MIRROR_MAX_PER_HOUR`, `CATEGORY_MIRROR_WATCH_ENABLED`) and routine scan
  priority so phishing fast-lane capacity is untouched.
- **Lazer Pointer `page_proven_v5`:** closes redirect blind spots via `final_host` (spares redirects to official,
  popular or protected hosts; catches redirects to brand look-alike hosts), adds `<label>` fallback for obfuscated
  inputs, Turkish banking fields, crypto seed-phrase phishing, cargo/HGS/tax fee scams (`fee_scam`), direct
  Telegram/Discord credential exfiltration proof, ClickFix fake-CAPTCHA malware (`clickfix_malware`), Open Graph /
  official logo hotlink brand claims, and per-session `popular()` caching.
- Expanded Turkish (`integrations/ct_watchlist.yaml`) and worldwide (`integrations/global_brands.yaml`) watchlists;
  `threats/guard.py` now also protects official domains of worldwide watched brands.

### Classification & Yaş Mama
- **Yaş Mama v2:** field-prefixed word 1-2-grams (title boosted), opening-body character 3-5-grams for Turkish
  agglutinative forms, signed hashing (`alternate_sign=True`) with signed sublinear TF-IDF, structural features
  (`path`, `og:type`, `og:site_name`, `language`, `word_count`, `link_count`; migration `0018`), stratified/human-first
  training selection, `confidence_auto_approve_ordinary` (0.80) threshold alignment, and internal-split **Temperature
  Scaling** with held-out `ECE` and per-category `>= 0.8` precision reporting (backwards-compatible with `v1` archives).
- Discovery reaches thin categories first: half of each batch goes to names that hint at a category with fewer than
  150 domains (VPN, proxy, remote access, auctions, online radio, real estate, alcohol, tobacco, weapons ...), the
  thinnest first, one name each in turn (`CATEGORY_DISCOVERY_THIN_SHARE`, `CATEGORY_DISCOVERY_THIN_TARGET`). It
  replaces the quarter for restricted-content names, whose adult and illegal-gambling lists have filled up.

### Security, reliability & performance fixes
- Hardened prompt-injection detection against Unicode/zero-width/combining-character bypasses (`ai_providers/prompting.py`).
- Tightened second-opinion and low-confidence review policy so suspicious/risk/injection claims are never auto-published
  and disagreement/missing confidence stays in human review (`classification/confidence.py`, `classification/engine.py`).
- Fixed `ThreatWarning` underscore/hyphen risk key mismatch on `/domain/[domain]`, publishable/threat filters in
  infographic stats, deactivated-domain checks on community reports, and `S3Store.get()` error handling.
- Added DB indexes (`scan_jobs.finished_at`, `ai_predictions.created_at`) and `feed_releases.content_sha256`
  (migration `0017`), old feed retention purge (`purge_old_feeds`), `/changes` query optimization + alias support,
  Redis `/api/v1/stats` caching, `/sitemap.xml` caching + active threat coverage, and dynamic `APP_VERSION`.

### Operations
- `make rebuild` pulls the base images and builds ours without the cache, so OS package fixes the CVE watch reports
  arrive even when the image tag has not moved (`SERVICES=postgres` for one); `cve_watch.py` and `container-guard`
  hygiene updated accordingly.

### Admin console
- The threat detector's tab and page are called **Lazer Pointer** (Laser Pointer in English). Only the name changed:
  rule ids, settings and the public site's wording stay as they were; updated for `page_proven_v5` signals.

## [0.3.0] – 2026-11-26

### Security and operations
- Daily CVE watch: Trivy scans every image the stack runs (ours and third-party ones) and sends only new
  CRITICAL findings, and HIGH ones with a fix, to the alert Telegram chat (`make cve-timer`, `make cve-check`).
- Feed downloads answer `HEAD` (headers only, not counted as a download).
- The backend and crawler images run on Debian 13 (`python:3.12.16-slim-trixie`); Debian 12 had no fixes left
  for several zlib, SQLite, GLib and libxml2 findings.
- Third-party images updated for known vulnerabilities: PostgreSQL 18.7, SeaweedFS 4.55, cloudflared 2026.11.2,
  node-exporter 1.13.1, Alertmanager 0.35.0 and Grafana 13.2.6.
- PostgreSQL, certstream-server-go and process-exporter are built here (`deployment/docker/`): Alpine's newest
  packages and a gosu built with a current Go for PostgreSQL; the other two from source with Go 1.27 and patched
  modules, on scratch. certstream now reads `deployment/certstream/config.yaml`: the published image read its own
  default config, so the whitelist and the buffer sizes were never applied.
- The backend and crawler images install Debian's security updates at build time instead of waiting for the next
  python image rebuild (libzstd1 CVE-2026-124851).
- The CVE watch's accept list can name images (`CVE-2026-6653 crawler`), so accepting a finding in one image
  no longer hides the same CVE everywhere else.
- `make up` takes the public site and API off the `edge` network whenever the tunnel is on
  (`docker-compose.public.yml` was never applied by it): no route from them to the home network or the internet;
  `:3010` and `:8110` no longer answer on the LAN. `restore.sh` restarts the same containers instead of recreating
  them.
- Container guard (`make container-guard`): iptables rules that keep containers away from the host's own ports,
  the home network and other projects' published ports (DNS and node-exporter stay open); audit mode first.

### Measurement
- Threat detector `page_proven_v4`: no brand claim from a brand string inside another word, from a social
  platform a page only mentions, or for Vodafone TR, QNB and DenizBank on a foreign group company's own pages; a
  brand only in a subdomain needs a threat list or a new certificate too. On v3's pages: 40 right and 1 wrong flag
  (97.6 %) against 46 and 9 (83.6 %); v3's nine wrong flags were all a brand the page did not claim.
- Model comparison on person-checked sites: `--set verified:N` and `--set hard:N` (where a person changed the AI's
  main category), drawn reproducibly from `--seed`. A model that hits a rate limit sits out the rest of the run
  instead of stopping it.
- `python -m threats.clef_eval`: EVREN's decision model `clef` on phishing and licensed/unlicensed sites, one call
  per page with the domain, text and screenshot. Each domain sits in one group only, so verified illegal-betting
  and piracy sites no longer count as legitimate controls.

### Site
- Monthly infographic: monthly and cumulative counts kept apart ("first month" when they coincide), every threat
  type counted, crawler chart axes, an interval for hard cases; titled "Aylık İnternet Raporu".
- Privacy notice: off-site encrypted backups (Cloudflare R2, up to 12 months). Localised titles for the privacy
  and suggestion pages; the home page states the current publish thresholds. It also states that, according to
  EVREN's provider, scanned page content is not used to train models.
- Router and DNS setup: the Unbound example keeps a `zonefile`, so a restart while the API is unreachable no
  longer switches the blocking off (found in the new DNS lab, `dns/lab`).
- Reporting a domain: "The security warning is wrong (the site is safe)" is its own report type, first on a flagged
  site; it used to hide inside "A category is wrong" behind the content category, so a false-alarm report named
  the main category instead. The moderation card says which category was reported as wrong and explains, in
  Turkish too, why such a report cannot be accepted when that is the main category.
- Look kept, details cleaned up: labels and table headings in sentence case instead of spaced capitals; one date
  format everywhere on the public site ("24 Kas 2026, 10:15", Türkiye time); on phones the menu and the language
  switch sit behind one menu button.
- Home page: daily scans as a red line chart (today's unfinished day dashed, with a hollow dot), the numbers in a
  "Show the table" section below it; the threats table shows its "Single pages" column only when one is flagged.
- Domain page: the source of the main category in words ("Confirmed by a reviewer · 15 Kas 2026") instead of a
  data-source slug; a confirmed threat warning has a full red frame, an icon and "Dangerous: <type>", and says who
  confirmed it and since when.

### Company DNS (`dns/`)
- `cat-egory-dns-update`: a POSIX shell updater for DNS servers. It checks the SHA-256 ETag, every line's shape,
  the `Entries:` count and a shrink limit before installing, reloads the server, and puts the previous list back
  when anything fails, so an unreachable or broken feed never empties the filter.
- `dns/lab`: BIND 9, Unbound and PowerDNS Recursor against a feed that fails on demand, plus the live API
  (`sudo ./dns/lab/run.sh`).
- Cat-egory DNS image (`dns/image`): Unbound with DNSSEC validation and the updater in a loop, for networks whose
  own DNS server cannot load RPZ (Windows Server DNS forwards to it). Non-root; logs no queries unless
  `LOG_BLOCKED=yes`.
- `profile-business`: all threats plus adult content, gambling (licensed and illegal), drugs, violence, weapons,
  hate, piracy and proxies, for company networks. The same categories as the family profile today, as its own
  list so the two can part later. CC BY 4.0 like the family profile.
- "For Companies" page (`/business`): the updater, a local allow list, and setup for BIND 9, Unbound, PowerDNS
  Recursor 5 and Windows Server DNS (forwarding to the Cat-egory DNS image); linked from the footer, the router
  setup page and the sitemap. The feeds page lists the new profile.

### Project
- Releases: `deployment/scripts/release.py X.Y.Z` raises the version in every file and closes this section; a
  pushed `vX.Y.Z` tag publishes the GitHub release from it (`.github/workflows/release.yml`). CONTRIBUTING.md says
  which number goes up for which change.

## [0.2.0] – 2026-11-20

### Classification
- Taxonomy 3.0.0: *piracy* is kept apart from licensed *streaming media* (60 content and 8 security-risk
  categories).
- Answers publish from 0.80 confidence outside sensitive categories (0.90 inside them), after a calibration
  against people's decisions (`backend.cli calibration`: ECE, Brier score, confidence bands).
- EVREN's guard model (`qwen3-guard-4b`) measured on known pages (`python -m threats.guard_eval`); it is used
  only to find adult content the AI did not name, and every hit opens a review.
- Discovery takes Türkiye's most visited sites first (CrUX); Yaş Mama weighs small categories up.

### Threats
- Outside phishing lists become candidates; only what the reported page itself proves is flagged. Page-proof
  detector v3 and one-page scans; candidates from Turkish and worldwide brands.
- Confirmed threat pages warn the visitor first.
- Confirmed threats can be reported to USOM in batches of at most 100 domains per mail.
- "Reject" never records a threat (API and review panel).

### Site and admin console
- Monthly infographic for social media: seven cards (cover, from discovery to verification, .tr categories,
  threats, AI quality, crawling capacity, block lists and API), each with a footnote on its source.
- Search engines: a title and description per domain and category, `robots.txt` and `sitemap.xml`.
- Admin sign-in can require a second factor (TOTP, with backup codes): `CATEGORY_ADMIN_MFA_REQUIRED=true`,
  `backend.cli mfa-enroll`.
- `backend.cli list-keys` shows expired keys and `--active`; `revoke-sessions` signs every browser out.

### Security and operations
- Content-Security-Policy with a per-request nonce; no `'unsafe-inline'` scripts.
- The crawler has its own Redis user and object-store key with only the rights it needs.
- Python packages are pinned (`requirements/constraints.txt`); CI builds the three images and scans them with
  Trivy (pinned by commit). The frontend image runs on Node 22 / Alpine 3.24 without package managers.
- Encrypted off-site backups with restic (`deployment/scripts/offsite-backup.sh`), with their own alert.
- Host monitoring (Grafana "Server" dashboard) and Docker housekeeping when the system disk passes 80 %.

## [0.1.0] – 2026-11-16

First public release: sandboxed crawler behind an egress proxy, AI classification through EVREN with a
confidence policy, second opinion and human review, REST API, web UI and block lists (TXT, hosts, CSV, JSON,
DNS RPZ), community reports and moderation, Docker Compose deployment with Prometheus, Grafana and backups, and
the shadow-mode local classifier Yaş Mama.

[Unreleased]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/L4zyK0ala/Cat-Egory/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/L4zyK0ala/Cat-Egory/releases/tag/v0.1.0
