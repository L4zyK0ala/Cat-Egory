"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { intl } from "@/lib/i18n";
import { CatCheck } from "./CatScene";
import { Ring } from "./Charts";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";

// The outside names Türkiye's sites load (backend/app/third_party.py) and the decisions that turn them into the
// Türkiye ad and tracker lists (backend/app/adtech.py). The automatic pipeline (backend/app/adtech_auto.py) decides
// most names. The page says first what is left for a person: the weekly audit, one question at a time, and a look at
// the names on the lists that touch the most sites.
type Kind = "ads" | "popunder" | "tracking" | "infrastructure" | "ignore";
type Decision = { name: string; scope: "registrable" | "host" | "hosts"; kind: Kind; status: "listed" | "rejected" | "withdrawn";
  decided_at: string; note: string | null; origin: "person" | "auto"; confidence: number | null;
  audit_verdict: "right" | "wrong" | null; blocks: string[] };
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
  turkish_sites: number; names: number; candidates: number; decided: { ads: number; tracking: number; never: number; withdrawn: number };
  lists_published: boolean; auto: boolean; audit_left: number; rows: Row[] };
type AuditRow = Decision & { evidence: Record<string, unknown>; judgement: Judgement | null };
type Audit = { weekly: number; done_this_week: number; automatic: number; audited: number; right: number;
  wrong: number; rows: AuditRow[] };
type View = "audit" | "listed" | "candidates" | "never" | "all";

const MIN_SITES = [1, 3, 5, 10, 25, 100];
const PAGE = 25;
const KINDS: { kind: Kind; en: string; tr: string; listed: boolean; whatEn: string; whatTr: string }[] = [
  { kind: "ads", en: "Ad", tr: "Reklam", listed: true, whatEn: "Serves or sells ads. Blocked by the ad list.", whatTr: "Reklam gösterir ya da satar. Reklam listesiyle engellenir." },
  { kind: "popunder", en: "Pop-under", tr: "Pop-under", listed: true, whatEn: "Opens windows by itself. Blocked by the ad list.", whatTr: "Kendiliğinden pencere açar. Reklam listesiyle engellenir." },
  { kind: "tracking", en: "Tracker", tr: "İzleyici", listed: true, whatEn: "Measures or follows visitors. Blocked by the tracker list.", whatTr: "Ziyaretçiyi ölçer ya da izler. İzleyici listesiyle engellenir." },
  { kind: "infrastructure", en: "Infrastructure", tr: "Altyapı", listed: false, whatEn: "Sites need it: images, fonts, payment, chat. Never blocked.", whatTr: "Siteye gerekir: resim, yazı tipi, ödeme, sohbet. Hiç engellenmez." },
  { kind: "ignore", en: "Ignore", tr: "Yok say", listed: false, whatEn: "Neither fits, or it is not worth it. Never blocked, not asked again.", whatTr: "Hiçbiri uymuyor ya da uğraşmaya değmez. Engellenmez, bir daha sorulmaz." },
];
const kindOf = (k: string) => KINDS.find((x) => x.kind === k);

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

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "" : `%${Math.round(v * 100)}`);

type T = ReturnType<typeof useT>;
// The backend (adtech_auto.py) writes its errors and site checks in English; these are the ones it can write.
const AI_KINDS: Record<string, { en: string; tr: string }> = {
  ads: { en: "ads", tr: "reklam" }, popunder: { en: "pop-under", tr: "pop-under" },
  tracking: { en: "tracking", tr: "izleyici" }, infrastructure: { en: "infrastructure", tr: "altyapı" },
  unknown: { en: "unknown", tr: "bilinmiyor" },
};
const kindText = (t: T, k: string) => (AI_KINDS[k] ? t(AI_KINDS[k].en, AI_KINDS[k].tr) : k);

// crawler/probe.py and crawler/browser.py codes; anything else (an exception's class name) is shown as it is
const PROBE_ERRORS: Record<string, string> = {
  timeout: "zaman aşımı", "no sites": "site sonucu yok", "no page": "sayfa yok", no_response: "cevap yok",
  dns_failure: "DNS çözülemedi", connection_failed: "bağlantı kurulamadı", tls_error: "TLS hatası",
  too_many_redirects: "çok fazla yönlendirme", navigation_error: "sayfaya gidilemedi", aborted: "yükleme iptal edildi",
  page_crashed: "sayfa çöktü", browser_crashed: "tarayıcı çöktü", download_refused: "indirme reddedildi",
};

