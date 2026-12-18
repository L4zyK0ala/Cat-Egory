"use client";
import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/client";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";
import { intl } from "@/lib/i18n";

// The outside names Türkiye's sites load (backend/app/third_party.py) and the decisions that turn them into the
// Türkiye ad and tracker lists (backend/app/adtech.py). The automatic pipeline (backend/app/adtech_auto.py) decides
// most names; a person decides over it at any time and audits a weekly random sample of its decisions.
type Kind = "ads" | "popunder" | "tracking" | "infrastructure" | "ignore";
type Decision = { name: string; scope: "registrable" | "host"; kind: Kind; status: "listed" | "rejected" | "withdrawn";
  decided_at: string; note: string | null; origin: "person" | "auto"; confidence: number | null;
  audit_verdict: "right" | "wrong" | null };
type SiteCheck = { site: string; result: string; why?: string; text_kept?: number; links_kept?: number;
  requests_blocked?: number };
type Judgement = { status: "probing" | "judged" | "failed"; created_at: string;
  outcome: "listed" | "rejected" | "held" | "skipped" | null; breakage: "ok" | "broken" | "inconclusive" | null;
  ads_txt_sites: number | null; ai_kind: string | null; ai_confidence: number | null; ai_reason: string | null;
  error: string | null; sites: SiteCheck[] };
type Row = { name: string; sites: number; turkish_sites: number; hosts: number; kinds: string[]; examples: string[];
  candidate: boolean; reason: "decided" | "never_list" | "infrastructure" | "quiet" | null; decisions: Decision[];
  judgement: Judgement | null };
type Data = { days: number; since: string; turkish_only: boolean; min_sites: number; sites: number;
  turkish_sites: number; names: number; candidates: number; lists_published: boolean; auto: boolean;
  audit_left: number; rows: Row[] };
type AuditRow = Decision & { evidence: Record<string, unknown>; judgement: Judgement | null };
type Audit = { weekly: number; done_this_week: number; automatic: number; audited: number; right: number;
  wrong: number; rows: AuditRow[] };
type View = "candidates" | "all" | "decided" | "audit";

const MIN_SITES = [1, 3, 5, 10, 25, 100];
const KINDS: { kind: Kind; en: string; tr: string; listed: boolean }[] = [
  { kind: "ads", en: "Ad", tr: "Reklam", listed: true },
  { kind: "popunder", en: "Pop-under", tr: "Pop-under", listed: true },
  { kind: "tracking", en: "Tracker", tr: "İzleyici", listed: true },
  { kind: "infrastructure", en: "Infrastructure", tr: "Altyapı", listed: false },
  { kind: "ignore", en: "Ignore", tr: "Yok say", listed: false },
];

function download(data: Data) {
  const lines = ["name\tsites\tturkish_sites\thosts\tkinds\texamples\tcandidate\tdecisions",
    ...data.rows.map((r) => [r.name, r.sites, r.turkish_sites, r.hosts, r.kinds.join(","), r.examples.join(" "),
      r.candidate ? "yes" : "", r.decisions.map((d) => `${d.name}:${d.kind}:${d.status}`).join(" ")].join("\t"))];
  const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/tab-separated-values" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `outside-hosts-${data.days}d${data.turkish_only ? "-tr" : ""}-min${data.min_sites}.tsv`;
  a.click();
  URL.revokeObjectURL(url);
}

