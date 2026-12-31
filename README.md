<p align="center">
  <img src="frontend/public/logo.svg" width="104" alt="Cat-Egory logo: a grey cat">
</p>

<h1 align="center">Cat-Egory</h1>

<p align="center">
  <b>Every website, curiously categorized.</b><br>
  An open, AI-assisted database of website categories and security threats,<br>
  checked by its maintainer and published as an API and free DNS block lists.
</p>

<p align="center">
  <a href="https://github.com/L4zyK0ala/Cat-Egory/actions/workflows/ci.yml"><img src="https://github.com/L4zyK0ala/Cat-Egory/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-Apache--2.0-C8352B.svg" alt="Code: Apache-2.0"></a>
  <a href="DATA_LICENSE.md"><img src="https://img.shields.io/badge/data-CC%20BY%204.0-2A1E1A.svg" alt="Data: CC BY 4.0"></a>
  <a href="documentation/TAXONOMY.md"><img src="https://img.shields.io/badge/taxonomy-3.0.0-5C4A42.svg" alt="Taxonomy 3.0.0"></a>
  <img src="https://img.shields.io/badge/status-alpha-9A5B00.svg" alt="Status: alpha">
</p>

<p align="center">
  <a href="https://cat-egory.org"><b>Website</b></a> ·
  <a href="https://cat-egory.org/setup"><b>Setup</b></a> ·
  <a href="https://cat-egory.org/feeds"><b>Block lists</b></a> ·
  <a href="https://cat-egory.org/radar"><b>Threat Radar</b></a> ·
  <a href="https://api.cat-egory.org/api/docs"><b>API docs</b></a> ·
  <a href="https://cat-egory.org/accuracy"><b>Accuracy</b></a> ·
  <a href="#türkçe-özet"><b>Türkçe</b></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="documentation/images/screenshot-home-dark.png">
    <img src="documentation/images/screenshot-home-light.png" width="860" alt="The Cat-Egory home page: a search box, a cat with a magnifying glass, and the categories as pages on a shelf">
  </picture>
</p>

---

Commercial web-categorisation databases are closed and paid. Cat-Egory is an open alternative: anyone can look up,
download, check and correct its data, and every label says where it came from.

|  |  |  |
|---|---|---|
| **Open data**<br>Categories under CC BY 4.0, the threat list under CC0. | **AI first, Ahmet where it matters**<br>The AI sets most main categories. Disputed answers, look-alikes and threats go to Ahmet, who runs the project. | **Every label has a source**<br>AI, Ahmet, community or rule, recorded with its history. |