function errorText(t: T, e: string | null | undefined): string {
  if (!e) return "";
  const rest = (prefix: string) => e.slice(prefix.length).trim();
  if (e === "lost: the crawler never answered") return t(e, "tarayıcı cevap vermedi");
  if (e === "too few recent Turkish sites to test") return t(e, "son 7 günde deneyecek yeterli Türk sitesi yok");
  if (e === "no model configured") return t(e, "model ayarlı değil");
  if (e.startsWith("probe:")) return t(e, `inceleme hatası: ${PROBE_ERRORS[rest("probe:")] ?? rest("probe:")}`);
  if (e.startsWith("own page aims text at a model:"))
    return t(e, `adın kendi sayfası modele yönelik metin içeriyor: ${rest("own page aims text at a model:")}`);
  if (e.startsWith("model:")) return t(e, `model hatası: ${rest("model:")}`);
  if (e.startsWith("answer:")) return t(e, `modelin cevabı okunamadı: ${rest("answer:")}`);
  return t(e, `karar kaydedilemedi: ${e}`);
}

const SITE_RESULTS: Record<string, string> = {
  ok: "sorunsuz", broken: "bozuyor", absent: "ad bu sefer yüklenmedi", untested: "denenemedi",
};

function whyText(t: T, w: string | undefined): string {
  if (!w) return "";
  if (w.startsWith("page failed:")) {
    const r = w.slice("page failed:".length).trim();
    return t(w, `sayfa açılmadı: ${PROBE_ERRORS[r] ?? r}`);
  }
  const fixed: Record<string, string> = {
    "landed on another host": "başka bir adrese gitti", "lost visible text": "görünür metin kayboldu",
    "lost links": "bağlantılar kayboldu",
  };
  return fixed[w] ? t(w, fixed[w]) : w;  // "HTTP 404" reads the same in both
}

const siteText = (t: T, x: SiteCheck) =>
  `${x.site}: ${SITE_RESULTS[x.result] ? t(x.result, SITE_RESULTS[x.result]) : x.result}${x.why ? ` (${whyText(t, x.why)})` : ""}`;

// "automatic: ads 0.95, breakage ok, ads.txt 2/3. <reason>" (adtech_auto.judge_result) and the audit's own notes
function noteText(t: T, n: string): string {
  const m = /^automatic: (\w+) ([\d.]+), breakage (\w+), ads\.txt (\d+)\/(\d+)\.\s*(.*)$/s.exec(n);
  if (m) {
    const breakage: Record<string, string> = { ok: "sorunsuz", broken: "bozuyor", inconclusive: "belirsiz" };
    return t(n, `otomatik: ${kindText(t, m[1])} %${Math.round(Number(m[2]) * 100)}, bozulma testi ${breakage[m[3]] ?? m[3]}, `
      + `ads.txt ${m[4]}/${m[5]}. ${m[6]}`.trimEnd());
  }
  const a = /^audit: the automatic (\w+) was wrong$/.exec(n);
  if (a) return t(n, `denetim: otomatik ${kindText(t, a[1])} kararı yanlıştı`);
  return n;
}

/** What each choice does, always one click away. */
function Glossary() {
  const t = useT();
  return (
    <details className="admin-how"><summary>{t("What does each choice do?", "Hangi seçenek ne yapar?")}</summary>
      <dl className="glossary">{KINDS.map((k) => (
        <div key={k.kind}><dt>{t(k.en, k.tr)}</dt><dd>{t(k.whatEn, k.whatTr)}</dd></div>))}</dl>
    </details>);
}

/** The breakage test in one sentence. */
function testText(t: T, j: Judgement | null): string {
  if (!j || !j.sites.length) return t("No site was tested.", "Denenen site yok.");
  const ok = j.sites.filter((x) => x.result === "ok").length, broken = j.sites.filter((x) => x.result === "broken").length;
  if (broken) return t(`Opened without it, ${broken} of ${j.sites.length} sites broke.`, `Engellenince denenen ${j.sites.length} siteden ${broken} tanesi bozuldu.`);
  if (!ok) return t("The test could not tell: no site asked for it that time.", "Deneme sonuç vermedi: o sırada hiçbir site bu adı yüklemedi.");
  return t(`Opened without it, ${ok} of ${j.sites.length} sites worked and none broke.`, `Engellenince denenen ${j.sites.length} siteden ${ok} tanesi sorunsuz açıldı, bozulan olmadı.`);
}

