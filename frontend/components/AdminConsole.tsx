"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { formatDay, formatWhen, intl, scanStatus } from "@/lib/i18n";
import { CatNap } from "./CatScene";
import { Legend, LineChart, Split, Stat } from "./Charts";
import KeyGate from "./KeyGate";
import { lastDays } from "./ScanChart";
import { useLocale, useT } from "./LocaleProvider";

type Scan = {
  id: string;
  domain: string;
  status: string;
  reason: string;
  priority: number;
  attempts: number;
  error_code: string | null;
  queued_at: string;
  finished_at: string | null;
};

type AddResult = {
  received: number;
  valid: number;
  created: number;
  existing: number;
  duplicates_in_input: number;
  scans_queued: number;
  invalid: { row: number; value: string; code: string }[];
};

type Overview = {
  reviews_categories: number;
  reviews_threats: number;
  reviews_today: number;
  reviews_bulk: number;
  moderation_pending: number;
  usom_pending: number;
  usom_unchecked: number;
  abuse_drafts: number;
  mobile_waiting: number;
  decided_today: number;
  scans: Record<string, number>;
};

const PAGE = 15;  // scan rows shown at first; a phone shows each as a card
const SCAN_STATUSES = ["queued", "running", "succeeded", "blocked", "failed", "cancelled"] as const;

/** What waits for a person, most urgent first. Finished queues stay in the list, ticked, so it never jumps around. */
function Work({ o }: { o: Overview }) {
  const t = useT();
  const locale = useLocale();
  const n = (v: number) => v.toLocaleString(intl(locale));
  const jobs: { href: string; count: number; name: string; what: string; urgent?: boolean }[] = [
    { href: "/admin/reviews", count: o.reviews_today, urgent: true, name: t("Today's reviews", "Bugünün incelemeleri"),
      what: t(`The most important of ${n(o.reviews_threats + o.reviews_categories)} open cards`, `Açık ${n(o.reviews_threats + o.reviews_categories)} kartın en önemlileri`) },
    { href: "/admin/reviews?queue=bulk", count: o.reviews_bulk, name: t("Bulk confirm", "Toplu onay"),
      what: t("Nearly certain threats, twelve on a page", "Neredeyse kesin tehditler, sayfada on iki tane") },
    { href: "/admin/threats", count: o.usom_pending, urgent: true, name: t("Report to USOM", "USOM'a bildirilecek"),
      what: o.usom_unchecked > 0 ? t(`${n(o.usom_unchecked)} more wait for the list check`, `${n(o.usom_unchecked)} alan adı daha liste kontrolünü bekliyor`)
        : t("Confirmed threats the national list lacks", "Ulusal listede olmayan onaylı tehditler") },
    { href: "/admin/mobile", count: o.mobile_waiting, urgent: true, name: t("Mobile threats", "Mobil tehditler"),
      what: t("Broken-into sites whose owner has to hear of it", "Sahibine haber verilecek ele geçirilmiş siteler") },
    { href: "/admin/moderation", count: o.moderation_pending, name: t("Moderation", "Moderasyon"),
      what: t("Reports and suggestions from visitors", "Ziyaretçi bildirimleri ve önerileri") },
    { href: "/admin/abuse", count: o.abuse_drafts, name: t("Abuse reports", "Kötüye kullanım bildirimleri"),
      what: t("Drafts ready for you to send", "Göndermenizi bekleyen taslaklar") },
  ];
  const waiting = jobs.reduce((a, j) => a + j.count, 0);
  return (
    <section className="panel desk-work" aria-label={t("Work", "İşler")}>
      <p className="desk-sum">{waiting ? <><b>{n(waiting)}</b> {t("things wait", "iş bekliyor")}</> : t("Nothing waits.", "Bekleyen iş yok.")}
        <span className="muted">{t(`${n(o.decided_today)} decided today`, `bugün ${n(o.decided_today)} karar verildi`)}</span></p>
      {waiting === 0 && <CatNap />}
      <ul>{jobs.map((j) => (
        <li key={j.href} className={j.count === 0 ? "done" : j.urgent ? "urgent" : ""}>
          <Link href={j.href}>
            <span className="desk-count">{j.count === 0 ? "✓" : n(j.count)}</span>
            <span className="desk-name"><b>{j.name}</b><span className="muted">{j.what}</span></span>
            <span className="desk-go" aria-hidden="true">→</span>
          </Link>
        </li>))}</ul>
    </section>
  );
}

type Stats = { generated_at: string; categorized_domains: number; total_domains: number; domains_scanned_today: number;
  daily_scans: Record<string, Record<string, number>>; daily_categorized: Record<string, number> };

