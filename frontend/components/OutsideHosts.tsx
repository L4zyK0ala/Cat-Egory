"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { formatWhen, intl } from "@/lib/i18n";
import { Stat } from "./Charts";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";

// The outside names Türkiye's sites load (backend/app/third_party.py) and the decisions that turn them into the
// Türkiye ad and tracker lists (backend/app/adtech.py). The automatic pipeline (backend/app/adtech_auto.py) decides,
// has a second model agree and tests its entries again, so the page shows what it did rather than asking for work; a
// person may still change any name.
type Kind = "ads" | "popunder" | "tracking" | "infrastructure" | "ignore";
type Decision = { name: string; scope: "registrable" | "host" | "hosts"; kind: Kind; status: "listed" | "rejected" | "withdrawn";
  decided_at: string; note: string | null; origin: "person" | "auto"; confidence: number | null;
  published: boolean; blocks: string[] };
type SiteCheck = { site: string; result: string; why?: string; text_kept?: number; links_kept?: number;
  requests_blocked?: number };
type Judgement = { status: "probing" | "judged" | "failed"; created_at: string;
  outcome: "listed" | "rejected" | "held" | "skipped" | "confirmed" | "unsure" | "doubted" | "dropped" | null; breakage: "ok" | "broken" | "inconclusive" | null;
  ads_txt_sites: number | null; ai_kind: string | null; ai_confidence: number | null; ai_reason: string | null;
  recheck: boolean; second_kind: string | null; second_loss: "nothing" | "something" | "unknown" | null; second_confidence: number | null;
  second_reason: string | null; error: string | null; sites: SiteCheck[] };
type Row = { name: string; sites: number; turkish_sites: number; hosts: number; kinds: string[]; examples: string[];
  candidate: boolean; reason: "decided" | "never_list" | "infrastructure" | "quiet" | null; decisions: Decision[];
  judgement: Judgement | null };
type Data = { days: number; since: string; turkish_only: boolean; min_sites: number; sites: number;
  turkish_sites: number; names: number; candidates: number; decided: { ads: number; tracking: number; waiting: number; never: number; withdrawn: number };
  checks: { days: number; tested: number; confirmed: number; dropped: number }; recent: (Judgement & { name: string })[];
  lists_published: boolean; auto: boolean; rows: Row[] };
type View = "listed" | "waiting" | "candidates" | "never" | "all";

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
  if (e.startsWith("second look failed:") || (e.startsWith("second look:") && e.includes("not a JSON"))) return t(e, "ikinci modele sorulamadı; yarın yeniden denenir");
  if (e === "visitors use every host sites load from it") return t(e, "ziyaretçiler, sitelerin ondan yüklediği bütün adresleri kullanıyor");
  if (e.startsWith("second look:")) return t(e, `ikinci model itiraz etti: ${rest("second look:")}`);
  const broke = /^test (\d): (broke|second look:) (.*)$/.exec(e);
  if (broke) return t(e, broke[2] === "broke" ? `engellenince bozulan: ${broke[3]}` : `ikinci model itiraz etti: ${broke[3]}`);
  if (e.startsWith("answer:")) return t(e, `modelin cevabı okunamadı: ${rest("answer:")}`);
  return t(e, `karar kaydedilemedi: ${e}`);
}

const SITE_RESULTS: Record<string, string> = {
  ok: "sorunsuz", broken: "bozuyor", absent: "ad bu sefer yüklenmedi", untested: "denenemedi",
};

function whyText(t: T, w: string | undefined): string {
  if (!w) return "";
  if (w.startsWith("page failed:")) {
    const [r, early] = w.slice("page failed:".length).trim().split(", ");  // "timeout, before the name was asked for"
    return t(w, `sayfa açılmadı: ${PROBE_ERRORS[r] ?? r}${early ? ", ad daha istenmeden" : ""}`);
  }
  const fixed: Record<string, string> = {
    "landed on another host": "başka bir adrese gitti", "lost visible text": "görünür metin kayboldu",
    "lost links": "bağlantılar kayboldu",
  };
  return fixed[w] ? t(w, fixed[w]) : w;  // "HTTP 404" reads the same in both
}

