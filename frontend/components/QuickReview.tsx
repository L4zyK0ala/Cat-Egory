"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { call, getKey, postConfirmed } from "@/lib/client";
import CategoryCombo from "./CategoryCombo";
import KeyGate from "./KeyGate";
import { Screenshot } from "./ReviewQueue";
import VtBadge, { vtEngines, type Vt } from "./VtBadge";
import { categoryName, intl, type T } from "@/lib/i18n";
import { useLocale, useT } from "./LocaleProvider";

type Prediction = {
  provider: string;
  model: string;
  primary_category: string | null;
  secondary_categories: string[];
  risk_categories: string[];
  confidence: number | null;
  description: string | null;
  evidence: { type: string; observation: string }[];
};
type SgbMatch = {
  value: string;
  category: string | null;
  category_name: string | null;
  criticality: number | null;
  date: string | null;
  scope: string;
  link: string | null;
};
type Review = {
  id: number;
  domain: string;
  reason: string;
  page_title: string | null;
  final_url: string | null;
  http_status: number | null;
  has_screenshot: boolean;
  prediction: Prediction | null;
  lookalike_of?: string | null;
  sgb?: { listed: boolean; checked_at: string; matches: SgbMatch[] } | null;
  vt?: Vt | null;
  related_threats?: { domain: string; defanged: string; types: string[]; shared_on: string[] }[];
  community_reports?: string[];  // what visitors wrote in reports sent to threat review (plain text, never to the model)
};
type Cat = { id: string; name: string; kind: string; is_group: boolean };
type Action = "approve" | "set" | "reject" | "withdraw";
type QueueKind = "categories" | "threats";

function reasonText(t: T, reason: string, lookalikeOf?: string | null) {
  const reasons: Record<string, string> = {
    verification_sample: t("published by the AI — verify", "yapay zekâ yayımladı — doğrulayın"),
    verification_category: t("published by the AI — verify (category-balanced sample)", "yapay zekâ yayımladı — doğrulayın (kategoriye dengeli örnek)"),
    brand_lookalike: t("look-alike from the certificate watch — check for phishing", "sertifika izlemesinden taklit — oltalama mı bakın"),
    low_confidence: t("model unsure", "model emin değil"),
    model_requested_review: t("model asked for a person", "model bir kişiye sordu"),
    needs_extra_validation: t("needs a second opinion", "ikinci görüş gerekiyor"),
    model_disagreement: t("two models disagree", "iki model farklı düşünüyor"),
    prompt_injection: t("page tries to instruct the model", "sayfa modeli yönlendirmeye çalışıyor"),
    risk_claim: t("model claims a threat", "model tehdit iddia ediyor"),
    conflicts_with_human_decision: t("conflicts with a human decision", "bir insan kararıyla çelişiyor"),
    threat_returned: t("was flagged, went offline and is back — check again", "işaretlenmişti, kapanıp geri geldi — yeniden bakın"),
    threat_page_changed: t("flagged, and the page changed — cleaned?", "işaretli, sayfası değişti — temizlendi mi?"),
    community_threat: t("a visitor reports a threat — the page was scanned again", "bir ziyaretçi tehdit bildiriyor — sayfa yeniden tarandı"),
    robots_blocked: t("closed to bots (robots.txt): the model's suggestion from the name only — page not visited",
                      "botlara kapalı (robots.txt): sayfa açılmadı, modelin yalnız alan adından önerisi"),
    guard_sexual: t("EVREN's content-safety model sees sexual content — adult content?",
                    "EVREN içerik güvenliği modeli cinsel içerik görüyor — yetişkin içerik mi?"),
  };
  const target = reason.startsWith("lookalike_of:") ? reason.slice(13) : reason === "brand_lookalike" ? lookalikeOf : null;
  if (target) return t(`looks like ${target} — check for phishing`, `${target} taklidi gibi — oltalama mı bakın`);
  return reasons[reason] ?? reason.replaceAll("_", " ");
}