/** The crawler at a glance: what is in line now, and how every scan so far ended. */
function Scans({ scans }: { scans: Record<string, number> }) {
  const t = useT();
  const locale = useLocale();
  const n = (v: number) => v.toLocaleString(intl(locale));
  const tones = { succeeded: "ok", blocked: "warn", failed: "bad" } as const;
  return (
    <div className="desk-scans">
      <div>{t("Scans in line", "Sırada bekleyen tarama")}: <b>{n(scans.queued ?? 0)}</b> · {t("running", "çalışan")}: <b>{n(scans.running ?? 0)}</b></div>
      <Split parts={(["succeeded", "blocked", "failed"] as const).map((k) => ({ key: k, name: scanStatus(t, k), value: scans[k] ?? 0, tone: tones[k] }))} />
    </div>
  );
}

/** The last two weeks of the crawler and the classifier; today is still growing. */
function Fortnight({ stats }: { stats: Stats }) {
  const t = useT();
  const locale = useLocale();
  const n = (v: number) => v.toLocaleString(intl(locale));
  const days = lastDays(stats.daily_scans, stats.generated_at, stats.daily_categorized);
  const scanned = t("Successful scans", "Başarılı tarama"), sorted = t("Newly categorised", "Yeni kategorilendirilen");
  return (
    <section className="panel"><h2>{t("Last 14 days", "Son 14 gün")}</h2>
      <Legend series={[{ name: scanned, tone: "a" }, { name: sorted, tone: "b" }]} partial={t("Today, still running", "Bugün, gün sürüyor")} />
      <LineChart partial label={t("Scans and newly categorised domains per day", "Günlük tarama ve yeni kategorilendirilen alan adı")} labels={days.map((d) => formatDay(locale, d.day))}
        series={[{ name: scanned, tone: "a", values: days.map((d) => d.succeeded) }, { name: sorted, tone: "b", values: days.map((d) => d.categorized) }]}
        tip={(i) => (<><strong>{formatDay(locale, days[i].day)}</strong>
          <div><i className="key key-a" />{scanned}: {n(days[i].succeeded)}</div><div><i className="key key-b" />{sorted}: {n(days[i].categorized)}</div>
          <div className="muted">{t(`${n(days[i].failed)} failed, ${n(days[i].blocked)} refused`, `${n(days[i].failed)} başarısız, ${n(days[i].blocked)} engellendi`)}</div></>)} />
    </section>
  );
}