function SiteDots({ t, sites }: { t: T; sites: SiteCheck[] }) {
  return (
    <ul className="site-dots">{sites.map((x) => (
      <li key={x.site} className={x.result}><i aria-hidden="true" /><span className="mono">{x.site}</span>
        <span className="muted">{SITE_RESULTS[x.result] ? t(x.result, SITE_RESULTS[x.result]) : x.result}{x.why ? ` (${whyText(t, x.why)})` : ""}</span></li>))}
    </ul>);
}

const searchFor = (name: string) => `https://duckduckgo.com/?q=${encodeURIComponent(`${name} tracker OR ads`)}`;

// ----------------------------------------------------------------------------- the weekly audit, one question at a time

function AuditView({ api, onChange }: { api: string; onChange: () => void }) {
  const t = useT();
  const locale = useLocale();
  const [data, setData] = useState<Audit | null>(null);
  const [queue, setQueue] = useState<AuditRow[]>([]);
  const [asking, setAsking] = useState(false);  // "No" was pressed: what is it then?
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const n = (v: number) => v.toLocaleString(intl(locale));
  useEffect(() => {
    void call<Audit>(api, "/api/v1/admin/adtech/audit").then((r) => {
      if (r.ok) { setData(r.data); setQueue(r.data.rows); } else setMsg({ ok: false, text: `${r.message} (${r.code})` });
    });
  }, [api]);
  const d = queue[0];
  const next = useCallback(() => { setAsking(false); setQueue((q) => q.slice(1)); }, []);
  const answer = useCallback(async (verdict: "right" | "wrong", kind: Kind | null = null) => {
    if (!d || busy) return;
    setBusy(true);
    const r = await call(api, "/api/v1/admin/adtech/audit", { method: "POST", body: JSON.stringify({ name: d.name, verdict, kind }) });
    setBusy(false);
    if (!r.ok) { setMsg({ ok: false, text: `${d.name}: ${r.message}` }); return; }
    const k = kind && kindOf(kind);
    setMsg({ ok: true, text: `${d.name}: ${verdict === "right" ? t("decision confirmed", "karar onaylandı")
      : k ? t(`changed to ${k.en}`, `${k.tr} olarak değiştirildi`) : d.status === "listed" ? t("taken off the list", "listeden çıkarıldı") : t("marked as wrong", "yanlış olarak işaretlendi")}` });
    setData((x) => x && { ...x, done_this_week: x.done_this_week + 1, audited: x.audited + 1, right: x.right + (verdict === "right" ? 1 : 0),
                          wrong: x.wrong + (verdict === "wrong" ? 1 : 0) });
    next(); onChange();
  }, [api, busy, d, next, onChange, t]);
  const skip = useCallback(() => { setAsking(false); setMsg(null); setQueue((q) => (q.length > 1 ? [...q.slice(1), q[0]] : q)); }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) || !d) return;
      const k = e.key.toLowerCase();
      if (k === "e") { e.preventDefault(); void answer("right"); }
      else if (k === "h") { e.preventDefault(); setAsking(true); }
      else if (k === "g") { e.preventDefault(); skip(); }
      else if (e.key === "Escape") setAsking(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [answer, d, skip]);

  if (!data) return <p className="muted">{msg?.text || t("Loading…", "Yükleniyor…")}</p>;
  const all = data.done_this_week + queue.length;
  const status = <div className="audit-status" role="status">{msg && <span className={msg.ok ? "ok" : "error"}>{msg.text}</span>}</div>;
  if (!d) return (
    <div className="panel audit-done">
      <CatCheck />
      <div><h2>{t("This week's audit is done", "Bu haftanın denetimi tamam")}</h2>
        <p className="muted">{data.audited ? t(`Of ${n(data.audited)} automatic decisions people checked so far, ${n(data.right)} were right. The next sample comes on Monday.`,
                                               `Bugüne kadar denetlenen ${n(data.audited)} otomatik kararın ${n(data.right)} tanesi doğru çıktı. Yeni örnek pazartesi gelir.`)
          : t("There is no automatic decision to check yet.", "Denetlenecek otomatik karar henüz yok.")}</p>{status}</div>
    </div>);
  const k = kindOf(d.kind);
  const listed = d.status === "listed";
  const hosts = (d.evidence.hosts as string[] | undefined) ?? [];
  const sites = Number(d.evidence.turkish_sites ?? 0);
  return (
    <div className="stack">
      <div className="audit-top">
        <div className="audit-progress" role="img" aria-label={t(`${data.done_this_week} of ${all} done`, `${all} karardan ${data.done_this_week} tanesi tamam`)}>
          {Array.from({ length: all }, (_, i) => <i key={i} className={i < data.done_this_week ? "done" : i === data.done_this_week ? "now" : ""} />)}</div>
        <span className="muted">{t(`Question ${data.done_this_week + 1} of ${all}`, `Soru ${data.done_this_week + 1} / ${all}`)}</span>
        {status}
      </div>
      <div className="panel audit-card" key={d.name}>
        <div className="audit-q">
          <p className="audit-kind"><span className={`badge ${listed ? "danger" : "ok"}`}>{listed ? t("Being blocked", "Engelleniyor") : t("Not blocked", "Engellenmiyor")}</span></p>
          <h2><span className="mono">{d.name}</span></h2>
          <p className="audit-ask">{listed
            ? t(`The AI says this is ${d.kind === "tracking" ? "a tracker" : d.kind === "ads" ? "an ad network" : "a pop-under network"}, so the lists block it. Is that right?`,
                `Yapay zekâ bunun ${d.kind === "tracking" ? "bir izleyici" : d.kind === "ads" ? "bir reklam ağı" : "bir pop-under ağı"} olduğunu söylüyor; bu yüzden listeler engelliyor. Doğru mu?`)
            : t("The AI says sites need this to work, so it is never blocked. Is that right?",
                "Yapay zekâ sitelerin çalışmak için buna ihtiyacı olduğunu söylüyor; bu yüzden hiç engellenmiyor. Doğru mu?")}</p>
          {!asking ? (
            <div className="audit-answers">
              <button disabled={busy} onClick={() => void answer("right")}>{t("Yes, right", "Evet, doğru")} <kbd>E</kbd></button>
              <button className="secondary" disabled={busy} onClick={() => setAsking(true)}>{t("No, wrong", "Hayır, yanlış")} <kbd>H</kbd></button>
              <button className="secondary" disabled={busy || queue.length < 2} onClick={skip}>{t("Not sure, later", "Emin değilim, sonra")} <kbd>G</kbd></button>
            </div>
          ) : (
            <div className="audit-fix">
              <b>{t("What is it then?", "Peki doğrusu ne?")}</b>
              {listed && <button className="secondary" disabled={busy} onClick={() => void answer("wrong")}>
                <b>{t("Just take it off the list", "Yalnız listeden çıkar")}</b><span>{t("If you do not know what it is", "Ne olduğunu bilmiyorsanız")}</span></button>}
              {KINDS.filter((x) => x.kind !== d.kind).map((x) => (
                <button key={x.kind} className="secondary" disabled={busy} onClick={() => void answer("wrong", x.kind)}>
                  <b>{t(x.en, x.tr)}</b><span>{t(x.whatEn, x.whatTr)}</span></button>))}
              <button className="link" onClick={() => setAsking(false)}>{t("Back", "Vazgeç")}</button>
            </div>
          )}
        </div>
        <div className="audit-why">
          <h3>{t("What we know", "Elimizdeki bilgiler")}</h3>
          <dl>
            <div><dt>{t("Used by", "Kullanan")}</dt><dd>{t(`${n(sites)} Turkish sites`, `${n(sites)} Türk sitesi`)}</dd></div>
            {listed && <div><dt>{t("Blocked", "Engellenen")}</dt><dd className="mono">{d.blocks.slice(0, 5).join(", ")}{d.blocks.length > 5 ? ` +${d.blocks.length - 5}` : ""}</dd></div>}
            {!listed && hosts.length > 0 && <div><dt>{t("Seen as", "Görülen adlar")}</dt><dd className="mono">{hosts.slice(0, 5).join(", ")}{hosts.length > 5 ? " …" : ""}</dd></div>}
            <div><dt>{t("If blocked", "Engellenince")}</dt><dd>{testText(t, d.judgement)}</dd></div>
            <div><dt>{t("AI's certainty", "Yapay zekânın güveni")}</dt><dd>{pct(d.confidence)}{k ? ` · ${t(k.en, k.tr)}` : ""}</dd></div>
            {d.judgement?.ai_reason && <div><dt>{t("Its reason", "Gerekçesi")}</dt><dd lang="en">{d.judgement.ai_reason}</dd></div>}
          </dl>
          <p className="audit-links"><a href={searchFor(d.name)} target="_blank" rel="noopener noreferrer">{t("Look it up on the web ↗", "Web'de araştır ↗")}</a></p>
          {d.judgement && d.judgement.sites.length > 0 && (
            <details className="admin-how"><summary>{t("Sites it was tested on", "Denenen siteler")}</summary><SiteDots t={t} sites={d.judgement.sites} /></details>)}
        </div>
      </div>
      <p className="muted audit-hint">{t("Rule of thumb: would a visitor miss anything if this name were gone? If only ads or measuring stop, it belongs on the lists. If a video, a chat, a payment or the page itself stops, it does not.",
        "Kısa yol: bu ad ortadan kalksa ziyaretçi bir şeyin eksikliğini duyar mı? Yalnız reklam ya da ölçüm duruyorsa listede olmalı. Video, sohbet, ödeme ya da sayfanın kendisi duruyorsa olmamalı.")}</p>
    </div>
  );
}