const siteText = (t: T, x: SiteCheck) =>
  `${x.site}: ${SITE_RESULTS[x.result] ? t(x.result, SITE_RESULTS[x.result]) : x.result}${x.why ? ` (${whyText(t, x.why)})` : ""}`;

// "automatic: ads 0.95, breakage ok, ads.txt 2/3. <reason>" (adtech_auto.judge_result)
function noteText(t: T, n: string): string {
  const m = /^automatic: (\w+) ([\d.]+), breakage (\w+), ads\.txt (\d+)\/(\d+)\.\s*(.*)$/s.exec(n);
  if (m) {
    const breakage: Record<string, string> = { ok: "sorunsuz", broken: "bozuyor", inconclusive: "belirsiz" };
    return t(n, `otomatik: ${kindText(t, m[1])} %${Math.round(Number(m[2]) * 100)}, bozulma testi ${breakage[m[3]] ?? m[3]}, `
      + `ads.txt ${m[4]}/${m[5]}. ${m[6]}`.trimEnd());
  }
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

// ----------------------------------------------------------------------------- what the pipeline did

/** What the second model said about blocking a name, or null when it was not asked. */
function secondText(t: T, j: Judgement): string | null {
  if (!j.second_loss) return null;
  const sure = pct(j.second_confidence);
  return j.second_loss === "nothing" ? t(`second model: visitors lose nothing (${sure})`, `ikinci model: ziyaretçi bir şey kaybetmez (${sure})`)
    : j.second_loss === "something" ? t(`second model: visitors lose something (${sure})`, `ikinci model: ziyaretçi bir şey kaybeder (${sure})`)
    : t("second model: does not know it", "ikinci model: bu adı tanımıyor");
}

/** One step of the pipeline as a sentence, and whether it added, removed or left a name. */
function doneText(t: T, j: Judgement): [string, "add" | "off" | "keep" | "wait"] {
  switch (j.outcome) {
    case "listed": return j.second_loss === "nothing" && (j.second_confidence ?? 0) >= 0.8
      ? [t("Put on the lists: both models agree and no site broke.", "Listeye alındı: iki model de aynı fikirde, hiçbir site bozulmadı."), "add"]
      : [t("Looks like an ad or tracker; waiting for the second model.", "Reklam ya da izleyici gibi duruyor; ikinci modelin onayını bekliyor."), "wait"];
    case "rejected": return [t("Sites need it: it will never be blocked.", "Sitelere gerekiyor: hiç engellenmeyecek."), "keep"];
    case "confirmed": return [t("Tested again on other sites and confirmed.", "Başka sitelerde yeniden denendi, doğrulandı."), "add"];
    case "unsure": return [t("Tested again; the second model could not tell.", "Yeniden denendi; ikinci model emin olamadı."), "wait"];
    case "doubted": return [t(`A new test went against it (${errorText(t, j.error)}). Tried again tomorrow.`, `Yeni deneme aleyhine çıktı (${errorText(t, j.error)}). Yarın yeniden denenecek.`), "wait"];
    case "dropped": return [t(`Taken off the lists by itself: ${errorText(t, j.error)}`, `Kendiliğinden listeden çıkarıldı: ${errorText(t, j.error)}`), "off"];
    default: return [heldText(t, j), "wait"];
  }
}

function Recent({ items }: { items: Data["recent"] }) {
  const t = useT();
  const locale = useLocale();
  if (!items.length) return null;
  return (
    <section className="panel"><h2>{t("What it did last", "Son yaptıkları")}</h2>
      <ul className="done-list">{items.map((j, i) => {
        const [text, what] = doneText(t, j);
        return <li key={`${j.name}-${i}`} className={what}><i aria-hidden="true" /><span><b className="mono">{j.name}</b> {text}</span>
          <time className="muted" dateTime={j.created_at}>{formatWhen(locale, j.created_at)}</time></li>;
      })}</ul></section>);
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
  if (j.error?.startsWith("second look:")) return t(`The second model objected: ${j.second_reason ?? ""}`, `İkinci model itiraz etti: ${j.second_reason ?? ""}`);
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
              <span className={`badge ${d.status === "listed" ? d.published ? "danger" : "pending" : d.status === "withdrawn" ? "pending" : "ok"}`}>
                {k ? t(k.en, k.tr) : d.kind} · {d.status === "listed" ? d.published ? t("blocked", "engelleniyor") : t("waiting for the second model", "ikinci modeli bekliyor") : d.status === "withdrawn" ? t("taken off", "listeden çıkarıldı") : t("never blocked", "engellenmiyor")}</span>
              <span className="muted">{d.origin === "auto" ? t(`decided automatically, ${pct(d.confidence)} sure`, `otomatik karar, ${pct(d.confidence)} emin`) : t("decided by a person", "insan kararı")}</span>
              {d.status === "listed" && <span className="name-blocks">{t("Blocks", "Engellenen")}: <span className="mono">{d.blocks.slice(0, 4).join(", ")}{d.blocks.length > 4 ? ` +${d.blocks.length - 4}` : ""}</span></span>}
              {d.note && <details className="admin-how"><summary>{t("Reason", "Gerekçe")}</summary><p className="muted">{noteText(t, d.note)}</p></details>}
            </div>);
        })}
        {why && <span className="muted">{why}</span>}
        {!row.candidate && j && secondText(t, j) && <span className="muted">{secondText(t, j)}{j.second_reason && <>: <span lang="en">{j.second_reason}</span></>}</span>}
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
  const [view, setView] = useState<View>("listed");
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
  const done = (text: string, ok: boolean) => { setMsg({ ok, text }); void load(); };

  const rows = useMemo(() => {
    const q = find.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => (view === "all" || (view === "candidates" && r.candidate)
      || (view === "listed" && r.decisions.some((d) => d.published)) || (view === "waiting" && r.decisions.some((d) => d.status === "listed" && !d.published))
      || (view === "never" && r.decisions.some((d) => d.status !== "listed")))
      && (!q || r.name.includes(q) || r.examples.some((e) => e.includes(q))));
  }, [data, view, find]);

  if (!data) return <p className="muted">{msg?.text || t("Loading…", "Yükleniyor…")}</p>;
  const onLists = data.decided.ads + data.decided.tracking;
  const VIEWS: [View, string][] = [["listed", `${t("Blocked", "Engellenenler")} (${n(onLists)})`], ["waiting", `${t("Waiting for the second model", "İkinci modeli bekleyen")} (${n(data.decided.waiting)})`],
    ["candidates", `${t("Undecided", "Kararsız kalanlar")} (${n(data.candidates)})`], ["never", t("Not blocked", "Engellenmeyenler")], ["all", t("All names", "Tüm adlar")]];
  const HELP: Record<View, string> = {
    listed: t("On the lists, the most used first. Both models agreed and no site broke without them.", "Listelerde olan adlar, en çok kullanılan üstte. İki model de aynı fikirde ve onlar olmadan hiçbir site bozulmadı."),
    waiting: t("The first model is sure, the second has not agreed yet. They are not blocked until it does; their turn comes by itself.",
               "İlk model emin, ikincisi henüz onaylamadı. Onaylayana kadar engellenmezler; sıraları kendiliğinden gelir."),
    candidates: t("The system was not sure about these and tries again by itself.", "Sistem bu adlardan emin olamadı ve kendiliğinden yeniden dener."),
    never: t("Decided and not blocked: what sites need, what was ignored, and names taken off the lists.", "Karar verilmiş ve engellenmeyen adlar: sitelerin ihtiyaç duydukları, yok sayılanlar ve listeden çıkarılanlar."),
    all: t("Every outside name on enough sites, decided or not.", "Yeterince sitede görülen her dış ad, kararı olsun olmasın."),
  };
  const max = Math.max(1, ...data.rows.map((r) => r.turkish_sites));
  return (
    <div className="stack">
      <section className="panel auto-note">
        <div><span className={`badge ${data.auto ? "ok" : "pending"}`}>{data.auto ? t("Works by itself", "Kendi başına çalışıyor") : t("Switched off (CATEGORY_ADTECH_AUTO)", "Kapalı (CATEGORY_ADTECH_AUTO)")}</span>
          <h2>{t("Nothing here waits for you", "Burada sizi bekleyen bir iş yok")}</h2>
          <p className="muted">{t("What such a name does cannot be seen by opening it, so two models and tests on real sites decide instead of a person. You can still change any name below.",
            "Bu adların ne yaptığı açıp bakınca anlaşılmaz; bu yüzden kararı bir insan yerine iki model ve gerçek sitelerdeki denemeler verir. İsterseniz aşağıdaki her adı değiştirebilirsiniz.")}</p></div>
        <ol className="gates">
          <li><b>{t("Is it an ad or a tracker?", "Reklam ya da izleyici mi?")}</b><span>{t("The first model must be at least 90% sure.", "İlk model en az %90 emin olmalı.")}</span></li>
          <li><b>{t("Do sites work without it?", "Onsuz siteler çalışıyor mu?")}</b><span>{t("The crawler opens up to five sites with it blocked.", "Tarayıcı beş siteye kadar o ad engelliyken açar.")}</span></li>
          <li><b>{t("Would a visitor miss it?", "Ziyaretçi eksikliğini duyar mı?")}</b><span>{t("A second model looks for reasons not to block it.", "İkinci model engellememek için neden arar.")}</span></li>
          <li><b>{t("Is it still true?", "Hâlâ doğru mu?")}</b><span>{t("Tested again every month; two failures take it off.", "Her ay yeniden denenir; iki kez üst üste kalırsa çıkarılır.")}</span></li>
        </ol>
      </section>

      <div className="stats">
        <Stat label={data.lists_published ? t("On the published lists", "Yayındaki listelerde") : t("Ready to publish", "Yayına hazır")} value={n(onLists)}
              sub={t(`${n(data.decided.ads)} ads, ${n(data.decided.tracking)} trackers`, `${n(data.decided.ads)} reklam, ${n(data.decided.tracking)} izleyici`)} />
        <Stat label={t("Waiting for the second model", "İkinci modeli bekleyen")} value={n(data.decided.waiting)} sub={t("not blocked until it agrees", "onaylanana kadar engellenmez")} />
        <Stat label={t("Tested again", "Yeniden denenen")} value={n(data.checks.tested)} sub={t(`in ${data.checks.days} days; ${n(data.checks.dropped)} taken off`, `${data.checks.days} günde; ${n(data.checks.dropped)} tanesi listeden çıkarıldı`)} />
        <Stat label={t("Names seen", "Görülen ad")} value={n(data.names)} sub={t(`on ${n(data.turkish_sites)} Turkish sites`, `${n(data.turkish_sites)} Türk sitesinde`)} />
      </div>
      {!data.lists_published && <div className="notice">{t("The lists are not published yet (CATEGORY_ADTECH_LISTS). Decisions are kept until then.", "Listeler henüz yayında değil (CATEGORY_ADTECH_LISTS). Kararlar o güne kadar saklanır.")}</div>}
      <Recent items={data.recent} />

      <div className="sub-tabs" role="group" aria-label={t("Show", "Göster")}>
        {VIEWS.map(([v, label]) => <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{label}</button>)}
      </div>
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
      <Glossary />
    </div>
  );
}

export default function OutsideHosts({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <Page api={api} />}</KeyGate>;
}
