"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { intl, scanStatus } from "@/lib/i18n";
import KeyGate from "./KeyGate";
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
  moderation_pending: number;
  usom_pending: number;
  usom_unchecked: number;
  abuse_drafts: number;
  decided_today: number;
  scans: Record<string, number>;
};

const SCAN_STATUSES = ["queued", "running", "succeeded", "blocked", "failed", "cancelled"] as const;

function Console({ api, scopes }: { api: string; scopes: string[] }) {
  const t = useT();
  const locale = useLocale();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [provider, setProvider] = useState<Record<string, unknown> | null>(null);
  const [scans, setScans] = useState<Scan[]>([]);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);

  const refresh = useCallback(async () => {
    const [o, l, p] = await Promise.all([
      call<Overview>(api, "/api/v1/admin/overview"),
      call<{ items: Scan[] }>(api, `/api/v1/admin/scans?limit=100${filter ? `&status=${filter}` : ""}`),
      scopes.includes("reviews:write") ? call<Record<string, unknown>>(api, "/api/v1/admin/providers") : Promise.resolve(null),
    ]);
    if (o.ok) setOverview(o.data);
    if (l.ok) setScans(l.data.items);
    if (p && p.ok) setProvider(p.data);
  }, [api, filter, scopes]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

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
  const active = provider?.active as { provider?: string; model?: string; status?: string; detail?: string } | undefined;
  const n = (v: number | undefined) => (v ?? 0).toLocaleString(intl(locale));

  return (
    <div className="stack">
      {/* Command-center action cards */}
      {overview && (
        <div className="action-grid">
          <Link href="/admin/reviews?queue=threats" className={`panel action-card${overview.reviews_threats > 0 ? " urgent" : ""}`}>
            <div className="label">{t("Threat Candidates", "Tehdit Adayları")}</div>
            <div className="value">{n(overview.reviews_threats)}</div>
            <div className="sub">{t("Look-alikes & risk claims →", "Taklit ve risk iddiaları →")}</div>
          </Link>
          <Link href="/admin/reviews" className={`panel action-card${overview.reviews_categories > 0 ? " attention" : ""}`}>
            <div className="label">{t("Category Reviews", "Kategori İncelemesi")}</div>
            <div className="value">{n(overview.reviews_categories)}</div>
            <div className="sub">{t("Open quick review →", "Hızlı incelemeyi aç →")}</div>
          </Link>
          <Link href="/admin/moderation" className={`panel action-card${overview.moderation_pending > 0 ? " attention" : ""}`}>
            <div className="label">{t("Moderation Queue", "Moderasyon Kuyruğu")}</div>
            <div className="value">{n(overview.moderation_pending)}</div>
            <div className="sub">{t("Community submissions →", "Topluluk bildirimleri →")}</div>
          </Link>
          <Link href="/admin/threats" className={`panel action-card${overview.usom_pending > 0 ? " urgent" : ""}`}>
            <div className="label">{t("USOM To Report", "USOM Bildirilecek")}</div>
            <div className="value">{n(overview.usom_pending)}</div>
            <div className="sub">
              {overview.usom_unchecked > 0
                ? t(`+${n(overview.usom_unchecked)} awaiting check`, `+${n(overview.usom_unchecked)} kontrol bekliyor`)
                : t("Open USOM queue →", "USOM kuyruğunu aç →")}
            </div>
          </Link>
          <Link href="/admin/abuse" className={`panel action-card${overview.abuse_drafts > 0 ? " attention" : ""}`}>
            <div className="label">{t("Abuse Drafts", "Abuse Taslakları")}</div>
            <div className="value">{n(overview.abuse_drafts)}</div>
            <div className="sub">{t("RDAP registrar drafts →", "RDAP bildirim taslakları →")}</div>
          </Link>
          <div className="panel action-card ok-card">
            <div className="label">{t("Decided Today", "Bugün Verilen Karar")}</div>
            <div className="value">{n(overview.decided_today)}</div>
            <div className="sub">{t("Human review decisions", "İnsan inceleme kararları")}</div>
          </div>
        </div>
      )}

      {/* System status & quick actions */}
      <div className="panel admin-status-bar">
        <div className="admin-status-info">
          {active ? (
            <>
              <span className={`status-dot ${active.status === "ok" ? "ok" : "warn"}`} aria-hidden="true" />
              <span>
                {t("AI Provider", "YZ Sağlayıcısı")}: <b>{active.provider}</b> / <span className="mono">{active.model}</span>
              </span>
              <span className={`badge ${active.status === "ok" ? "verified" : "pending"}`}>{active.status}</span>
              {active.detail && <span className="muted" style={{ fontSize: 13 }}>{active.detail}</span>}
            </>
          ) : (
            <span className="muted">{t("System Operations", "Sistem İşlemleri")}</span>
          )}
        </div>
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
              {testing ? t("Testing…", "Deneniyor…") : t("Test AI Live", "YZ Canlı Dene")}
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
              {rebuilding ? t("Queueing…", "Kuyruğa alınıyor…") : t("Rebuild Feeds Now", "Listeleri Şimdi Oluştur")}
            </button>
          )}
        </div>
      </div>

      {msg && <div className={`notice ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}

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

      <div className="panel">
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
              {filteredScans.map((s) => (
                <tr key={s.id}>
                  <td className="mono"><Link href={`/domain/${s.domain}`}>{s.domain}</Link></td>
                  <td><span className={`badge ${s.status}`}>{scanStatus(t, s.status)}</span></td>
                  <td>{s.reason}</td>
                  <td className="num">{s.attempts}</td>
                  <td className="mono">{s.error_code ?? ""}</td>
                  <td>{new Date(s.queued_at).toLocaleString(intl(locale))}</td>
                  <td>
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
    </div>
  );
}

export default function AdminConsole({ api }: { api: string }) {
  return <KeyGate api={api}>{(me) => <Console api={api} scopes={me.scopes} />}</KeyGate>;
}