// ----------------------------------------------------------------------------- one name of the tables

/** The five choices for a name, or for one host under it. */
function Choose({ api, row, suggested, onDone, onClose }: { api: string; row: Row; suggested?: Kind; onDone: (msg: string, ok: boolean) => void; onClose: () => void }) {
  const t = useT();
  const [target, setTarget] = useState(row.name);
  const [busy, setBusy] = useState(false);
  const choices = [row.name, ...row.examples.filter((h) => h !== row.name)];
  const decide = async (kind: Kind) => {
    setBusy(true);
    const r = await call(api, "/api/v1/admin/adtech/decide", { method: "POST", body: JSON.stringify({ name: target, kind }) });
    setBusy(false);
    const k = kindOf(kind)!;
    onDone(r.ok ? `${target}: ${t(k.en, k.tr)}` : `${target}: ${r.message}`, r.ok);
  };
  return (
    <div className="choose">
      {choices.length > 1 && (
        <label>{t("Decide on", "Neye karar veriyorsunuz")}{" "}
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            {choices.map((h) => <option key={h} value={h}>{h === row.name ? t(`${h} and everything under it`, `${h} ve altındaki her şey`) : t(`only ${h}`, `yalnız ${h}`)}</option>)}
          </select></label>)}
      <div className="choose-kinds">{KINDS.map((k) => (
        <button key={k.kind} className={`secondary${k.kind === suggested ? " suggested" : ""}`} disabled={busy} onClick={() => void decide(k.kind)}>
          <b>{t(k.en, k.tr)}{k.kind === suggested && <small> · {t("the AI's guess", "yapay zekânın tahmini")}</small>}</b><span>{t(k.whatEn, k.whatTr)}</span></button>))}
      </div>
      <button className="link" onClick={onClose}>{t("Close", "Kapat")}</button>
    </div>
  );
}