/** Is the domain on the national SGB/USOM list (checked hourly in batches; internal information)? */
function UsomBadge({ sgb }: { sgb?: Review["sgb"] }) {
  const t = useT();
  const locale = useLocale();
  if (sgb === undefined) return null;
  if (sgb === null) return <span className="badge" title={t("Checked within a few hours", "Birkaç saat içinde kontrol edilir")}>{t("USOM: not checked yet", "USOM: henüz bakılmadı")}</span>;
  return sgb.listed ? <span className="badge danger">{t("USOM: on the list", "USOM: listede")}</span>
    : <span className="badge" title={`${t("checked", "kontrol")} ${new Date(sgb.checked_at).toLocaleString(intl(locale))}`}>{t("USOM: not on the list", "USOM: listede değil")}</span>;
}

/** Close categories a reviewer often has to swap between: one click instead of typing (S). */
const SWAP: Record<string, string> = {
  gambling: "illegal-gambling",
  "illegal-gambling": "gambling",
  "streaming-media": "piracy",
  video: "piracy",
  "file-sharing": "piracy",
  "software-downloads": "piracy",
  piracy: "streaming-media",
};

const isLookalike = (reason: string) => reason === "brand_lookalike" || reason.startsWith("lookalike_of:");

function typing(target: EventTarget | null) {
  const el = target as HTMLElement | null;
  return !!el && (["INPUT", "TEXTAREA", "SELECT", "SUMMARY"].includes(el.tagName) || el.isContentEditable);
}

const BATCH = 50;
const REFILL_AT = 15;  // cards left when the next page is fetched
type ReviewPage = { items: Review[]; next_cursor: number | null };

const MAX_SECONDARY = 5;
const UNDO_DEPTH = 10;  // decisions that can be taken back in a row (U), newest first
type Decided = { card: Review; queue: QueueKind };

/** One review at a time, keyboard first: A approve, S choose a category, E add a secondary one, R reject, N skip,
 *  U take back the last decision, Z zoom screenshot. */