function Console({ api, scopes }: { api: string; scopes: string[] }) {
  const t = useT();
  const locale = useLocale();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [figures, setFigures] = useState<Stats | null>(null);
  const [provider, setProvider] = useState<Record<string, unknown> | null>(null);
  const [scans, setScans] = useState<Scan[]>([]);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);

  const refresh = useCallback(async () => {
    // each part shows as soon as it is there: the AI provider's answer comes from a worker that may be busy for a while
    await Promise.all([
      call<Overview>(api, "/api/v1/admin/overview").then((o) => { if (o.ok) setOverview(o.data); }),
      call<{ items: Scan[] }>(api, `/api/v1/admin/scans?limit=100${filter ? `&status=${filter}` : ""}`)
        .then((l) => { if (l.ok) setScans(l.data.items); }),
      scopes.includes("reviews:write") && call<Record<string, unknown>>(api, "/api/v1/admin/providers")
        .then((p) => { if (p.ok) setProvider(p.data); }),
    ]);
  }, [api, filter, scopes]);

  useEffect(() => {
    void refresh();
  }, [refresh]);
  useEffect(() => setShown(PAGE), [filter, search]);
  useEffect(() => { void call<Stats>(api, "/api/v1/stats", { auth: false }).then((r) => { if (r.ok) setFigures(r.data); }); }, [api]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = window.setInterval(() => void refresh(), 15000);
    return () => window.clearInterval(id);
  }, [autoRefresh, refresh]);

  const filteredScans = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return scans;
    return scans.filter((s) => s.domain.toLowerCase().includes(q) || (s.error_code ?? "").toLowerCase().includes(q));
  }, [scans, search]);

  const report = (r: AddResult) =>
    setMsg({
      ok: true,
      text: t(
        `received ${r.received}, created ${r.created}, existing ${r.existing}, duplicates ${r.duplicates_in_input}, ` +
          `invalid ${r.invalid.length}${r.invalid.length ? ` (first: row ${r.invalid[0].row} ${r.invalid[0].code})` : ""}, scans queued ${r.scans_queued}`,
        `alınan ${r.received}, yeni ${r.created}, zaten var ${r.existing}, tekrar ${r.duplicates_in_input}, ` +
          `geçersiz ${r.invalid.length}${r.invalid.length ? ` (ilki: satır ${r.invalid[0].row} ${r.invalid[0].code})` : ""}, kuyruğa alınan tarama ${r.scans_queued}`,
      ),
    });

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const domains = text.split(/\s+/).filter(Boolean);
    const r = await call<AddResult>(api, "/api/v1/admin/domains", { method: "POST", body: JSON.stringify({ domains }) });
    if (r.ok) {
      report(r.data);
      setText("");
      void refresh();
    } else setMsg({ ok: false, text: `${r.message} (${r.code})` });
  }

  async function upload(file: File) {
    const form = new FormData();
    form.append("file", file);
    const r = await call<AddResult>(api, "/api/v1/admin/domains/import", { method: "POST", body: form });
    if (r.ok) {
      report(r.data);
      void refresh();
    } else setMsg({ ok: false, text: `${r.message} (${r.code})` });
  }

  async function rescan(domain: string) {
    const r = await call(api, "/api/v1/admin/scans", { method: "POST", body: JSON.stringify({ domain, priority: 2 }) });
    setMsg(r.ok ? { ok: true, text: t(`${domain} queued`, `${domain} kuyruğa alındı`) } : { ok: false, text: `${r.message} (${r.code})` });
    void refresh();
  }

  async function cancel(id: string) {
    await call(api, `/api/v1/admin/scans/${id}/cancel`, { method: "POST" });
    void refresh();
  }

  const stats = overview?.scans ?? {};
  const fortnight = figures ? lastDays(figures.daily_scans, figures.generated_at, figures.daily_categorized) : [];
  const spark = (k: "succeeded" | "categorized") => fortnight.slice(0, -1).map((d) => d[k]);  // whole days only
  const active = provider?.active as { provider?: string; model?: string; status?: string; detail?: string } | undefined;
  const REASON: Record<string, string> = { manual: t("added by hand", "elle eklendi"), import: t("imported", "içe aktarıldı"), scheduled: t("regular re-scan", "düzenli yenileme"),
    community: t("visitor's report", "ziyaretçi bildirimi"), rescan: t("scan again", "yeniden tarama"), discovery: t("first scan", "ilk tarama") };
  const PROVIDER: Record<string, string> = { ok: t("answers", "cevap veriyor"), unverified: t("set up; press Test to ask it", "ayarlı; denemek için düğmeye basın"),
    unconfigured: t("not set up", "ayarlı değil"), error: t("not answering", "cevap vermiyor") };
  const n = (v: number | undefined) => (v ?? 0).toLocaleString(intl(locale));

  return (
    <div className="stack">
      {figures && (
        <div className="stats">
          <Stat label={t("Scanned today", "Bugün taranan")} value={n(figures.domains_scanned_today)} spark={spark("succeeded")} sub={t("every finished scan", "biten her tarama")} />
          <Stat label={t("Categorised today", "Bugün kategorilendirilen")} value={n(fortnight.at(-1)?.categorized)} spark={spark("categorized")}
                sub={t(`yesterday ${n(fortnight.at(-2)?.categorized)}`, `dün ${n(fortnight.at(-2)?.categorized)}`)} />
          <Stat label={t("Categorised in all", "Toplam kategorili")} value={n(figures.categorized_domains)}
                sub={t(`of ${n(figures.total_domains)} known domains`, `bilinen ${n(figures.total_domains)} alan adından`)} />
        </div>)}
      <div className="desk">
        {overview && <Work o={overview} />}
        <section className="panel stack desk-system" aria-label={t("System", "Sistem")}>
          <h2>{t("System", "Sistem")}</h2>
          {active && (
            <div className="admin-status-info">
              <span className={`status-dot ${active.status === "ok" ? "ok" : "warn"}`} aria-hidden="true" />
              <span><b>{active.provider}</b> <span className="mono">{active.model}</span></span>
              <span className={`badge ${active.status === "ok" ? "verified" : "pending"}`}>{PROVIDER[active.status ?? ""] ?? active.status}</span>
              {active.detail && active.status !== "unverified" && <span className="muted small">{active.detail}</span>}
            </div>
          )}
          {overview && <Scans scans={overview.scans} />}
          <div className="row">
            {active && (
              <button
                className="secondary btn-sm"
                disabled={testing}
                onClick={async () => {
                  setTesting(true);
                  const r = await call<Record<string, unknown>>(api, "/api/v1/admin/providers?probe=true");
                  setTesting(false);
                  if (r.ok) setProvider(r.data);
                  else setMsg({ ok: false, text: `${r.message} (${r.code})` });
                }}
              >
                {testing ? t("Testing…", "Deneniyor…") : t("Test the AI", "Yapay zekâyı dene")}
              </button>
            )}
            {scopes.includes("reviews:write") && (
              <button
                className="secondary btn-sm"
                disabled={rebuilding}
                onClick={async () => {
                  setRebuilding(true);
                  const r = await call(api, "/api/v1/admin/feeds/build", { method: "POST" });
                  setRebuilding(false);
                  setMsg(
                    r.ok
                      ? { ok: true, text: t("Feed rebuild queued; files update under Feeds in a minute.", "Listeler yeniden oluşturulacak; bir dakika içinde Listeler sayfasında güncellenir.") }
                      : { ok: false, text: `${r.message} (${r.code})` },
                  );
                }}
              >
                {rebuilding ? t("Queueing…", "Kuyruğa alınıyor…") : t("Rebuild the lists", "Listeleri oluştur")}
              </button>
            )}
          </div>
        </section>
      </div>

      {msg && <div className={`notice ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}
      {figures && <Fortnight stats={figures} />}

      {/* Add Domains */}
      <h2>{t("Add Domains", "Alan Adı Ekle")}</h2>
      <form className="panel stack" onSubmit={add}>
        <textarea
          rows={3}
          placeholder={t("Domains or URLs, separated by spaces or new lines", "Boşluk veya yeni satırla ayrılmış alan adları ya da URL'ler")}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="row" style={{ justifyContent: "space-between" }}>
          <button type="submit" disabled={!text.trim()}>{t("Add and Scan", "Ekle ve Tara")}</button>
          <label className="muted" style={{ fontSize: 13 }}>
            {t("or import file (.csv .txt .hosts .json .xlsx, max 10,000):", "ya da dosya içe aktar (.csv .txt .hosts .json .xlsx, maks. 10.000):")}{" "}
            <input type="file" accept=".csv,.tsv,.txt,.hosts,.list,.json,.xlsx" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </label>
        </div>
      </form>

      {/* Scan Queue */}
      <div className="section-head">
        <h2>{t("Scan Queue", "Tarama Kuyruğu")}</h2>
        <div className="row">
          <label className="muted" style={{ fontSize: 13 }}>
            <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />{" "}
            {t("Auto-refresh (15s)", "Otomatik yenile (15 sn)")}
          </label>
          <button className="secondary btn-sm" onClick={() => void refresh()}>{t("Refresh", "Yenile")}</button>
        </div>
      </div>

      <div className="queue-toolbar">
        <div className="sub-tabs" role="group" aria-label={t("Status filter", "Durum süzgeci")}>
          <button type="button" aria-pressed={filter === ""} onClick={() => setFilter("")}>
            {t("All", "Tümü")}
          </button>
          {SCAN_STATUSES.map((s) => (
            <button key={s} type="button" aria-pressed={filter === s} onClick={() => setFilter(s)}>
              {scanStatus(t, s)} ({n(stats[s])})
            </button>
          ))}
        </div>
        <input
          type="search"
          className="queue-search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("Filter by domain or error…", "Alan adı veya hata kodu ara…")}
          aria-label={t("Filter scan queue", "Tarama kuyruğunu süz")}
        />
      </div>

      <div className="panel cards-sm">
        {filteredScans.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>{t("No matching scan jobs.", "Eşleşen tarama işi yok.")}</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>{t("Domain", "Alan adı")}</th>
                <th>{t("Status", "Durum")}</th>
                <th>{t("Reason", "Neden")}</th>
                <th className="num">{t("Tries", "Deneme")}</th>
                <th>{t("Error", "Hata")}</th>
                <th>{t("Queued", "Kuyruğa alınma")}</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {filteredScans.slice(0, shown).map((s) => (
                <tr key={s.id}>
                  <td className="mono card-title"><Link href={`/domain/${s.domain}`}>{s.domain}</Link></td>
                  <td data-label={t("Status", "Durum")}><span className={`badge ${s.status}`}>{scanStatus(t, s.status)}</span></td>
                  <td data-label={t("Reason", "Neden")}>{REASON[s.reason] ?? s.reason}</td>
                  <td className="num" data-label={t("Tries", "Deneme")}>{s.attempts}</td>
                  <td className="mono" data-label={t("Error", "Hata")}>{s.error_code ?? ""}</td>
                  <td data-label={t("Queued", "Kuyruğa alınma")}>{formatWhen(locale, s.queued_at)}</td>
                  <td className="card-actions">
                    {s.status === "queued" ? (
                      <button className="secondary btn-sm" onClick={() => cancel(s.id)}>{t("Cancel", "İptal")}</button>
                    ) : ["failed", "blocked", "succeeded", "cancelled"].includes(s.status) ? (
                      <button className="secondary btn-sm" onClick={() => rescan(s.domain)}>{t("Rescan", "Yeniden Tara")}</button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {filteredScans.length > shown && (
        <button type="button" className="secondary btn-sm" onClick={() => setShown(filteredScans.length)}>
          {t(`Show all ${filteredScans.length}`, `Tümünü göster (${filteredScans.length})`)}</button>)}
    </div>
  );
}

export default function AdminConsole({ api }: { api: string }) {
  return <KeyGate api={api}>{(me) => <Console api={api} scopes={me.scopes} />}</KeyGate>;
}