/** Why the pipeline left a candidate open, in one plain sentence. */
function heldText(t: T, j: Judgement | null): string {
  if (!j) return t("Not looked at yet; its turn comes by itself.", "Henüz incelenmedi; sırası kendiliğinden gelir.");
  if (j.status === "probing") return t("Being tested right now.", "Şu an deneniyor.");
  if (j.status === "failed") return t(`The test failed (${j.error}); it is tried again tomorrow.`, `Deneme başarısız oldu (${errorText(t, j.error)}); yarın yeniden denenir.`);
  if (j.error) return errorText(t, j.error);
  if (j.ai_kind === "unknown") return t("The AI does not know what this is.", "Yapay zekâ bunun ne olduğunu bilmiyor.");
  const guess = kindText(t, j.ai_kind ?? "");
  if ((j.ai_confidence ?? 0) < 0.9) return t(`The AI guesses "${guess}" but is only ${pct(j.ai_confidence)} sure; 90% is needed.`,
                                             `Yapay zekânın tahmini "${guess}", ama yalnızca ${pct(j.ai_confidence)} emin; en az %90 gerekiyor.`);
  if (j.breakage === "broken") return t(`The AI says "${guess}", but a site broke without it.`, `Yapay zekâ "${guess}" diyor, ama engellenince bir site bozuldu.`);
  return t(`The AI says "${guess}", but the test could not confirm it.`, `Yapay zekâ "${guess}" diyor, ama deneme bunu doğrulayamadı.`);
}