> **Status: alpha.** The public instance runs at [cat-egory.org](https://cat-egory.org) on one machine, with real
> crawling and real AI classification. On 31 December 2026 it knew about 110,000 domains, 58,500 of them
> categorised and 13,900 of those verified. Expect breaking changes.

## Block lists

Add one of these to Pi-hole, AdGuard Home or any tool that reads a hosts file. The [setup page](https://cat-egory.org/setup)
has the steps for your device, and [a table](https://cat-egory.org/feeds) compares the four:

| Profile | What it blocks | Licence | Hosts file |
|---|---|---|---|
| `security` | Every confirmed threat: phishing, scam, malware, look-alike domains and the other security categories | CC0 1.0 | `https://api.cat-egory.org/api/v1/feeds/profile-security.hosts` |
| `dns` | Ads and trackers that Turkish sites load, plus `security` | CC0 1.0 | `https://api.cat-egory.org/api/v1/feeds/profile-dns.hosts` |
| `family` | `security` plus adult content, gambling (licensed and illegal), drugs, violence, weapons, hate and proxies | CC BY 4.0 | `https://api.cat-egory.org/api/v1/feeds/profile-family.hosts` |
| `business` | `family` plus piracy | CC BY 4.0 | `https://api.cat-egory.org/api/v1/feeds/profile-business.hosts` |

Only Ahmet, Octryx page proof or the page-proof detector can put a domain on the threat part of these lists.
No AI model can. The content categories in `family` and `business` are mostly set by the AI; the
[accuracy page](https://cat-egory.org/accuracy) shows how often Ahmet's random checks agree with it. The lists are rebuilt every
hour and also come as `.txt`, `.adblock` and `.rpz` ([all lists](https://cat-egory.org/feeds)).

The ad and tracker names in `dns` (also on their own: `tr-ads` and `tr-trackers`) are mostly decided by an AI model,
but only when it is at least 90% sure and Turkish sites opened with the name blocked did not break. A tracker whose
name is also a site people visit is blocked only on the hosts that sites load from it. A second
model has to agree that visitors lose nothing, and every entry is tested again each month and comes off by itself when it
fails. Ahmet does not check the entries one by one. [Every entry](https://cat-egory.org/feeds/adtech) shows its evidence.

## Contents

[Block lists](#block-lists) · [How it works](#how-it-works) · [Features](#features) · [Use the data](#use-the-data) ·
[Screenshots](#screenshots) · [Run it yourself](#run-it-yourself) · [Development](#development) ·
[Documentation](#documentation) · [Licences](#licences) · [Türkçe özet](#türkçe-özet)

## How it works

```mermaid
flowchart TD
    IN["Domains<br/>admin · import · community<br/>popularity lists · CT watch · threat-list candidates"] --> Q[Scan queue]
    Q --> BR["Sandboxed Chromium<br/>behind an SSRF-safe proxy"]
    BR --> PG["Page text · HTML<br/>screenshot"]
    PG --> YM{"Yaş Mama<br/>local model"}
    YM -- "proven category<br/>confidence ≥ 0.90" --> PUB[("Open database")]
    YM -- "otherwise" --> AI{"AI classification<br/>EVREN + validation"}
    AI -- "confidence ≥ 0.80<br/>(≥ 0.90 sensitive)" --> PUB
    AI -- "0.70 up to that" --> SM{"Second model<br/>agrees?"}
    SM -- yes --> PUB
    SM -- no --> HR["Human review"]
    AI -- "below 0.70 · injection<br/>threat claim" --> HR
    HR --> PUB
    PG --> DT{"Page-proof<br/>detector"}
    DT -- "proven" --> PUB
    PUB --> OUT["REST API · web UI<br/>block lists · change feed"]
```

- **Taxonomy 3.0.0:** 60 content categories and 8 security-risk categories, versioned and never renumbered.
  Licensed and unlicensed sites are kept apart where filters need it: *gambling* and *illegal gambling*,
  *streaming media* and *piracy* ([TAXONOMY.md](documentation/TAXONOMY.md)).
- **Trust rules:** the AI never overrides a person. A threat flag comes only from a reviewer, the sister project
  Octryx when it proved an imitation on the page, or our page-proof detector, which only acts once people's
  decisions have measured it. Outside threat lists only suggest candidates. A model's threat claim never flags a site;
  it only opens a review. Pages that try to instruct the model ("ignore previous instructions…") always go to a person
  ([THREATS.md](documentation/THREATS.md)).
- **Provenance:** every label records who or what set it. Third-party data keeps its own licence and is never
  relicensed; screenshots and HTML of other people's sites are never published.
- **A safe crawler:** Chromium runs with its own sandbox in a container without capabilities, on a network whose
  only way out is an egress proxy that refuses private, loopback and metadata addresses at connect time. The proxy
  itself leaves through a WireGuard tunnel to a separate exit server with a kill switch, so the sites it visits never
  see the host's own connection, and each page's JavaScript heap is capped so a hostile page crashes alone.

## Features

**Classification**

- AI classification with [EVREN](https://evren.ssyz.org.tr/), a confidence policy, a second opinion and human
  review; accuracy measured against people on a [public page](https://cat-egory.org/accuracy) (95 % interval).
  Answers publish from 0.80 confidence, 0.90 in sensitive ones (adult, gambling, piracy, banking, government…).
  Between 0.70 and those thresholds an answer publishes only when a second model agrees; otherwise a person decides.
  The thresholds come from a calibration against people's decisions. Where people have always confirmed one kind of
  answer, a measured rule closes those reviews ([OPERATIONS.md](documentation/OPERATIONS.md), "Distilling the queue").
- EVREN's guard model looks for adult content the AI did not name; every hit goes to a person.
- Automatic re-scans: daily for threats, weekly for changed or unreachable sites, monthly otherwise. An unchanged
  page keeps its answer instead of asking the model again, and an unsure answer on the same page waits days to weeks
  before it is asked again.
- Discovery: popular sites first ([Majestic Million](https://majestic.com/reports/majestic-million), CC BY 3.0),
  names visitors looked up before them, all under a daily AI-token cap.
- **Yaş Mama v2**, a calibrated local classifier (TF-IDF + LogisticRegression + Temperature Scaling) that learns
  from published labels. In a category it has proven on held-out pages (precision ≥ 97 % on 25 or more; ≥ 99 % on
  100 or more for illegal gambling, adult content and piracy) it answers from 0.90 confidence without asking the AI,
  and a share of those pages still goes to the AI as an audit. Verified domains, threats and look-alikes always go
  to the AI.

**Threats**

- Look-alike domains of Turkish and global brands plus numbered illegal-gambling / piracy mirrors caught early from
  certificate-transparency logs (`ct-watch` and `ct-mirror-watch`). A person reviews look-alikes with a live page.
  Parked look-alikes are only watched until their page changes. A parked mirror with a betting name, or a mirror
  that redirects to a decoy such as Google's DNS page, is labelled with its family's category by rule (a category,
  not a threat flag).
- Phishing candidates from open lists, Turkish and worldwide brands alike: the exact reported page is scanned, and
  only what the page itself proves is flagged.
- A page-proof detector (**Lazer Pointer**, rule `v7`): proves credential theft, card forms, Turkish banking/cargo/HGS
  lures, crypto seed-phrase traps, ClickFix commands and fake investment pages directly on the rendered page.
- Attacks on phones: every scanned home page is searched for traces of exploit kits planted in ordinary sites. Those
  sites are victims: their owners and USOM are told, and they get no threat flag and are on no list. The attackers' own names and
  confirmed threats that hand out Android apps form the `mobile-threats` list (CC0). New traces are learned from what
  twelve security teams publish ([THREATS.md](documentation/THREATS.md#attacks-on-phones)).
- Public [Threat Radar](https://cat-egory.org/radar) dashboard with daily trends, most impersonated brands, abused
  extensions and `.tr` statistics, plus **RSS 2.0** (`threats.rss`) and **MISP** (`misp/manifest.json`) threat feeds
  under CC0 1.0.
- Confirmed threat pages open with a plain warning for the visitor: what not to enter, what to do if they already
  did, and where to report it. Listed addresses are never clickable links.
- Campaigns: confirmed threats that share a page template, an origin server or dedicated name servers are grouped,
  and a review card shows the confirmed threats related to the page under review.
- Confirmed threats can be reported to USOM (Türkiye's national CERT) from the threats page, in batches.

**Data and integrations**

- Public REST API: domain, URL, history, categories, stats, Threat Radar, bulk lookup and a change feed. The page of a site
  and the API (`blocked_by`) say which of the four lists block it.
- Block lists in TXT, hosts, AdGuard / uBlock, DNS RPZ, CSV and JSON, with ready-made profiles (`security`, `family`,
  `business`, `dns`), diffs between versions, a multi-architecture `cat-egory-dns` container image on GHCR (`amd64` / `arm64`),
  and a [setup page](https://cat-egory.org/setup) that shows only the steps that fit: at home, system administrator, large
  organisation, SOC team, internet provider or developer. Each guide says whether we ran it in our lab or wrote it from the
  vendor's documentation. A
  [custom list builder](https://cat-egory.org/feeds) makes a list from any categories; the lists are also listed on
  [FilterLists](https://filterlists.com/lists/2902).
- **Cat-Egory Guard**, a browser extension for Chrome, Edge, Brave and Firefox: it downloads the chosen list and
  hands it to the browser's own blocker, so a listed site is stopped before any request reaches it and no address
  leaves the device. Security, family, business or a custom list. [Chrome Web Store](https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh) ·
  [Firefox Add-ons](https://addons.mozilla.org/firefox/addon/cat-egory-guard/) · [Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk) ([extension/](extension/README.md)).
- Read-only developer API keys without an account (daily quota).
- Community reports, category suggestions, votes and moderation; corrections from trusted contributors apply at
  once. Suggested domains join the scan queue within daily limits, and the model gives its view of the page on
  every category report before a moderator decides.

**Running it**

- Admin console: quick review with screenshots (keyboard only, several categories per site, undo), moderation, confirmed threats, the detector's track record,
  demand trends (daily totals, never who asked) and a monthly infographic for social media.
- Prometheus, Grafana and alert rules, Turkish alerts and a daily summary on Telegram.
- Nightly backups with a restore test, and an encrypted off-site copy (restic: an S3 bucket, or Google Drive and
  other rclone remotes).
- Public instance behind a Cloudflare Tunnel with TLS; the admin console is never published and requires a second
  factor (TOTP). Strict Content-Security-Policy with per-request nonces; the crawler has its own narrow
  credentials; images are scanned for vulnerabilities in CI.

## Use the data

```bash
# how is a site categorised, and is it a confirmed threat?
curl https://api.cat-egory.org/api/v1/domain/wikipedia.org

# a block list for a firewall or Pi-hole (also .hosts, .adblock, .rpz)
curl -O https://api.cat-egory.org/api/v1/feeds/phishing.txt
curl -O https://api.cat-egory.org/api/v1/feeds/profile-family.txt
```

Every list, with its record count and checksum, is on [cat-egory.org/feeds](https://cat-egory.org/feeds) and at
`/api/v1/feeds`. The [API documentation](https://api.cat-egory.org/api/docs) describes every endpoint. Please credit
"Cat-Egory contributors" (CC BY 4.0).

## Screenshots

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="documentation/images/screenshot-setup-dark.png">
        <img src="documentation/images/screenshot-setup-light.png" alt="The setup page: clothes on a rail, one for each kind of user, and the cat wearing the chosen one">
      </picture>
      <p align="center"><sub>Setup: pick the clothes that fit you, the steps follow</sub></p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="documentation/images/screenshot-lists-dark.png">
        <img src="documentation/images/screenshot-lists-light.png" alt="A table that compares what the four ready-made lists block">
      </picture>
      <p align="center"><sub>Block lists: what each of the four blocks</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="documentation/images/screenshot-domain-dark.png">
        <img src="documentation/images/screenshot-domain-light.png" alt="A domain page: its category and source, which lists block it, and its history">
      </picture>
      <p align="center"><sub>A domain page: the category and its source, the lists that block it, its history</sub></p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="documentation/images/screenshot-threat-dark.png">
        <img src="documentation/images/screenshot-threat-light.png" alt="A confirmed scam site: a red card tells the visitor not to visit it and what to do">
      </picture>
      <p align="center"><sub>A confirmed scam site: the visitor is warned first</sub></p>
    </td>
  </tr>
</table>

## Run it yourself

Needs Docker with Compose on Linux. The crawler's AppArmor profile is required on hosts that restrict
unprivileged user namespaces (Ubuntu 23.10 and later).

```bash
./deployment/scripts/generate-env.sh      # creates .env with random secrets (mode 600)
sudo cp deployment/apparmor/cat-egory-crawler /etc/apparmor.d/
sudo apparmor_parser -r -W /etc/apparmor.d/cat-egory-crawler
docker compose -f deployment/docker-compose.yml --env-file .env up -d --build
docker compose -f deployment/docker-compose.yml --env-file .env exec api \
    python -m backend.cli create-admin --email you@example.org --name "You"   # prints an admin API key
```

| Service | Address |
|---|---|
| Web UI | `http://127.0.0.1:3010` |
| API and its docs | `http://127.0.0.1:8110/api/docs` |
| Admin UI and admin API | `:3012` and `:8111`, on the private admin address only |
| Grafana | `:3011` |

Full guide: [OPERATIONS.md](documentation/OPERATIONS.md).

**AI providers**

- `CATEGORY_AI_PROVIDER=evren`: the [EVREN](https://evren.ssyz.org.tr/) LLM gateway (OpenAI-compatible), with
  your own key. Measured behaviour, timeouts and open terms-of-use questions:
  [EVREN_INTEGRATION.md](documentation/EVREN_INTEGRATION.md).
- `CATEGORY_AI_PROVIDER=openai`: any OpenAI-compatible API, so OpenAI itself or a model on your own machine behind
  [Ollama](https://ollama.com), vLLM, LM Studio or llama.cpp's server. Set `CATEGORY_OPENAI_BASE_URL` (with `/v1`),
  `CATEGORY_OPENAI_MODEL` and, for OpenAI, `CATEGORY_OPENAI_API_KEY` (examples in `.env.example`; Ollama in Docker:
  [OPERATIONS.md](documentation/OPERATIONS.md#ai-provider)). The publish thresholds were calibrated on EVREN's
  models: check another model's answers on the accuracy page before relying on them.
- `CATEGORY_AI_PROVIDER=mock` (default): an offline keyword matcher for development. It is **not** an AI; its
  confidence is capped at 0.60, so everything it answers goes to a person.

Another kind of API can be added by subclassing `ai_providers.base.AIProvider` and registering it in
`ai_providers/registry.py`.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -c requirements/constraints.txt -e '.[dev]'
.venv/bin/ruff check .
.venv/bin/python -m pytest tests/unit                          # no services needed
CATEGORY_TEST_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/empty_test_db \
  .venv/bin/python -m pytest                                   # + integration tests (WIPES that database)
cd frontend && npm ci && npm run typecheck
```

Cat-Egory is one person's project, and most of its code is written with AI coding assistants (commits made that way
carry a `Co-Authored-By` line). Threat reviews and the decisions about what the code should do are made by Ahmet.

See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: [SECURITY.md](SECURITY.md); please do not open a public
issue.

<details>
<summary><b>Repository layout</b></summary>

```
backend/         FastAPI app, Celery tasks, admin CLI
common/          settings, JSON logging, domain/URL normalisation
database/        SQLAlchemy models, Alembic migrations, seed
ai_providers/    provider interface, EVREN + OpenAI-compatible + mock adapters, prompt, output schema
classification/  taxonomy (YAML), validation, confidence policy, evaluation set, Yaş Mama
crawler/         Playwright crawler, SSRF guard, egress proxy
threats/         detector, threat candidates and one-page scans, lifecycle
integrations/    third-party source engine, licence catalogue, brand watchlists
feeds/           block-list builders
frontend/        Next.js web UI and admin console
deployment/      Dockerfiles, compose, seccomp/AppArmor, Prometheus, Grafana, scripts
documentation/   design documents
tests/           unit, integration and browser tests
```

</details>

## Documentation

| Design | Running it |
|---|---|
| [Architecture and security model](documentation/ARCHITECTURE.md) | [Operations](documentation/OPERATIONS.md) |
| [API design](documentation/API_DESIGN.md) · [ER diagram](documentation/ER_DIAGRAM.md) | [Admin guide](documentation/ADMIN_GUIDE.md) |
| [Taxonomy](documentation/TAXONOMY.md) | [Threats and the detector](documentation/THREATS.md) |
| [EVREN integration](documentation/EVREN_INTEGRATION.md) | [Roadmap](documentation/ROADMAP.md) · [Changelog](CHANGELOG.md) |

## Licences

- **Code:** [Apache-2.0](LICENSE).
- **Categorisations and the taxonomy:** CC BY 4.0, proposed and pending legal review ([DATA_LICENSE.md](DATA_LICENSE.md)).
- **Third-party data** keeps its own licence and attribution and is never relicensed.

## Türkçe özet

**Cat-Egory**, web sitelerini herkesin kullanıp denetleyebileceği ve düzeltebileceği biçimde kategorize eden açık
kaynak bir platformdur. Siteleri yalıtılmış gerçek bir tarayıcıyla ziyaret eder, yerli yapay zeka platformu
EVREN'in modelleriyle sürümlü bir kategori ağacına göre sınıflandırır. Emin olmadığı cevapları ikinci bir modele, anlaşamazlarsa
projenin moderatörü Ahmet'e sorar. Sonuçları açık veritabanı, REST API ve indirilebilir listeler (TXT, hosts,
AdGuard / uBlock, DNS RPZ, CSV, JSON) olarak yayımlar. Kendi kurulumunuzda EVREN yerine OpenAI uyumlu
herhangi bir API de kullanılabilir: OpenAI ya da Ollama, vLLM, LM Studio ile kendi makinenizde çalışan bir model.

- **Kategoriler:** 60 içerik ve 8 güvenlik kategorisi. Yasal ve yasa dışı olanlar filtrelerin ihtiyaç duyduğu
  yerde ayrıdır: Kumar / Yasa Dışı Kumar, Yayın Platformları / Korsan İçerik.
- **Tehditler:** Taklit alan adları sertifika şeffaflığı kayıtlarından erken yakalanır; açık listelerdeki
  oltalama adresleri tek tek taranır. Tehdit işaretini yalnızca Ahmet, taklidi sayfada kanıtlayan kardeş proje
  Octryx ya da Ahmet'in kararlarıyla ölçülmüş sayfa dedektörü koyar. Dış listeler yalnızca aday önerir. İşaretli sitelerin
  sayfasında ziyaretçiye açık bir "Bu siteye girmeyin" uyarısı çıkar.
- **Reklam ve izleyici listeleri:** Türk sitelerinin yüklediği reklam ve izleyici adları (`tr-ads`, `tr-trackers`,
  tehditlerle birlikte `profile-dns`). Kararların çoğunu yapay zeka verir; ad ancak model emin olduğunda ve o ad
  engellenince denenen siteler bozulmadığında listeye girer. İkinci bir modelin de onaylaması gerekir; kayıtlar her ay
  yeniden denenir. Ahmet bunları tek tek kontrol etmez.
- **Telefonlara yönelik saldırılar:** Taranan her ana sayfada, sıradan sitelere yerleştirilen exploit kitlerinin izi
  aranır. Bu siteler mağdurdur: sahiplerine ve USOM'a haber verilir, tehdit işareti almaz ve listeye girmezler. Saldırganların
  kendi adresleri ile Android uygulaması dağıtan doğrulanmış tehditler `mobile-threats` listesindedir.
- **Kullanım:** Dört hazır liste (Güvenlik, DNS filtresi, Aile, İş yeri) ve size uyan adımları gösteren bir
  [kurulum sayfası](https://cat-egory.org/setup) var. Bir sitenin sayfası, onu hangi listelerin engellediğini de yazar. Toplu
  sorgu, geliştirici anahtarları ve Ahmet'in rastgele denetimleriyle ölçülen bir [doğruluk sayfası](https://cat-egory.org/accuracy) da var.
- **Güvenlik:** Yönetim paneli internete açılmaz ve iki aşamalı doğrulama (TOTP) ister; yedekler şifreli olarak
  makine dışına da kopyalanır. Doğrulanmış tehditler USOM'a bildirilebilir.
- **Yaş Mama:** Yerel sınıflandırıcı, kendini Ahmet'in kararlarıyla kanıtladığı kategorilerde (liste her eğitimde
  yeniden ölçülür) yapay zekaya sormadan cevap verir; bu sayfaların bir kısmı denetim için yine yapay zekaya gider.
- **Cat-Egory Guard:** Chrome, Edge, Brave ve Firefox için tarayıcı eklentisi. Seçilen listeyi indirip tarayıcının
  kendi engelleyicisine verir. Listedeki bir siteye hiç istek gitmez ve hiçbir adres cihazdan çıkmaz.

Proje tek kişilik bir iş. Kodun çoğu yapay zeka kodlama asistanlarıyla yazılıyor. Tehdit incelemeleri ve kodun ne
yapacağına dair kararlar Ahmet'e ait.

Proje alfa aşamasındadır; tüm bileşenler tek makinede Docker üzerinde, gerçek tarama ve gerçek yapay zeka
sınıflandırmasıyla çalışır: [cat-egory.org](https://cat-egory.org).