function Decide({ api, row, onDone }: { api: string; row: Row; onDone: (msg: string) => void }) {
  const t = useT();
  // the whole name by default; a host under it for names that also serve content (mc.yandex.ru)
  const [target, setTarget] = useState(row.name);
  const [busy, setBusy] = useState(false);
  const choices = [row.name, ...row.examples.filter((h) => h !== row.name)];
  const decide = async (kind: Kind) => {
    setBusy(true);
    const r = await call(api, "/api/v1/admin/adtech/decide", { method: "POST", body: JSON.stringify({ name: target, kind }) });
    setBusy(false);
    onDone(r.ok ? "" : `${target}: ${r.message}`);
  };
  return (
    <div className="row small">
      {choices.length > 1 && (
        <select value={target} aria-label={t("Name to decide on", "Karar verilecek ad")} onChange={(e) => setTarget(e.target.value)}>
          {choices.map((h) => <option key={h} value={h}>{h === row.name ? t(`${h} (whole name)`, `${h} (tüm ad)`) : h}</option>)}
        </select>)}
      {KINDS.map((k) => (
        <button key={k.kind} className={k.listed ? "" : "secondary"} disabled={busy}
          title={k.listed ? t("Goes on the lists", "Listeye girer") : t("Never listed", "Hiç listelenmez")}
          onClick={() => void decide(k.kind)}>{t(k.en, k.tr)}</button>))}
    </div>
  );
}

function Decided({ api, d, onDone }: { api: string; d: Decision; onDone: (msg: string) => void }) {
  const t = useT();
  const label = KINDS.find((k) => k.kind === d.kind);
  const post = async (path: string, confirmText: string) => {
    if (!window.confirm(confirmText)) return;
    const r = await call(api, path, { method: "POST", body: JSON.stringify({ name: d.name }) });
    onDone(r.ok ? "" : `${d.name}: ${r.message}`);
  };
  const badge = d.status === "listed" ? "ok" : d.status === "withdrawn" ? "danger" : "";
  return (
    <div className="row small">
      <span className="mono">{d.name}</span>
      <span className={`badge ${badge}`}>{label ? t(label.en, label.tr) : d.kind} · {
        d.status === "listed" ? t("listed", "listede") : d.status === "withdrawn" ? t("withdrawn", "geri çekildi")
          : t("never listed", "listelenmez")}</span>
      <span className="badge">{d.origin === "auto"
        ? t(`automatic ${pct(d.confidence)}`, `otomatik ${pct(d.confidence)}`) : t("person", "insan")}</span>
      {d.audit_verdict && <span className={`badge ${d.audit_verdict === "right" ? "ok" : "danger"}`}>
        {d.audit_verdict === "right" ? t("audited: right", "denetim: doğru") : t("audited: wrong", "denetim: yanlış")}</span>}
      {d.note && <span className="muted">{d.note}</span>}
      {d.status === "listed" && (
        <button className="secondary" onClick={() => void post("/api/v1/admin/adtech/withdraw",
          t(`Take ${d.name} off the lists?`, `${d.name} listeden çıkarılsın mı?`))}>{t("Withdraw", "Geri çek")}</button>)}
      <button className="secondary" onClick={() => void post("/api/v1/admin/adtech/undecide",
        t(`Forget the decision on ${d.name}? It becomes a candidate again.`,
          `${d.name} kararı silinsin mi? Yeniden aday olur.`))}>{t("Undo", "Kararı sil")}</button>
    </div>
  );
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "" : `%${Math.round(v * 100)}`);

function JudgementLine({ j }: { j: Judgement }) {
  const t = useT();
  if (j.status === "probing") return <div className="muted small">{t("Being checked automatically…", "Otomatik inceleniyor…")}</div>;
  if (j.status === "failed") return <div className="muted small">{t(`Automatic check failed (${j.error}); tried again tomorrow.`,
    `Otomatik inceleme başarısız (${j.error}); yarın yeniden denenir.`)}</div>;
  const parts = [
    j.ai_kind && t(`model: ${j.ai_kind} ${pct(j.ai_confidence)}`, `model: ${j.ai_kind} ${pct(j.ai_confidence)}`),
    j.breakage && t(`breakage test: ${j.breakage}`, `bozulma testi: ${{ ok: "sorunsuz", broken: "bozuyor", inconclusive: "belirsiz" }[j.breakage]}`),
    j.ads_txt_sites !== null && `ads.txt: ${j.ads_txt_sites}`,
  ].filter(Boolean).join(" · ");
  const held = j.outcome === "held" ? t(" — left open, looked at again in 30 days", " — bekletildi, 30 gün sonra yeniden bakılır") : "";
  return (
    <div className="muted small" title={j.sites.map((x) => `${x.site}: ${x.result}${x.why ? ` (${x.why})` : ""}`).join("\n")}>
      {parts}{held}{j.error ? ` (${j.error})` : ""}{j.ai_reason ? <><br />{j.ai_reason}</> : null}
    </div>
  );
}