function NameRow({ api, row, max, onDone }: { api: string; row: Row; max: number; onDone: (msg: string, ok: boolean) => void }) {
  const t = useT();
  const locale = useLocale();
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState<string | null>(null);  // the name about to be taken off the lists
  const j = row.judgement;
  const suggested = row.candidate && j?.ai_kind && kindOf(j.ai_kind) ? (j.ai_kind as Kind) : undefined;
  const post = async (path: string, name: string, done: string) => {
    const r = await call(api, path, { method: "POST", body: JSON.stringify({ name }) });
    onDone(r.ok ? `${name}: ${done}` : `${name}: ${r.message}`, r.ok);
  };
  const why = row.reason === "never_list" ? t("Blocking all of it would break sites, so only one host under it can be listed.", "Tamamı engellenirse siteler bozulur; yalnız altındaki tek bir ad listelenebilir.")
    : row.reason === "infrastructure" ? t("Cat-Egory classifies it as infrastructure.", "Cat-Egory bunu altyapı olarak sınıflandırıyor.")
    : row.reason === "quiet" ? t("Loaded only for fonts and styles.", "Yalnız yazı tipi ve stil için yükleniyor.") : row.candidate ? heldText(t, j) : "";
  return (
    <li className="name-row">
      <div className="name-main">
        <b className="mono">{row.name}</b>
        {row.decisions.map((d) => {
          const k = kindOf(d.kind);
          return (
            <div key={d.name} className="name-decision">
              <span className={`badge ${d.status === "listed" ? "danger" : d.status === "withdrawn" ? "pending" : "ok"}`}>
                {k ? t(k.en, k.tr) : d.kind} · {d.status === "listed" ? t("blocked", "engelleniyor") : d.status === "withdrawn" ? t("taken off", "listeden çıkarıldı") : t("never blocked", "engellenmiyor")}</span>
              <span className="muted">{d.origin === "auto" ? t(`decided automatically, ${pct(d.confidence)} sure`, `otomatik karar, ${pct(d.confidence)} emin`) : t("decided by a person", "insan kararı")}
                {d.audit_verdict === "right" && t(" · audited", " · denetlendi")}</span>
              {d.status === "listed" && <span className="name-blocks">{t("Blocks", "Engellenen")}: <span className="mono">{d.blocks.slice(0, 4).join(", ")}{d.blocks.length > 4 ? ` +${d.blocks.length - 4}` : ""}</span></span>}
              {d.note && <details className="admin-how"><summary>{t("Reason", "Gerekçe")}</summary><p className="muted">{noteText(t, d.note)}</p></details>}
            </div>);
        })}
        {why && <span className="muted">{why}</span>}
        {row.candidate && j?.ai_reason && <details className="admin-how"><summary>{t("What the AI saw", "Yapay zekâ ne gördü?")}</summary>
          <p className="muted" lang="en">{j.ai_reason}</p><SiteDots t={t} sites={j.sites} /></details>}
      </div>
      <div className="name-reach"><b>{row.turkish_sites.toLocaleString(intl(locale))}</b> <span className="muted">{t("Turkish sites", "Türk sitesi")}</span>
        <span className="bar-track" aria-hidden="true"><span style={{ width: `${Math.max(1, (row.turkish_sites / max) * 100)}%` }} /></span></div>
      <div className="name-actions">
        {row.decisions.filter((d) => d.status === "listed").map((d) => (
          <button key={d.name} className="secondary btn-sm" onClick={() => setSure(d.name)}>{t("Take off the list", "Listeden çıkar")}</button>))}
        <button className="secondary btn-sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{row.decisions.length ? t("Change", "Değiştir") : t("Decide", "Karar ver")}</button>
      </div>
      {sure && (
        <div className="name-more notice" role="alertdialog" aria-label={t("Confirm", "Onay")}>
          <span>{t(`${sure} will no longer be blocked. You can change this back at any time.`, `${sure} artık engellenmeyecek. İstediğiniz zaman geri alabilirsiniz.`)}</span>
          <button className="btn-sm" onClick={() => { setSure(null); void post("/api/v1/admin/adtech/withdraw", sure, t("taken off the list", "listeden çıkarıldı")); }}>{t("Take it off", "Çıkar")}</button>
          <button className="secondary btn-sm" onClick={() => setSure(null)}>{t("Cancel", "Vazgeç")}</button>
        </div>)}
      {open && <div className="name-more"><Choose api={api} row={row} suggested={suggested} onDone={(m, ok) => { setOpen(false); onDone(m, ok); }} onClose={() => setOpen(false)} />
        {row.decisions.map((d) => <button key={d.name} className="link" onClick={() => void post("/api/v1/admin/adtech/undecide", d.name, t("decision forgotten; it is a candidate again", "karar silindi; yeniden aday"))}>
          {t(`Forget the decision on ${d.name}`, `${d.name} kararını sil, yeniden aday olsun`)}</button>)}</div>}
    </li>
  );
}

