"""Runtime settings, read from environment variables (prefix ``CATEGORY_``) or an optional ``.env`` file.

Secrets are never given defaults. Anything that looks like a credential must come from the environment
or a Docker secret file.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, IPvAnyNetwork, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CATEGORY_", env_file=".env", env_file_encoding="utf-8", extra="ignore", secrets_dir=None
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # storage
    database_url: str = "postgresql+psycopg://category:category@localhost:5432/category"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "category-artifacts"
    s3_assume_bucket: bool = Field(default=False, description="skip HeadBucket/CreateBucket (the crawler's key may "
                                                               "only write objects; the core creates the bucket)")
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None

    # AI provider: "mock" until a real provider is configured and verified
    ai_provider: Literal["mock", "evren", "openai"] = "mock"
    evren_base_url: str = "https://evren-llmapi.ssyz.org.tr"
    evren_api_key: SecretStr | None = Field(default=None, description="Bearer token for the EVREN LLM gateway")
    evren_model: str = "qwen3.8-flash-next"
    evren_max_concurrent: int = Field(default=2, ge=1, le=8, description="open EVREN requests per model across all "
                                      "workers until the gateway states a lower limit in its 'model busy' 429 "
                                      "(ai_providers/quota.py concurrency gate)")
    evren_timeout_seconds: float = Field(default=180.0, description="read timeout of one HTTP request to EVREN")
    evren_max_output_tokens: int = Field(
        default=3000, description="answer token limit; 1500 cut two of 35 real answers short (2026-11-08)")
    evren_deadline_seconds: float = Field(
        default=270.0, description="total time for one EVREN call incl. retries and waiting for an in-flight request; "
                                   "keep 2x below the classify task's 600 s soft limit (second opinion)")
    evren_thinking: bool | None = Field(
        default=None,
        description="Send thinking=true/false with every EVREN chat call; unset = the key's own default. Thinking is "
                    "billed as output and shares max_tokens with the answer. Compare both first "
                    "(evaluation compare --models qwen3.8-flash-next,qwen3.8-flash-next:nothink).",
    )
    evren_json_mode: bool = Field(
        default=False,
        description="Send response_format={'type':'json_object'}. Off until the gateway is verified to support it.",
    )
    evren_quota_reset_utc_hour: int = Field(
        default=0, ge=0, le=23,
        description="hour (UTC) at which EVREN's daily token limit starts again; 00:00 UTC = 03:00 Türkiye "
                    "(seen 2026-12-01/02). After 'daily token limit' all EVREN calls pause until then")

    # Any OpenAI-compatible chat-completions API (ai_providers/openai_compat.py): OpenAI, or a local model behind
    # Ollama, vLLM, LM Studio or llama.cpp. base_url includes the version path (".../v1").
    openai_base_url: str = Field(default="https://api.openai.com/v1",
                                 description="e.g. https://api.openai.com/v1, http://ollama:11434/v1")
    openai_api_key: SecretStr | None = Field(default=None, description="Bearer token; local servers usually need none")
    openai_model: str | None = Field(default=None, description="model name as the server knows it, e.g. gpt-4.1-mini, "
                                                               "qwen3:14b")
    openai_second_model: str | None = Field(
        default=None, description="second model asked for a second opinion between 0.70 and the publish threshold")
    openai_timeout_seconds: float = Field(default=120.0, gt=0, description="read timeout of one request")
    openai_max_output_tokens: int = Field(default=3000, ge=200, description="answer token limit")
    openai_json_mode: bool = Field(default=False, description="send response_format={'type':'json_object'}")
    openai_supports_images: bool = Field(default=False, description="send the screenshot (vision models only)")
    openai_temperature: float | None = Field(default=None, ge=0, le=2, description="sent only when set")

    @field_validator("openai_temperature", "openai_model", "openai_second_model", "evren_thinking",
                     mode="before")
    @classmethod
    def _empty_is_unset(cls, value):
        """compose passes an unset variable as an empty string"""
        return None if isinstance(value, str) and not value.strip() else value

    # classification
    taxonomy_path: str | None = None  # defaults to the bundled classification/taxonomy.yaml
    evren_second_model: str | None = Field(
        default=None, description="Second EVREN model asked for a second opinion between 0.70 and the publish threshold")
    classify_use_screenshot: bool = True
    confidence_auto_approve: float = 0.90  # sensitive categories (classification/confidence.py SENSITIVE)
    confidence_auto_approve_ordinary: float | None = Field(
        default=0.80, description="publish from this confidence outside sensitive categories (calibration of "
                                  "2026-11-20); empty = confidence_auto_approve everywhere")
    confidence_extra_validation: float = 0.70
    confidence_human_review: float = 0.50
    reanalyze_days: int = 1
    # Demand (backend/app/demand.py): looked-up domains and list downloads as daily totals, never who asked.
    demand_counting: bool = Field(default=True, description="count looked-up domains and feed downloads")
    demand_min_callers: int = Field(default=3, ge=1, description="distinct visitors a day before an unknown domain "
                                    "joins discovery")
    demand_daily_cap: int = Field(default=100, ge=0, description="unknown domains added from demand per day (0 = none)")
    demand_max_names_per_day: int = Field(default=50_000, ge=100, description="distinct names counted a day (Redis "
                                          "memory bound; later names that day are not counted)")
    demand_keep_days: int = Field(default=90, ge=7, description="daily domain totals kept this long")
    # Yaş Mama, the local classifier (classification/yasmama.py): learns from published labels. Shadow mode only: it
    # never publishes. Off until switched on; the weekly training runs only while it is on.
    local_shadow: bool = Field(default=False, description="record the local classifier's guess next to every AI answer")
    local_train_on_ai_labels: bool = Field(default=True, description="learn from confident AI labels too, not only "
                                           "from people's (turn off if the AI provider's terms forbid it)")
    local_train_hours: int = Field(default=168, ge=1, description="retrain this often while shadow mode is on")
    local_min_examples: int = Field(default=5, ge=2, description="categories with fewer training pages are left out")
    local_min_train: int = Field(default=200, ge=10, description="do not train on fewer pages than this")
    local_max_train: int = Field(default=20_000, ge=100,
                                 description="newest pages used for training (worker memory: ~450 MB at 20,000)")
    local_text_chars: int = Field(default=2000, ge=200, description="characters of visible text kept per page")
    local_class_balance: float = Field(
        default=0.5, ge=0, le=1, description="weigh categories against their size when training: 0 = as they come "
        "(the big ones win: news, government, business), 1 = every category counts the same, 0.5 = in between")
    local_keep_models: int = Field(default=4, ge=1, description="trained models whose weights are kept")
    # Yaş Mama Faz 3 (Tiered Cascade): off by default. When enabled, graduated ordinary categories
    # (held-out precision >= min_precision with >= min_samples at ALONE) may publish locally without calling EVREN.
    local_cascade: bool = Field(
        default=False, description="publish graduated ordinary categories locally without calling AI")
    local_cascade_threshold: float = Field(
        default=0.90, ge=0.5, le=1.0, description="minimum calibrated confidence for autonomous local publishing")
    local_cascade_min_precision: float = Field(
        default=0.97, ge=0.8, le=1.0, description="minimum held-out precision required for a category to graduate")
    local_cascade_min_samples: int = Field(
        default=25, ge=5, description="minimum held-out predictions at ALONE required for a category to graduate")
    local_cascade_audit_rate: float = Field(
        default=0.05, ge=0.0, le=1.0, description="fraction of eligible cascade pages still sent to AI for drift checks")
    local_cascade_sensitive: list[str] = Field(
        default=["illegal-gambling", "adult-content", "piracy"],
        description="sensitive categories the cascade may also answer, under a stricter gate (classification/yasmama.py "
                    "SENSITIVE_*: 0.97 sure, held-out precision 0.99 on 100 pages, 10 % audit); [] = none")
    reclassify_unchanged_days: int = Field(
        default=180, ge=0, description="a scheduled re-scan whose page has not changed keeps the AI answer instead of "
        "asking the model again, until the answer is this many days old (0 = always ask)")
    # Community reputation (backend/app/api/community.py): an account's corrections apply at once after this record.
    community_trust_min_accepted: int = Field(default=10, ge=1, description="moderator-accepted submissions needed")
    community_trust_min_share: float = Field(default=0.9, ge=0, le=1, description="accepted / all moderated")
    dispute_threshold: int = Field(default=3, description="distinct reporters needed before a domain shows as disputed")
    # Community intake (backend/app/community_tasks.py): suggested new domains join discovery without a moderator,
    # within these limits; the rest wait for one. Every limit counts per Türkiye day.
    community_intake_daily: int = Field(default=200, ge=0, description="suggested domains accepted automatically "
                                        "per day, all submitters together; 0 = off (every suggestion waits)")
    community_intake_per_submitter: int = Field(default=20, ge=0, description="the first this many suggestions of "
                                                "one submitter (account or hashed IP) a day; later ones wait")
    community_intake_per_registrable: int = Field(default=3, ge=1, description="community names under one "
                                                  "registrable domain (a1.example.com, a2.example.com ...)")
    community_opinion_batch: int = Field(default=10, ge=0, description="category submissions the model looks at "
                                         "per 15-minute run; 0 = off")
    community_opinion_max_age_days: int = Field(default=14, ge=1, description="an older page is scanned again "
                                                "before the model gives its opinion")
    max_text_chars: int = 12_000
    max_html_chars: int = 6_000

    # public API & rate limits (requests per minute)
    public_rate_limit_per_minute: int = 60
    anonymous_write_limit_per_minute: int = 10
    api_key_rate_limit_per_minute: int = 600
    # Self-service developer keys (backend/app/api/developer.py): read-only, no personal data asked.
    developer_key_per_minute: int = Field(default=120, ge=1)
    bulk_lookup_max_anonymous: int = Field(default=100, ge=1, description="names per POST /lookup without a key")
    bulk_lookup_max_with_key: int = Field(default=1000, ge=1, description="names per POST /lookup with a key")
    developer_key_daily_quota: int = Field(default=20_000, ge=1)
    developer_key_days: int = Field(default=365, ge=1, description="a key expires after this many days")
    developer_keys_per_client_per_day: int = Field(default=3, ge=1)
    developer_keys_per_day: int = Field(default=200, ge=1, description="all clients together")
    auth_failure_limit_per_minute: int = Field(
        default=20, ge=1, description="wrong API keys from one client per minute before it gets 429 instead of 401")
    max_request_bytes: int = Field(
        default=1024 * 1024, ge=1024, description="largest request body the API reads (the admin instance also "
                                                  "allows max_upload_bytes for file uploads)")
    rate_limit_fail_open: bool = Field(
        default=True, description="If Redis is unreachable, allow requests (logged) instead of rejecting them."
    )
    cors_origins: list[str] = []
    trusted_proxies: list[IPvAnyNetwork] = Field(
        default=[], description="connections from these addresses may state the visitor's IP (CF-Connecting-IP)")
    metrics_port: int | None = Field(
        default=None, ge=1024, le=65535,
        description="public API only: serve the HTTP request counters for Prometheus on this extra port (not "
                    "published, not behind the tunnel). The admin instance has /metrics instead")
    admin_routes: bool = Field(
        default=False, description="serve /api/v1/admin/* and /metrics. Off on the public API; on only for the "
                                   "admin instance, which is bound to a private address (CATEGORY_ADMIN_BIND)")

    # imports
    max_import_rows: int = 10_000
    max_upload_bytes: int = 5 * 1024 * 1024

    # crawler (Phase 3)
    crawler_proxy_url: str | None = Field(default=None, description="egress proxy, e.g. http://egress-proxy:3128")
    egress_proxy_token: SecretStr | None = None
    crawler_chromium_sandbox: bool = True
    crawler_allow_no_sandbox: bool = Field(
        default=False, description="If the Chromium sandbox cannot start, run without it (container isolation only)."
    )
    crawler_navigation_timeout_ms: int = 20_000
    crawler_max_requests_per_page: int = 300
    crawler_max_html_bytes: int = 2 * 1024 * 1024
    crawler_max_text_chars: int = 100_000
    crawler_user_agent_token: str = "CategoryBot/0.1"  # noqa: S105 - product token, not a secret
    crawler_respect_robots: bool = True
    crawler_viewport_width: int = 1280
    crawler_viewport_height: int = 800
    # outside hosts a home page asks for (ad networks, trackers, CDNs), measured for an ad and tracker list
    third_party_hosts: bool = Field(default=True, description="record the outside hosts scanned home pages load")
    third_party_keep_days: int = Field(default=90, ge=7, description="drop a site's outside host not seen this long")
    # the Türkiye ad and tracker lists made from it (backend/app/adtech.py)
    adtech_lists: bool = Field(default=False, description="publish tr-ads, tr-trackers, profile-dns and the public "
                                                          "list of decisions")
    # dangers to phones on ordinary websites (threats/mobile.py)
    mobile_threats: bool = Field(default=True, description="keep what scans show of phone-attacking kits and fake apps")
    mobile_threats_list: bool = Field(default=False, description="publish the mobile-threats list and the radar's figures")
    threat_reports: bool = Field(default=True, description="learn new attacks from published research (threats/reports.py)")
    threat_reports_per_run: int = Field(default=8, ge=0, le=50, description="articles the model reads every six hours")
    mobile_warn_after_days: int = Field(default=7, ge=3, description="how long an owner has after being told before a "
                                                                     "person may let the public page warn visitors")
    adtech_min_turkish_sites: int = Field(default=5, ge=1, description="an outside name is a candidate once this "
                                                                       "many Turkish sites load it in 30 days")
    adtech_stale_days: int = Field(default=90, ge=30, description="a listed name not seen on any site this long is "
                                                                 "withdrawn")
    # deciding on its own (backend/app/adtech_auto.py): a model judges, a breakage test
    # confirms, a second model has to agree, and every entry is tested again; nobody has to look
    adtech_auto: bool = Field(default=True, description="judge candidates automatically (probe + model)")
    adtech_probes_per_hour: int = Field(default=12, ge=0, le=60, description="candidates probed an hour, three at a "
                                        "time; each opens about 12 pages in the crawler")
    adtech_probe_sites: int = Field(default=5, ge=2, le=5, description="Turkish sites opened with and without the name "
                                    "(five, since an ad often does not load on a given visit)")
    adtech_daily_tokens: int = Field(default=1_000_000, ge=0, description="EVREN tokens the judgements may use per "
                                     "EVREN day; their own budget, apart from ai_daily_token_cap. 0 = no probes")
    adtech_auto_confidence: float = Field(default=0.9, ge=0.5, le=1.0, description="the model's confidence an "
                                                                                     "automatic decision needs")
    adtech_second_model: str | None = Field(default="deepseek-v4.1-flash", description="the EVREN model that has to "
                                            "agree before an entry is published; empty or another provider: "
                                            "*_second_model, else the first model with the second question")
    adtech_recheck_days: int = Field(default=30, ge=7, description="a published entry is tested again after this long")
    adtech_retry_days: int = Field(default=30, ge=1, description="a candidate the pipeline left open is looked at "
                                                                 "again after this many days")
    max_in_flight_scans: int = 4
    # threat fast lane: jobs at this priority or more urgent (lower number) get their own queues and worker,
    # and may use extra crawl slots, so a suspected phishing site is not stuck behind routine scans
    fast_lane_max_priority: int = 2
    fast_lane_extra_slots: int = 1
    # re-scan scheduling (days until the next scan, chosen after every scan)
    scan_interval_days: int = 30            # classified, nothing notable
    scan_interval_verified_days: int = 60   # human-verified and unchanged
    scan_interval_changed_days: int = 7     # title or final host changed since the previous scan
    app_utc_offset_hours: int = Field(default=3, ge=-12, le=14, description="\"today\" and daily totals; Türkiye is GMT+3")
    scan_interval_risk_days: int = 1        # active threat record: re-check daily
    threat_reclassify_days: int = Field(default=30, ge=1, description="domains with a confirmed threat ask the AI "
                                                                      "again only after this many days")
    threat_expire_days: int = Field(default=14, ge=1, description="a confirmed threat whose site has been gone this "
                                                                  "long is deactivated (threats/lifecycle.py)")
    # abuse-report drafts (threats/abuse.py): prepared hourly, sent only by a person
    abuse_drafts_enabled: bool = False  # off for now (no admin tab); the drafts code stays
    abuse_drafts_batch: int = Field(default=10, ge=1, le=100)
    abuse_report_repeat_days: int = Field(default=30, ge=1, description="draft again for a domain after this long")
    public_site_url: str = "https://cat-egory.org"
    # Daily summary in Turkish on Telegram (backend/app/report_tasks.py), one message a day, from the worker. Same bot
    # and chat as the alerts (CATEGORY_ALERT_TELEGRAM_*); both empty = nothing is sent.
    alert_telegram_token: SecretStr | None = None
    alert_telegram_chat_id: str | None = None
    daily_report_enabled: bool = True
    daily_report_hour: int = Field(default=9, ge=0, le=23, description="hour of the day (Türkiye time) it is sent")
    threat_change_cooldown_days: int = Field(default=7, ge=1, description="a flagged page that changed goes to a "
                                                                          "person at most this often (cloaking flips)")
    scan_interval_unreachable_days: int = 7 # broken domains are re-checked weekly
    scan_interval_blocked_days: int = 30    # robots.txt / SSRF policy refused
    scan_retry_infra_hours: int = 6         # our sandbox / crawler / storage failed: try again soon
    # certificate-transparency brand watch (integrations/ct_watch.py)
    certstream_url: str = "ws://certstream:8080/domains-only"
    lookalike_top_n: int = Field(default=1000, ge=0, description="protect the top N domains of majestic-million-top "
                                                              "against homographs and typos; 0 = off")
    # One reviewer can look at a handful of threat candidates an hour; more only grows the queue.
    ct_watch_max_per_hour: int = Field(default=5, ge=1, description="look-alike domains queued per hour at most")
    mirror_watch_enabled: bool = Field(
        default=True, description="watch CT logs for numbered mirrors of known illegal-gambling / piracy domains")
    ct_mirror_max_per_hour: int = Field(
        default=15, ge=0, description="numbered mirror domains queued per hour at routine priority (0 = off)")
    lookalike_recheck_days: int = Field(default=7, ge=1, description="re-check interval for parked look-alikes")
    # The review queue (classification/distill.py)
    queue_distill: bool = Field(default=False, description="close the open reviews a measured rule answers (every 15 "
                                "minutes); off: every review waits for a person")
    review_daily_target: int = Field(default=50, ge=1, le=500, description="cards on the reviewer's list for today")
    # cross-check with the national malicious-address list (threats/sgb.py); internal use only
    sgb_check_enabled: bool = True
    sgb_check_batch: int = Field(default=30, ge=1, le=200, description="domains asked per hourly run")
    sgb_check_max_age_hours: int = Field(default=24, ge=1)
    sgb_check_pause_seconds: float = Field(default=1.0, ge=0)
    # VirusTotal lookups for reviewers (threats/virustotal.py); off without a key. Worker only.
    # Findings from the sister project Octryx (threats/octryx.py); off without both. Token: worker only.
    octryx_url: str | None = None
    octryx_token: SecretStr | None = None
    octryx_auto_flag_max_per_run: int = Field(default=20, ge=0, description="the rest of a run goes to a person")
    # Third-party threat lists as candidates only (threats/feeds.py): hosts are scanned and a person decides.
    abusech_auth_key: SecretStr | None = Field(default=None, description="abuse.ch Auth-Key (URLhaus export); "
                                               "goes into the download path, never into the database. Worker only")
    threat_feed_candidates_per_hour: int = Field(default=6, ge=0, description="hosts from threat lists queued for "
                                                 "a scan per hour, Türkiye-related first; 0 = off")
    threat_feed_min_relevance: int = Field(default=1, ge=0, le=2, description="pick only hosts this related to "
                                           "Türkiye: 2 = resembles a watched brand, 1 = also .tr names, 0 = any")
    threat_feed_global_per_hour: int = Field(default=12, ge=0, description="worldwide phishing candidates (a watched "
                                             "global brand in the name, or a link a list gives) queued per hour, "
                                             "newest first, judged without the AI; a person sees one only when its "
                                             "page asks for a secret or a phone number; 0 = off")
    threat_feed_global_max_age_hours: int = Field(default=72, ge=0, description="worldwide candidates only among "
                                                  "hosts a list first named this recently (an old listing's page is "
                                                  "usually gone; a list its publisher stopped updating would else feed "
                                                  "stale hosts); 0 = any age")
    threat_page_scans: bool = Field(default=True, description="scan the exact page a phishing list names (its link, "
                                    "query string dropped) instead of the host's home page")
    # Our own page-proof detector (threats/detector.py): measured in shadow mode, flags only when allowed AND proven.
    threat_detector_auto: bool = Field(default=False, description="let the detector flag by itself once its measured "
                                       "precision qualifies (threat_detector_min_*)")
    threat_detector_min_decisions: int = Field(default=200, ge=20, description="people's decisions on its positive "
                                               "verdicts needed before it may flag")
    threat_detector_min_precision: float = Field(default=0.99, ge=0.9, le=1.0)
    threat_detector_max_per_day: int = Field(default=20, ge=0, description="flags it may add a day, Türkiye time")
    threat_detector_sample_every: int = Field(default=10, ge=2, description="every Nth flag it adds still goes to a "
                                              "person, so its precision keeps being measured")
    virustotal_api_key: SecretStr | None = Field(default=None, description="VirusTotal API key; empty = off")
    # USOM report e-mails (threats/usom.py): sent by the worker through Resend when a person presses send
    usom_mail_from: str = Field(default="", description='sender, e.g. "Cat-Egory <ihbar@cat-egory.org>"; empty = off')
    usom_mail_to: str = "ihbar@siberguvenlik.gov.tr"
    usom_mail_reply_to: str = ""
    resend_api_key: SecretStr | None = Field(default=None, description="Resend API key for the USOM e-mails")
    virustotal_check_batch: int = Field(default=4, ge=1, le=40, description="domains asked per run (every 15 minutes)")
    virustotal_check_max_age_hours: int = Field(default=72, ge=1)
    virustotal_check_pause_seconds: float = Field(default=16.0, ge=0, description="the public API allows 4 a minute")
    # discovery (first scans of domains from discovery sources; backend/app/discovery.py)
    discovery_daily_budget: int = Field(default=1000, ge=0, description="new domains per day that can reach the "
                                                                        "AI (failed scans do not count); 0 = off")
    discovery_batch_size: int = Field(default=15, ge=1, description="new domains queued per 15-minute run")
    discovery_max_queued: int = Field(default=30, ge=1, description="pause while this many scans are waiting")
    discovery_thin_share: float = Field(default=0.5, ge=0, le=1, description="part of each batch for names that hint "
                                        "at a thin category (backend/app/discovery.py THIN_HINTS); 0 = off")
    discovery_thin_target: int = Field(default=150, ge=0, description="a category is thin while it has fewer domains "
                                       "than this")
    ai_daily_token_cap: int = Field(default=0, ge=0, description="EVREN tokens (in + out) per EVREN day (from "
                                                                 "evren_quota_reset_utc_hour), after which discovery "
                                                                 "pauses; other work goes on. 0 = no cap. Set it "
                                                                 "below the account's daily limit, which every key "
                                                                 "of the account (other apps too) shares")
    discovery_pause_after_infra_failures: int = Field(default=20, ge=1,
                                                      description="pause while the last hour has this many failures "
                                                                  "on our side (sandbox, storage, ...)")
    schedule_batch_size: int = 500          # scans queued per scheduler run
    artifact_retention_days: int = 180
    feed_retention_days: int = Field(
        default=90, ge=7, description="old feed versions removed from storage after this many days "
                                      "(the newest version of each feed is always kept)")
    stats_cache_seconds: int = Field(
        default=0, ge=0, description="cache /api/v1/stats in Redis for this many seconds (0 = off)")
    stale_scan_minutes: int = 15

    # keyed hash for client fingerprints (IP addresses are never stored in clear). Unset = no fingerprints.
    fingerprint_secret: SecretStr | None = None
    admin_mfa_required: bool = Field(default=False, description="refuse password sign-in to staff accounts without "
                                                                 "a second factor (python -m backend.cli mfa-enroll)")


@lru_cache
def get_settings() -> Settings:
    return Settings()