function AuditView({ api }: { api: string }) {
  const t = useT();
  const [data, setData] = useState<Audit | null>(null);
  const [msg, setMsg] = useState("");
  const [fix, setFix] = useState<Record<string, string>>({});
  const load = useCallback(async () => {
    const r = await call<Audit>(api, "/api/v1/admin/adtech/audit");
    if (r.ok) setData(r.data); else setMsg(`${r.message} (${r.code})`);
  }, [api]);
  useEffect(() => { void load(); }, [load]);
  const verdict = async (name: string, v: "right" | "wrong") => {
    const kind = v === "wrong" ? fix[name] || null : null;
    const r = await call(api, "/api/v1/admin/adtech/audit",
      { method: "POST", body: JSON.stringify({ name, verdict: v, kind }) });
    setMsg(r.ok ? "" : `${name}: ${r.message}`);
    void load();
  };
  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;
  const accuracy = data.audited ? Math.round((100 * data.right) / data.audited) : null;
  return (
    <div className="stack">
      {msg && <div className="notice error">{msg}</div>}
      <p className="muted">
        {t(`A random sample of the automatic decisions, ${data.weekly} a week. This week: ${data.done_this_week} done. `,
          `Otomatik kararlardan rastgele bir örnek, haftada ${data.weekly} tane. Bu hafta: ${data.done_this_week} tamam. `)}
        {t(`${data.automatic} automatic decisions in all; ${data.audited} audited`, `Toplam ${data.automatic} otomatik karar; ${data.audited} denetlendi`)}
        {accuracy !== null && t(`, ${accuracy}% right.`, `, %${accuracy} doğru.`)}
      </p>
      {data.rows.length === 0 ? (
        <div className="notice">{t("Nothing left to audit this week.", "Bu hafta denetlenecek karar kalmadı.")}</div>
      ) : (
        <div className="panel"><table>
          <thead><tr><th>{t("Name", "Ad")}</th><th>{t("Automatic decision", "Otomatik karar")}</th>
            <th>{t("Evidence", "Kanıt")}</th><th>{t("Verdict", "Değerlendirme")}</th></tr></thead>
          <tbody>{data.rows.map((d) => {
            const label = KINDS.find((k) => k.kind === d.kind);
            const hosts = (d.evidence.hosts as string[] | undefined) ?? [];
            return (
              <tr key={d.name}>
                <td><span className="mono">{d.name}</span><br /><span className="mono muted small">{hosts.join(" ")}</span></td>
                <td>{label ? t(label.en, label.tr) : d.kind} {pct(d.confidence)}
                  <div className="muted small">{d.judgement?.ai_reason}</div></td>
                <td className="small">
                  {t(`${d.evidence.turkish_sites ?? "?"} Turkish sites`, `${d.evidence.turkish_sites ?? "?"} Türk sitesi`)}
                  {" · "}{((d.evidence.kinds as string[] | undefined) ?? []).join(", ")}
                  {d.judgement && <>
                    <br />ads.txt: {d.judgement.ads_txt_sites ?? "?"}
                    {d.judgement.sites.map((x) => (
                      <div key={x.site} className="muted mono">{x.site}: {x.result}
                        {x.text_kept !== undefined ? ` · ${t("text", "metin")} ${pct(x.text_kept)} · ${t("links", "bağlantı")} ${pct(x.links_kept)}` : ""}
                        {x.why ? ` (${x.why})` : ""}</div>))}
                  </>}
                </td>
                <td>
                  <div className="row small">
                    <button onClick={() => void verdict(d.name, "right")}>{t("Right", "Doğru")}</button>
                    <select value={fix[d.name] ?? ""} aria-label={t("The right decision", "Doğru karar")}
                      onChange={(e) => setFix({ ...fix, [d.name]: e.target.value })}>
                      <option value="">{d.status === "listed" ? t("take it off the list", "listeden çıkar") : t("leave it", "olduğu gibi kalsın")}</option>
                      {KINDS.filter((k) => k.kind !== d.kind).map((k) => <option key={k.kind} value={k.kind}>{t(k.en, k.tr)}</option>)}
                    </select>
                    <button className="secondary" onClick={() => void verdict(d.name, "wrong")}>{t("Wrong", "Yanlış")}</button>
                  </div>
                </td>
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
    </div>
  );
}

function reasonText(t: ReturnType<typeof useT>, r: Row): string {
  switch (r.reason) {
    case "never_list": return t("never listed whole (would break pages); pick one host", "tümü listelenmez (siteleri bozar); tek host seçin");
    case "infrastructure": return t("Cat-Egory classifies it as infrastructure", "Cat-Egory altyapı olarak sınıflandırıyor");
    case "quiet": return t("fonts and styles only", "yalnız yazı tipi ve stil");
    default: return "";
  }
}

function ViewTable({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const [days, setDays] = useState(30);
  const [minSites, setMinSites] = useState<number | null>(null);  // null: the server's candidate floor
  const [turkish, setTurkish] = useState(true);
  const [view, setView] = useState<View>("candidates");
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState("");
  const n = (v: number) => v.toLocaleString(intl(locale));

  const load = useCallback(async () => {
    const floor = minSites === null ? "" : `&min_sites=${minSites}`;
    const shown = view === "audit" ? "candidates" : view;  // the audit has its own table; this keeps the counts
    const r = await call<Data>(api, `/api/v1/admin/adtech/review?days=${days}${floor}&turkish=${turkish}&view=${shown}&limit=500`);
    if (r.ok) setData(r.data); else setMsg(`${r.message} (${r.code})`);
  }, [api, days, minSites, turkish, view]);
  useEffect(() => { void load(); }, [load]);
  const done = (m: string) => { setMsg(m); void load(); };

  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;
  const picker = (
    <select value={view} aria-label={t("Show", "Göster")} onChange={(e) => setView(e.target.value as View)}>
      <option value="candidates">{t("Candidates", "Adaylar")}</option>
      <option value="decided">{t("Decided", "Karar verilenler")}</option>
      <option value="all">{t("All names", "Tüm adlar")}</option>
      <option value="audit">{t(`Weekly audit (${data.audit_left})`, `Haftalık denetim (${data.audit_left})`)}</option>
    </select>);
  if (view === "audit") return <div className="stack"><div className="row">{picker}</div><AuditView api={api} /></div>;
  return (
    <div className="stack">
      <div className="row">
        {picker}
        <select value={days} aria-label={t("Period", "Dönem")} onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 14, 30, 90].map((d) => <option key={d} value={d}>{t(`Last ${d} days`, `Son ${d} gün`)}</option>)}
        </select>
        <select value={minSites ?? data.min_sites} aria-label={t("Minimum sites", "En az site")}
          onChange={(e) => setMinSites(Number(e.target.value))}>
          {[...new Set([...MIN_SITES, data.min_sites])].sort((a, b) => a - b).map((m) =>
            <option key={m} value={m}>{t(`On ≥ ${m} sites`, `≥ ${m} sitede`)}</option>)}
        </select>
        <label><input type="checkbox" checked={turkish} onChange={(e) => setTurkish(e.target.checked)} />{" "}
          {t("Turkish sites only", "Yalnız Türk siteleri")}</label>
        {data.rows.length > 0 && (
          <button className="secondary" onClick={() => download(data)}>{t("Download TSV", "TSV indir")}</button>)}
      </div>
      {msg && <div className="notice error">{msg}</div>}

      <div className="panel"><table>
        <tbody>
          <tr><td>{t("Sites measured", "Ölçülen site")}</td><td className="num">{n(data.sites)}</td></tr>
          <tr><td>{t("Of those Turkish (.tr or CrUX Türkiye)", "Bunlardan Türk (.tr ya da CrUX Türkiye)")}</td>
            <td className="num">{n(data.turkish_sites)}</td></tr>
          <tr><td>{t("Distinct outside names", "Farklı dış alan adı")}</td><td className="num">{n(data.names)}</td></tr>
          <tr><td>{t("Waiting for a decision", "Karar bekleyen aday")}</td><td className="num">{n(data.candidates)}</td></tr>
          <tr><td>{t("Automatic decisions to audit this week", "Bu hafta denetlenecek otomatik karar")}</td>
            <td className="num">{n(data.audit_left)}</td></tr>
        </tbody>
      </table></div>
      <p className="muted">
        {t(`Since ${data.since}. A candidate is loaded by at least ${data.min_sites} sites with a script, frame, request or pixel. `,
          `${data.since} tarihinden beri. Aday: en az ${data.min_sites} sitede betik, çerçeve, istek ya da piksel olarak yüklenen ad. `)}
        {data.auto
          ? t("Candidates are checked automatically, a few every hour: a model judges, and a name is listed only if opening Turkish sites without it breaks none. You can decide over it at any time. ",
            "Adaylar her saat birkaç tane otomatik incelenir: model karar verir, bir ad ancak Türk siteleri o ad olmadan açıldığında hiçbiri bozulmuyorsa listeye girer. İstediğiniz an kararı değiştirebilirsiniz. ")
          : t("The automatic check is off (CATEGORY_ADTECH_AUTO). ", "Otomatik inceleme kapalı (CATEGORY_ADTECH_AUTO). ")}
        {data.lists_published
          ? t("Decisions reach tr-ads, tr-trackers and profile-dns within the hour.",
            "Kararlar bir saat içinde tr-ads, tr-trackers ve profile-dns listelerine yansır.")
          : t("The lists are not published yet (CATEGORY_ADTECH_LISTS); decisions are kept.",
            "Listeler henüz yayımlanmıyor (CATEGORY_ADTECH_LISTS); kararlar saklanır.")}
      </p>

      {data.rows.length === 0 ? (
        <div className="notice">{view === "candidates"
          ? t("No candidate waits for a decision.", "Karar bekleyen aday yok.")
          : t("No outside name reaches this many sites yet.", "Bu kadar sitede görülen bir dış alan adı henüz yok.")}</div>
      ) : (
        <div className="panel"><table>
          <thead><tr><th>{t("Name", "Ad")}</th><th className="num">{t("Sites", "Site")}</th>
            <th className="num">{t("Turkish", "Türk")}</th>
            <th>{t("Request types", "İstek türleri")}</th><th>{t("Decision", "Karar")}</th></tr></thead>
          <tbody>{data.rows.map((r) => (
            <tr key={r.name}>
              <td><span className="mono">{r.name}</span><br />
                <span className="mono muted small">{r.examples.join(" ")}{r.hosts > r.examples.length ? " …" : ""}</span></td>
              <td className="num">{n(r.sites)}</td><td className="num">{n(r.turkish_sites)}</td>
              <td className="muted">{r.kinds.join(", ")}</td>
              <td>
                {r.decisions.map((d) => <Decided key={d.name} api={api} d={d} onDone={done} />)}
                {r.reason && r.reason !== "decided" && <div className="muted small">{reasonText(t, r)}</div>}
                {r.candidate && r.judgement && <JudgementLine j={r.judgement} />}
                <Decide key={`${r.name}-${r.decisions.length}`} api={api} row={r} onDone={done} />
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </div>
  );
}

export default function OutsideHosts({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <ViewTable api={api} />}</KeyGate>;
}