// ----------------------------------------------------------------------------- the page

function Page({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const [days, setDays] = useState(30);
  const [minSites, setMinSites] = useState<number | null>(null);  // null: the server's candidate floor
  const [turkish, setTurkish] = useState(true);
  const [view, setView] = useState<View>("audit");
  const [find, setFind] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const n = (v: number) => v.toLocaleString(intl(locale));

  const load = useCallback(async () => {
    const floor = minSites === null ? "" : `&min_sites=${minSites}`;
    const r = await call<Data>(api, `/api/v1/admin/adtech/review?days=${days}${floor}&turkish=${turkish}&view=all&limit=2000`);
    if (r.ok) setData(r.data); else setMsg({ ok: false, text: `${r.message} (${r.code})` });
  }, [api, days, minSites, turkish]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { setShown(PAGE); }, [view, find]);
  useEffect(() => { setMsg(null); }, [view]);
  // an audit answer changes one number here; the long table is fetched again only when it is looked at
  const [stale, setStale] = useState(false);
  const audited = useCallback(() => { setStale(true); setData((d) => d && { ...d, audit_left: Math.max(0, d.audit_left - 1) }); }, []);
  useEffect(() => { if (stale && view !== "audit") { setStale(false); void load(); } }, [load, stale, view]);
  const done = (text: string, ok: boolean) => { setMsg({ ok, text }); void load(); };

  const rows = useMemo(() => {
    const q = find.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => (view === "all" || (view === "candidates" && r.candidate)
      || (view === "listed" && r.decisions.some((d) => d.status === "listed"))
      || (view === "never" && r.decisions.some((d) => d.status !== "listed")))
      && (!q || r.name.includes(q) || r.examples.some((e) => e.includes(q))));
  }, [data, view, find]);

  if (!data) return <p className="muted">{msg?.text || t("Loading…", "Yükleniyor…")}</p>;
  const onLists = data.decided.ads + data.decided.tracking;
  const VIEWS: [View, string][] = [["audit", `${t("Weekly audit", "Haftalık denetim")} (${n(data.audit_left)})`], ["listed", `${t("Blocked", "Engellenenler")} (${n(onLists)})`],
    ["candidates", `${t("Undecided", "Kararsız kalanlar")} (${n(data.candidates)})`], ["never", t("Not blocked", "Engellenmeyenler")], ["all", t("All names", "Tüm adlar")]];
  const HELP: Record<View, string> = {
    audit: "",
    listed: t("On the lists, the most used first. A mistake here touches the most sites, so the top of this list is worth a look. Take a name off if blocking it would break something people need.",
              "Listelerde olan adlar, en çok kullanılan üstte. Buradaki bir hata en çok siteyi etkiler; bu yüzden listenin başına bakmaya değer. Engellenmesi insanların ihtiyaç duyduğu bir şeyi bozacaksa listeden çıkarın."),
    candidates: t("You do not have to do anything here. The pipeline was not sure about these and tries again by itself. Decide only on names you know.",
                  "Burada bir şey yapmanız gerekmiyor. Sistem bu adlardan emin olamadı ve kendiliğinden yeniden dener. Yalnızca bildiğiniz adlara karar verin."),
    never: t("Decided and not blocked: what sites need, what was ignored, and names taken off the lists.", "Karar verilmiş ve engellenmeyen adlar: sitelerin ihtiyaç duydukları, yok sayılanlar ve listeden çıkarılanlar."),
    all: t("Every outside name on enough sites, decided or not.", "Yeterince sitede görülen her dış ad, kararı olsun olmasın."),
  };
  const auditTotal = 20;
  const auditDone = Math.max(0, auditTotal - data.audit_left);
  const max = Math.max(1, ...data.rows.map((r) => r.turkish_sites));
  return (
    <div className="stack">
      <section className="todo" aria-label={t("What is left for you", "Size kalan işler")}>
        <button type="button" className={`panel todo-card${view === "audit" ? " on" : ""}`} onClick={() => setView("audit")}>
          <Ring value={auditDone / auditTotal} text={`${auditDone}/${auditTotal}`} label={t("Audited this week", "Bu hafta denetlenen")} tone={data.audit_left ? "a" : "ok"} size={76} />
          <span><small>{t("Every week", "Her hafta")}</small><b>{t("Check 20 automatic decisions", "20 otomatik kararı denetle")}</b>
            <span className="muted">{data.audit_left ? t("Yes or no questions.", "Evet ya da hayır soruları; kısa sürer.") : t("Done for this week.", "Bu hafta tamam.")}</span></span></button>
        <button type="button" className={`panel todo-card${view === "listed" ? " on" : ""}`} onClick={() => setView("listed")}>
          <span className="todo-n">{n(onLists)}</span>
          <span><small>{data.lists_published ? t("Now and then", "Ara sıra") : t("Before publishing", "Yayından önce")}</small><b>{t("Look at the most used blocked names", "En çok kullanılan engellenenlere bak")}</b>
            <span className="muted">{t("Take off what would break sites.", "Siteleri bozacak olanı listeden çıkar.")}</span></span></button>
        <button type="button" className={`panel todo-card quiet${view === "candidates" ? " on" : ""}`} onClick={() => setView("candidates")}>
          <span className="todo-n">{n(data.candidates)}</span>
          <span><small>{t("Optional", "İsteğe bağlı")}</small><b>{t("Names the system is unsure of", "Sistemin emin olamadığı adlar")}</b>
            <span className="muted">{data.auto ? t("Tried again by themselves.", "Kendiliğinden yeniden denenir.") : t("The automatic check is off.", "Otomatik inceleme kapalı.")}</span></span></button>
      </section>

      <ol className="flow" aria-label={t("From sites to lists", "Sitelerden listelere")}>
        <li><b>{n(data.turkish_sites)}</b>{t("Turkish sites scanned", "Türk sitesi tarandı")}</li>
        <li><b>{n(data.names)}</b>{t("outside names seen", "dış ad görüldü")}</li>
        <li><b>{n(data.decided.ads)}</b>{t("ad names blocked", "reklam adı engelleniyor")}</li>
        <li><b>{n(data.decided.tracking)}</b>{t("trackers blocked", "izleyici engelleniyor")}</li>
        <li className={data.lists_published ? "ok" : "wait"}><b>{data.lists_published ? t("Published", "Yayında") : t("Not published", "Yayında değil")}</b>
          {data.lists_published ? t("changes show within the hour", "değişiklikler bir saat içinde yansır") : t("decisions are kept until then", "kararlar o güne kadar saklanır")}</li>
      </ol>

      <div className="sub-tabs" role="group" aria-label={t("Show", "Göster")}>
        {VIEWS.map(([v, label]) => <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{label}</button>)}
      </div>
      {view === "audit" ? <AuditView api={api} onChange={audited} /> : (<>
        <p className="muted view-help">{HELP[view]}</p>
        <div className="row">
          <input type="search" className="queue-search" value={find} onChange={(e) => setFind(e.target.value)} placeholder={t("Find a name…", "Ad ara…")} aria-label={t("Find a name", "Ad ara")} />
          <details className="admin-how filters"><summary>{t("Filters", "Süzgeçler")}</summary><div className="row">
            <select value={days} aria-label={t("Period", "Dönem")} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 14, 30, 90].map((d) => <option key={d} value={d}>{t(`Last ${d} days`, `Son ${d} gün`)}</option>)}</select>
            <select value={minSites ?? data.min_sites} aria-label={t("Minimum sites", "En az site")} onChange={(e) => setMinSites(Number(e.target.value))}>
              {[...new Set([...MIN_SITES, data.min_sites])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>{t(`On ≥ ${m} sites`, `≥ ${m} sitede`)}</option>)}</select>
            <label><input type="checkbox" checked={turkish} onChange={(e) => setTurkish(e.target.checked)} />{" "}{t("Turkish sites only", "Yalnız Türk siteleri")}</label>
            <button className="secondary btn-sm" onClick={() => download({ ...data, rows })}>{t("Download TSV", "TSV indir")}</button></div></details>
        </div>
        {msg && <div className={`notice ${msg.ok ? "ok" : "error"}`} role="status">{msg.text}</div>}
        {rows.length === 0 ? <div className="notice">{t("Nothing here.", "Burada bir şey yok.")}</div> : (
          <ul className="panel name-rows">{rows.slice(0, shown).map((r) => <NameRow key={r.name} api={api} row={r} max={max} onDone={done} />)}</ul>)}
        {rows.length > shown && <button type="button" className="secondary btn-sm" onClick={() => setShown((s) => s + 50)}>{t(`Show 50 more of ${rows.length}`, `50 tane daha göster (toplam ${rows.length})`)}</button>}
      </>)}
      <Glossary />
    </div>
  );
}

export default function OutsideHosts({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <Page api={api} />}</KeyGate>;
}