function Quick({ api, initialQueue = "categories" }: { api: string; initialQueue?: QueueKind }) {
  const t = useT();
  const locale = useLocale();
  const [items, setItems] = useState<Review[]>([]);
  const [cats, setCats] = useState<Cat[]>([]);
  const [counts, setCounts] = useState<{ categories: number; threats: number } | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [done, setDone] = useState(0);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [choice, setChoice] = useState("");
  const [secondary, setSecondary] = useState<string[]>([]);
  const [extra, setExtra] = useState("");
  const [decided, setDecided] = useState<Decided[]>([]);
  const [risk, setRisk] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [copied, setCopied] = useState(false);
  const [zoomSrc, setZoomSrc] = useState<string | null>(null);
  const [queue, setQueue] = useState<QueueKind>(initialQueue);
  const picker = useRef<HTMLInputElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const extraPicker = useRef<HTMLInputElement>(null);

  const content = useMemo(() => cats.filter((c) => c.kind === "content" && !c.is_group), [cats]);
  const risks = useMemo(() => cats.filter((c) => c.kind === "risk" && !c.is_group), [cats]);
  const name = useCallback((id: string) => categoryName(locale, id, cats.find((c) => c.id === id)?.name), [cats, locale]);
  const options = useMemo(() => content.map((c) => ({ id: c.id, label: name(c.id), also: [c.id, c.name] })), [content, name]);
  const current = items[0];
  const next = items[1];
  const changed = current?.reason === "threat_page_changed";

  // The queue comes in pages of BATCH, oldest first. When few cards are left the next page (after the last loaded
  // card) is fetched in the background and appended, so the reviewer never has to reload the page. Skipped cards
  // stay behind the cursor until the next full load.
  const page = useRef<{ queue: QueueKind; after: number | null; end: boolean; busy: boolean }>(
    { queue: initialQueue, after: null, end: false, busy: false });

  const load = useCallback(async () => {
    page.current = { queue, after: null, end: false, busy: true };
    const [r, c, o] = await Promise.all([
      call<ReviewPage>(api, `/api/v1/admin/reviews?limit=${BATCH}&queue=${queue}`),
      call<{ items: Cat[] }>(api, "/api/v1/categories", { auth: false }),
      call<{ reviews_categories: number; reviews_threats: number }>(api, "/api/v1/admin/overview"),
    ]);
    if (page.current.queue !== queue) return;  // switched queues meanwhile
    if (r.ok) {
      setItems(r.data.items);
      page.current = { queue, after: r.data.items.at(-1)?.id ?? null, end: r.data.next_cursor == null, busy: false };
    } else {
      page.current.busy = false;
      setMsg({ ok: false, text: `${r.message} (${r.code})` });
    }
    if (c.ok) setCats(c.data.items);
    if (o.ok) setCounts({ categories: o.data.reviews_categories, threats: o.data.reviews_threats });
    setLoaded(true);
  }, [api, queue]);

  const more = useCallback(async () => {
    const at = page.current;
    if (at.busy || at.end || at.after == null) return;
    at.busy = true;
    const r = await call<ReviewPage>(api, `/api/v1/admin/reviews?limit=${BATCH}&queue=${at.queue}&cursor=${at.after}`);
    if (page.current !== at) return;  // a full load or a queue switch replaced this page meanwhile
    at.busy = false;
    if (!r.ok) { at.end = true; return; }  // try again on the next full load
    at.after = r.data.items.at(-1)?.id ?? at.after;
    at.end = r.data.next_cursor == null;
    setItems((xs) => {
      const have = new Set(xs.map((x) => x.id));
      return [...xs, ...r.data.items.filter((x) => !have.has(x.id))];
    });
  }, [api]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (loaded && items.length <= REFILL_AT) void more(); }, [items.length, loaded, more]);
  useEffect(() => {
    setChoice("");
    setSecondary(current?.prediction?.secondary_categories ?? []);
    setExtra("");
    setRisk([]);
    setNote("");
    setCopied(false);
    setZoomSrc(null);
  }, [current?.id]);  // eslint-disable-line react-hooks/exhaustive-deps -- reset per card, not per refetch

  // decided from further down the card (the bar is always in reach on a phone): start the next one at its top
  useEffect(() => {
    const el = card.current;
    if (el && el.getBoundingClientRect().top < 0) el.scrollIntoView({ block: "start" });
  }, [current?.id]);

  const advance = useCallback(() => setItems((xs) => xs.slice(1)), []);

  const toggleRisk = useCallback((id: string) => {
    setRisk((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }, []);

  const openZoomForCurrent = useCallback(async () => {
    if (!current?.has_screenshot) return;
    if (zoomSrc) { setZoomSrc(null); return; }
    try {
      const res = await fetch(`${api}/api/v1/admin/domains/${current.domain}/screenshot`, {
        headers: { Authorization: `Bearer ${getKey()}` },
      });
      if (!res.ok) return;
      const blob = await res.blob();
      setZoomSrc(URL.createObjectURL(blob));
    } catch { /* ignore */ }
  }, [api, current, zoomSrc]);

  /** The content category a typed text names (its id, English or Turkish name, any case), or undefined. */
  const resolve = useCallback((text: string) => {
    const folds = (v: string) => { const n = v.normalize("NFC").trim(); return [n.toLocaleLowerCase(intl(locale)), n.toLowerCase()]; };
    const [typedLocal, typedPlain] = folds(text);
    const same = (v: string) => { const [l, pl] = folds(v); return l === typedLocal || pl === typedPlain; };
    return content.find((c) => same(c.id) || same(c.name) || same(name(c.id)))?.id;
  }, [content, locale, name]);

  const addSecondary = useCallback((picked?: string) => {
    const id = picked ?? resolve(extra);
    if (!id) { setMsg({ ok: false, text: t("Choose a category from the list.", "Listeden bir kategori seçin.") }); return; }
    setSecondary((xs) => (xs.includes(id) || xs.length >= MAX_SECONDARY ? xs : [...xs, id]));
    setExtra("");
    setMsg(null);
  }, [extra, resolve, t]);

  /** One of the model's other categories as the main one: it goes into the picker (Enter or "Set category" applies
   *  it) and the model's main category becomes a secondary one. Clicking the main chip undoes that. */
  const promote = useCallback((id: string | null) => {
    const model = current?.prediction;
    setMsg(null);
    if (!model || id === null || id === model.primary_category) {
      setChoice("");
      setSecondary(model?.secondary_categories ?? []);
      return;
    }
    setChoice(name(id));
    setSecondary((xs) => {
      const rest = xs.filter((x) => x !== id);
      const old = model.primary_category;
      return old && !rest.includes(old) && rest.length < MAX_SECONDARY ? [old, ...rest] : rest;
    });
  }, [current, name]);

  const decide = useCallback(async (requested: Action, preset?: string) => {
    if (!current || busy) return;
    let action = requested;
    // a category picked from the model's chips (or typed) and then "Approve": approve that one, not the model's
    const picked = choice.trim() ? resolve(choice) : undefined;
    if (action === "approve" && picked && picked !== current.prediction?.primary_category) action = "set";
    if (action === "approve" && !current.prediction?.primary_category) {
      if (choice.trim()) action = "set";
      else if (risk.length === 0) {
        setMsg({ ok: false, text: t("The model gave no valid category: choose one (S), tick a threat, or reject (R).",
                                    "Model geçerli bir kategori vermedi: bir kategori seçin (S), bir tehdit işaretleyin ya da reddedin (R).") });
        picker.current?.focus(); return;
      }
    }
    let primary: string | undefined = preset;
    if (action === "set" && !primary) {
      primary = resolve(choice);
      if (!primary) { setMsg({ ok: false, text: t("Choose a category from the list first (press S).", "Önce listeden bir kategori seçin (S tuşu).") }); picker.current?.focus(); return; }
    }
    // Approving with other secondary categories than the model's: the model's main category, these secondaries.
    const modelSecondary = current.prediction?.secondary_categories ?? [];
    if (action === "approve" && current.prediction?.primary_category
        && (secondary.length !== modelSecondary.length || secondary.some((c) => !modelSecondary.includes(c)))) {
      action = "set";
      primary = current.prediction.primary_category;
    }
    setBusy(true);
    const body = {
      action,
      ...(primary ? { primary, secondary: secondary.filter((c) => c !== primary) } : {}),
      risk: action === "reject" || action === "withdraw" ? [] : risk,
      note: note.trim() || null,
    };
    const res = await postConfirmed(api, `/api/v1/admin/reviews/${current.id}/decision`, body);
    setBusy(false);
    if (res.ok || res.code === "already_decided") {
      const flags = risk.length && action !== "reject" ? ` · ${t("threat", "tehdit")}: ${risk.map(name).join(", ")}` : "";
      const verb = action === "approve" ? (primary || current.prediction?.primary_category ? t("approved", "onaylandı")
                                           : t("threat confirmed", "tehdit onaylandı")) : action === "set" ? t(`set to ${name(primary!)}`, `${name(primary!)} olarak atandı`)
        : action === "withdraw" ? t("threat flag withdrawn", "tehdit işareti kaldırıldı")
        : changed ? t("flag kept", "işaret bırakıldı") : t("rejected", "reddedildi");
      const extras = action === "set" && secondary.some((c) => c !== primary)
        ? ` + ${secondary.filter((c) => c !== primary).map(name).join(", ")}` : "";
      setMsg({ ok: true, text: `${current.domain}: ${verb}${extras}${action === "withdraw" ? "" : flags}` });
      if (res.ok) setDecided((xs) => [{ card: current, queue }, ...xs].slice(0, UNDO_DEPTH));
      setDone((d) => d + 1);
      setCounts((c) => (c ? { ...c, [queue]: Math.max(0, c[queue] - 1) } : c));
      picker.current?.blur();
      advance();
    } else setMsg({ ok: false, text: `${res.message} (${res.code})` });
  }, [advance, api, busy, changed, choice, current, name, note, queue, resolve, risk, secondary, t]);

  /** Take back the newest decision of this session: the domain goes back as it was and its card to the front. */
  const undoLast = useCallback(async () => {
    const last = decided[0];
    if (!last || busy) return;
    setBusy(true);
    const r = await call<Review>(api, `/api/v1/admin/reviews/${last.card.id}/undo`, { method: "POST" });
    setBusy(false);
    setDecided((xs) => xs.slice(1));  // refused or not, it cannot be taken back again from here
    if (!r.ok) {
      const why: Record<string, string> = {
        changed_since: t("the domain changed after the decision; decide it again from its card.",
                         "karardan sonra alan adı değişti; kartından yeniden karar verin."),
        too_old: t("older than 24 hours.", "24 saatten eski."),
        not_yours: t("someone else decided it.", "kararı başkası vermiş."),
        no_record: t("decided before this was possible.", "bu özellikten önce verilmiş."),
      };
      setMsg({ ok: false, text: `${last.card.domain}: ${t("could not take it back", "geri alınamadı")} — ${why[r.code] ?? `${r.message} (${r.code})`}` });
      return;
    }
    if (last.queue === queue) setItems((xs) => [last.card, ...xs.filter((x) => x.id !== last.card.id)]);
    setDone((d) => Math.max(0, d - 1));
    setCounts((c) => (c ? { ...c, [last.queue]: c[last.queue] + 1 } : c));
    setMsg({ ok: true, text: `${last.card.domain}: ${t("decision taken back", "karar geri alındı")}` });
  }, [api, busy, decided, queue, t]);

  const sample = useCallback(async (byCategory = false) => {
    const r = await call<{ created: number }>(api, "/api/v1/admin/reviews/sample",
      { method: "POST", body: JSON.stringify({ n: 20, by_category: byCategory }) });
    setMsg(r.ok ? { ok: true, text: t(`${r.data.created} published AI answers added for verification.`, `Doğrulama için ${r.data.created} yayımlanmış YZ cevabı eklendi.`) }
                : { ok: false, text: `${r.message} (${r.code})` });
    void load();
  }, [api, load, t]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && zoomSrc) { setZoomSrc(null); return; }
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
      const k = e.key.toLowerCase();
      if (k === "u" && decided.length > 0) { e.preventDefault(); void undoLast(); return; }
      if (!current) return;
      if (k === "a") { e.preventDefault(); void decide("approve"); }
      else if (k === "r") { e.preventDefault(); void decide("reject"); }
      else if (k === "w" && changed) { e.preventDefault(); void decide("withdraw"); }
      else if (k === "n") { e.preventDefault(); advance(); setMsg(null); }
      else if (k === "s") { e.preventDefault(); picker.current?.focus(); }
      else if (k === "e") { e.preventDefault(); extraPicker.current?.focus(); }
      else if (k === "z" && current.has_screenshot) { e.preventDefault(); void openZoomForCurrent(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [advance, changed, current, decide, decided.length, openZoomForCurrent, undoLast, zoomSrc]);

  async function copyDomain(d: string) {
    try { await navigator.clipboard.writeText(d); setCopied(true); setTimeout(() => setCopied(false), 1500); }
    catch { /* ignore on plain http */ }
  }

  if (!loaded) return <p className="muted">{t("Loading the queue…", "Kuyruk yükleniyor…")}</p>;
  const p = current?.prediction;
  const hasPhishingPreset = risk.includes("phishing") && risk.includes("lookalike-domain");

  return (
    <div className="stack quick">
      <div className="panel quick-toolbar">
        <div className="row">
          <div className="sub-tabs" role="group" aria-label={t("Queue", "Kuyruk")}>
            <button type="button" aria-pressed={queue === "categories"} onClick={() => { setQueue("categories"); setMsg(null); }}>
              {t("Category reviews", "Kategori incelemeleri")}{counts ? ` (${counts.categories})` : ""}
            </button>
            <button type="button" aria-pressed={queue === "threats"} onClick={() => { setQueue("threats"); setMsg(null); }}>
              {t("Threat candidates", "Tehdit adayları")}{counts ? ` (${counts.threats})` : ""}
            </button>
          </div>
        </div>
        <div className="quick-status" role="status">
          {msg ? <span className={msg.ok ? "ok" : "error"}>{msg.text}</span>
            : <span className="muted"><b>{done}</b> {t("decided in this sitting", "karar, bu oturumda")}</span>}
          {decided.length > 0 && (
            <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => void undoLast()}
                    title={t(`Take back the decision on ${decided[0].card.domain}`, `${decided[0].card.domain} kararını geri al`)}>
              {t("Undo", "Geri Al")} <kbd>U</kbd>
            </button>
          )}
        </div>
      </div>
      {!current ? (
        <div className="panel"><p style={{ margin: 0 }}>{queue === "threats" ? t("No threat candidates waiting. Parked look-alikes are watched automatically and come back here when their page changes.",
                                                  "Bekleyen tehdit adayı yok. Park edilmiş taklitler otomatik izlenir, sayfaları değişince buraya geri gelir.")
          : t("Nothing left to review. Add a sample of published AI answers to verify them.", "İncelenecek bir şey kalmadı. Doğrulamak için yayımlanmış YZ cevaplarından örnek ekleyin.")}</p></div>
      ) : (
        <div className="panel quick-card" ref={card}>
          <div className="quick-card-head">
            <div className="row">
              <h2 className="quick-domain">{current.domain}</h2>
              <button type="button" className="secondary btn-sm" onClick={() => void copyDomain(current.domain)}>
                {copied ? t("Copied", "Kopyalandı") : t("Copy", "Kopyala")}
              </button>
              <Link className="button secondary btn-sm" href={`/domain/${current.domain}`} target="_blank">
                {t("Domain page ↗", "Alan adı sayfası ↗")}
              </Link>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <span className="badge pending">{reasonText(t, current.reason, current.lookalike_of)}</span>
              <UsomBadge sgb={current.sgb} />
              <VtBadge vt={current.vt} />
            </div>
          </div>

          {current.sgb?.listed && current.sgb.matches.map((m) => (
            <div key={m.value} className="muted" style={{ fontSize: 13 }}>
              {t("National list", "Ulusal liste")}: {m.link ? <a href={m.link} target="_blank" rel="noopener noreferrer">{m.category_name ?? m.category}</a>
                : (m.category_name ?? m.category)}
              {m.criticality != null && ` · ${t("criticality", "kritiklik")} ${m.criticality}`}{m.date && ` · ${t("since", "başlangıç")} ${m.date.slice(0, 10)}`}
              {m.scope !== "exact" && <> · {m.scope}: <span className="mono">{m.value}</span></>}
            </div>
          ))}
          {current.vt?.flagged && <div className="muted" style={{ fontSize: 13 }}>VirusTotal: {vtEngines(current.vt)}</div>}
          {current.community_reports && current.community_reports.length > 0 && (
            <div className="notice" style={{ marginTop: 8 }}>
              <b>{t("A visitor's report (unverified; the model has not seen it):", "Ziyaretçi bildirimi (doğrulanmadı; model görmedi):")}</b>
              {current.community_reports.map((c, idx) => <div key={idx} style={{ whiteSpace: "pre-wrap" }}>“{c}”</div>)}
            </div>)}
          {current.related_threats && current.related_threats.length > 0 && (
            <div className="notice error" style={{ marginTop: 8 }}>
              <b>{t(`Same infrastructure / template as ${current.related_threats.length} confirmed threat(s):`,
                     `Aynı altyapı / sayfa şablonunda ${current.related_threats.length} onaylı tehdit var:`)}</b>{" "}
              {current.related_threats.map((rt, idx) => (
                <span key={rt.domain}>
                  {idx > 0 && " · "}
                  <Link href={`/domain/${rt.domain}`} target="_blank" className="mono">{rt.defanged}</Link>
                  {" "}({rt.shared_on.join("+")})
                </span>
              ))}
            </div>
          )}
          {current.page_title && <p className="muted quick-title">“{current.page_title}”</p>}

          <div className="quick-grid">
            <div className="quick-shot">
              {current.has_screenshot
                ? <Screenshot key={current.domain} api={api} domain={current.domain} onZoom={(src) => setZoomSrc(src)} />
                : <p className="muted">{t("No screenshot.", "Ekran görüntüsü yok.")}</p>}
            </div>
            <div className="stack">
              <div className="mono muted" style={{ fontSize: 13, wordBreak: "break-all" }}>
                {current.final_url} · HTTP {current.http_status ?? "–"}
              </div>
              {p ? (<>
                <div className="row">
                  {(() => {
                    const chosen = choice.trim() ? resolve(choice) : p.primary_category;
                    const pick = (c: string) => content.some((x) => x.id === c);
                    return (<>
                      {p.primary_category && pick(p.primary_category)
                        ? <button type="button" className={`chip quick-main chip-pick${chosen === p.primary_category ? " primary" : ""}`}
                                  aria-pressed={chosen === p.primary_category} onClick={() => promote(null)}
                                  title={t("The model's main category", "Modelin ana kategorisi")}>{name(p.primary_category)}</button>
                        : <span className="chip primary quick-main">{p.primary_category ? name(p.primary_category) : t("nothing valid", "geçerli bir şey yok")}</span>}
                      {p.secondary_categories.map((c) => pick(c)
                        ? <button key={c} type="button" className={`chip chip-pick${chosen === c ? " primary" : ""}`} aria-pressed={chosen === c}
                                  onClick={() => promote(c)} title={t("Click to make it the main category", "Ana kategori yapmak için tıklayın")}>{name(c)}</button>
                        : <span key={c} className="chip">{name(c)}</span>)}
                    </>);
                  })()}
                </div>
                {p.primary_category && SWAP[p.primary_category] && (
                  <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => decide("set", SWAP[p.primary_category!])}>
                    {t(`Set as ${name(SWAP[p.primary_category])}`, `${name(SWAP[p.primary_category])} olarak ata`)}
                  </button>
                )}
                <div className="muted" style={{ fontSize: 13 }}>
                  {p.confidence != null && <>{t("confidence", "güven")} <b>{(p.confidence * 100).toFixed(0)}%</b> · </>}
                  <span className="mono">{p.provider}/{p.model}</span>
                </div>
                {p.risk_categories.length > 0 &&
                  <div className="notice error">{t("Model claims a threat", "Model tehdit iddia ediyor")}: {p.risk_categories.map(name).join(", ")} {t("(unverified)", "(doğrulanmadı)")}</div>}
                {p.description && <div className="muted">“{p.description}” <i>{t("(model claim)", "(model iddiası)")}</i></div>}
                {p.evidence.length > 0 && (
                  <ul className="evidence">{p.evidence.map((e, i) => <li key={i}><span className="mono">{e.type}</span> {e.observation}</li>)}</ul>
                )}
              </>) : <p className="muted">{t("No model prediction.", "Model tahmini yok.")}</p>}

              <form className="row" onSubmit={(e) => { e.preventDefault(); void decide("set"); }}>
                {/* Enter on a listed category sets it at once; a click only fills the box (Enter then sets it) */}
                <CategoryCombo inputRef={picker} options={options} value={choice} onChange={setChoice}
                               onPick={(id, how) => { setChoice(name(id)); if (how === "enter") void decide("set", id); }}
                               placeholder={t("S — type a category, Enter to set", "S — kategori yazın, Enter ile atayın")}
                               label={t("Category", "Kategori")} className="quick-picker" />
              </form>

              <div className="quick-secondary">
                <span className="muted">{t("Secondary", "İkincil")}:</span>
                {secondary.length === 0 && <span className="muted">–</span>}
                {secondary.map((c) => (
                  <span key={c} className="chip">
                    {name(c)}
                    <button type="button" className="chip-x" aria-label={t(`Remove ${name(c)}`, `${name(c)} kaldır`)}
                            onClick={() => setSecondary((xs) => xs.filter((x) => x !== c))}>×</button>
                  </span>
                ))}
                {secondary.length < MAX_SECONDARY && (
                  <form onSubmit={(e) => { e.preventDefault(); addSecondary(); }}>
                    <CategoryCombo inputRef={extraPicker} options={options} value={extra} onChange={setExtra}
                                   onPick={(id) => addSecondary(id)} placeholder={t("E — add", "E — ekle")}
                                   label={t("Add a secondary category", "İkincil kategori ekle")} className="quick-extra" />
                  </form>
                )}
              </div>

              {changed && <div className="notice">{t("This site is flagged as a threat, and its page is clearly different from the previous scan. If the dangerous content is gone, withdraw the flag; phishing kits also show harmless pages to some visitors, so keep it when in doubt.",
                                                     "Bu site tehdit olarak işaretli ve sayfası önceki taramadan belirgin biçimde farklı. Tehlikeli içerik kalktıysa işareti kaldırın; oltalama kitleri bazı ziyaretçilere zararsız sayfa da gösterir, emin değilseniz işaret kalsın.")}</div>}

              <details className="risk-box" key={current.id} open={isLookalike(current.reason) || current.reason === "threat_returned" || current.reason === "community_threat" || queue === "threats"}>
                <summary>
                  <span>{t("Confirm a Security Threat (Only with Evidence)", "Güvenlik Tehdidini Onayla (Yalnızca Kanıtla)")}</span>
                  {risk.length > 0 && <span className="badge danger">{risk.length} {t("selected", "seçili")}</span>}
                </summary>
                <div className="risk-presets">
                  <button
                    type="button"
                    className={`risk-preset${hasPhishingPreset ? " active" : ""}`}
                    onClick={() => setRisk(hasPhishingPreset ? [] : ["phishing", "lookalike-domain"])}
                  >
                    {t("Phishing + Look-alike", "Oltalama + Taklit")}
                  </button>
                  {risk.length > 0 && (
                    <button type="button" className="risk-preset clear" onClick={() => setRisk([])}>
                      {t("Clear", "Temizle")}
                    </button>
                  )}
                </div>
                <div className="risk-pills">
                  {risks.map((c) => {
                    const active = risk.includes(c.id);
                    return (
                      <button
                        key={c.id}
                        type="button"
                        aria-pressed={active}
                        className={`risk-pill${active ? " active" : ""}`}
                        onClick={() => toggleRisk(c.id)}
                      >
                        {name(c.id)}
                      </button>
                    );
                  })}
                </div>
              </details>

              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder={t("Optional reviewer note…", "İsteğe bağlı inceleyici notu…")}
                aria-label={t("Note", "Not")}
                onKeyDown={(e) => { if (e.key === "Escape") (e.target as HTMLInputElement).blur(); }}
              />

              <div className="quick-actions">
                <button disabled={busy || (!p?.primary_category && !choice.trim() && risk.length === 0)} onClick={() => decide("approve")}>
                  {t("Approve", "Onayla")} <kbd>A</kbd>
                </button>
                <button className="secondary" disabled={busy} onClick={() => decide("set")}>
                  {t("Set Category", "Kategori Ata")} <kbd>S</kbd>
                </button>
                {changed && (
                  <button className="danger" disabled={busy} onClick={() => decide("withdraw")}>
                    {t("Withdraw Flag", "İşareti Kaldır")} <kbd>W</kbd>
                  </button>
                )}
                <button className="secondary" disabled={busy} onClick={() => decide("reject")}>
                  {changed ? t("Keep Flag", "İşaret Kalsın") : t("Reject", "Reddet")} <kbd>R</kbd>
                </button>
                <button className="secondary" disabled={busy} onClick={() => { advance(); setMsg(null); }}>
                  {t("Skip", "Atla")} <kbd>N</kbd>
                </button>
              </div>
            </div>
          </div>
          {next?.has_screenshot && <div hidden aria-hidden="true"><Screenshot key={`pre-${next.domain}`} api={api} domain={next.domain} /></div>}
        </div>
      )}

      <div className="quick-foot">
        <div className="quick-keys muted">
          <span><kbd>A</kbd> {t("approve", "onayla")}</span>
          <span><kbd>S</kbd> {t("category", "kategori")}</span>
          <span><kbd>E</kbd> {t("secondary", "ikincil")}</span>
          <span><kbd>R</kbd> {t("reject", "reddet")}</span>
          <span><kbd>N</kbd> {t("skip", "atla")}</span>
          <span><kbd>U</kbd> {t("undo", "geri al")}</span>
          <span><kbd>Z</kbd> {t("zoom", "büyüt")}</span>
        </div>
        <div className="row">
          <button className="secondary btn-sm" onClick={() => void sample()}>{t("+20 AI Sample", "+20 YZ Örneği")}</button>
          <button className="secondary btn-sm" title={t("From the categories with the fewest checks so far: measures each category, not the overall figure",
                                                        "Şimdiye kadar en az kontrol edilen kategorilerden: her kategoriyi ölçer, genel oranı değil")}
                  onClick={() => void sample(true)}>{t("+20 Balanced", "+20 Dengeli")}</button>
        </div>
      </div>

      {zoomSrc && (
        <div className="lightbox" role="dialog" aria-modal="true" aria-label={t("Screenshot preview", "Ekran görüntüsü önizleme")} onClick={() => setZoomSrc(null)}>
          <div className="lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <div className="lightbox-head">
              <span className="mono">{current?.domain}</span>
              <button type="button" className="secondary btn-sm" onClick={() => setZoomSrc(null)}>{t("Close (Esc)", "Kapat (Esc)")}</button>
            </div>
            <img src={zoomSrc} alt={current ? `${current.domain} screenshot` : "screenshot"} />
          </div>
        </div>
      )}
    </div>
  );
}

export default function QuickReview({ api, initialQueue = "categories" }: { api: string; initialQueue?: QueueKind }) {
  return <KeyGate api={api}>{() => <Quick api={api} initialQueue={initialQueue} />}</KeyGate>;
}
