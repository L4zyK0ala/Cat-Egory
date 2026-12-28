"use client";
import { useCallback, useEffect, useState } from "react";
import { call, postConfirmed } from "@/lib/client";
import { categoryName } from "@/lib/i18n";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";

/** The model's view of the site's latest page (backend/app/community_tasks.py); the moderator decides. */
type Opinion = { state: "done" | "waiting_scan" | "no_page" | "no_answer" | "skipped"; verdict?: "agree" | "partly" | "disagree";
  primary?: string | null; secondary?: string[]; confidence?: number | null; description?: string | null; model?: string;
  page_scanned_at?: string; injection?: boolean };
type Sub = { id: number; type: string; domain: string; proposed_categories: string[]; score: number; comment: string | null;
  category: string | null; evidence: string[]; reporters_for_domain: number; created_at: string; model_opinion?: Opinion | null;
  submitter?: { account: boolean; accepted: number; rejected: number; spam: number; trusted: boolean } | null };
type Cat = { id: string; kind: string; is_group: boolean };
type Choice = { primary: string; secondary: string[] };
const MAX_SECONDARY = 5;
/** Words that make a comment name a threat its report type cannot carry ("Phishing, scam" under "wrong category"). */
const THREAT_WORDS = /phish|oltalama|scam|fraud|doland[ıi]r|sahte|malware|zararl[ıi]|vir[üu]s|trojan|hack|kimlik av|şifre çal|sifre cal/i;

function Queue({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const name = (id: string) => categoryName(locale, id, id);
  const types: Record<string, string> = { new_domain: t("new domain", "yeni alan adı"), false_positive: t("wrong category", "yanlış kategori"),
    false_negative: t("missing category", "eksik kategori"), category_correction: t("main category correction", "ana kategori düzeltmesi"),
    verification: t("confirmation", "onay") };
  const [items, setItems] = useState<Sub[]>([]);
  const [error, setError] = useState("");
  const [content, setContent] = useState<string[]>([]);  // assignable content categories
  const [risk, setRisk] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<number | null>(null);
  const [choice, setChoice] = useState<Choice>({ primary: "", secondary: [] });
  useEffect(() => {
    void call<{ items: Cat[] }>(api, "/api/v1/categories", { auth: false }).then((r) => {
      if (!r.ok) return;
      setContent(r.data.items.filter((c) => c.kind === "content" && !c.is_group).map((c) => c.id));
      setRisk(new Set(r.data.items.filter((c) => c.kind === "risk").map((c) => c.id)));
    });
  }, [api]);
  const sorted = [...content].sort((a, b) => name(a).localeCompare(name(b), locale));
  const verdicts: Record<string, [string, string]> = { agree: [t("agrees", "katılıyor"), "verified"],
    partly: [t("partly agrees", "kısmen katılıyor"), "pending"], disagree: [t("disagrees", "katılmıyor"), "danger"] };
  /** The model's opinion, for a category submission; null for new domains and threat reports. */
  function opinion(s: Sub) {
    if (s.type === "new_domain" || isThreat(s)) return null;
    const o = s.model_opinion;
    if (!o) return <div className="muted">{t("The model has not looked yet (every 15 minutes).", "Model henüz bakmadı (15 dakikada bir bakıyor).")}</div>;
    if (o.state === "waiting_scan") return <div className="muted">{t("The page is being scanned again; the model looks after that.",
                                                                     "Sayfa yeniden taranıyor; model ondan sonra bakacak.")}</div>;
    if (o.state === "no_page") return <div className="muted">{t("The site could not be scanned: no opinion from the model.",
                                                                "Site taranamadı: model görüşü yok.")}</div>;
    if (o.state !== "done" || !o.verdict) return <div className="muted">{t("The model gave no usable answer.", "Model kullanılabilir bir yanıt vermedi.")}</div>;
    const [label, cls] = verdicts[o.verdict] ?? [o.verdict, ""];
    return (
      <div className="stack model-opinion">
        <div className="row"><b>{t("Model", "Model")}</b><span className={`badge ${cls}`}>{label}</span>
          {o.confidence != null && <span className="muted">{t(`${Math.round(o.confidence * 100)}% sure`, `%${Math.round(o.confidence * 100)} emin`)}</span>}
          {o.page_scanned_at && <span className="muted">{t("page of", "sayfa:")} {new Date(o.page_scanned_at).toLocaleDateString(locale)}</span>}</div>
        {o.primary && <div>{t("Model's categories", "Modelin kategorileri")}: <span className="chip">{name(o.primary)}</span>
          {(o.secondary ?? []).map((c) => <span key={c} className="chip">{name(c)}</span>)}</div>}
        {o.description && <div className="muted" style={{ whiteSpace: "pre-wrap" }}>{o.description}</div>}
        {o.injection && <div className="notice error">{t("The page contains text aimed at automated classifiers: trust the model less here.",
                                                          "Sayfada otomatik sınıflandırıcılara yönelik metin var: burada modele daha az güvenin.")}</div>}
      </div>);
  }
  /** The model's categories as a moderation choice, when they can be applied as they are. */
  function modelChoice(s: Sub): Choice | null {
    const o = s.model_opinion;
    if (!o || o.state !== "done" || !o.primary || !content.includes(o.primary) || isThreat(s)) return null;
    return { primary: o.primary, secondary: (o.secondary ?? []).filter((c) => content.includes(c)).slice(0, MAX_SECONDARY) };
  }
  /** A threat report is settled by accepting or rejecting it; any other submission may get another category. */
  const isThreat = (s: Sub) => [s.category, s.proposed_categories[0]].some((c) => c && risk.has(c));
  function startEditing(s: Sub) {
    const proposed = s.proposed_categories.filter((c) => content.includes(c));
    setChoice({ primary: proposed[0] ?? "", secondary: proposed.slice(1, 1 + MAX_SECONDARY) });
    setEditing(s.id);
  }
  const load = useCallback(async () => {
    const r = await call<Sub[]>(api, "/api/v1/admin/submissions");
    if (r.ok) setItems(r.data); else setError(`${r.message} (${r.code})`);
  }, [api]);
  useEffect(() => { void load(); }, [load]);
  async function act(id: number, action: string, categories?: Choice) {
    const body = categories ? { action, primary: categories.primary,
                                secondary: categories.secondary.filter((c) => c !== categories.primary) } : { action };
    const r = await postConfirmed(api, `/api/v1/admin/submissions/${id}/moderate`, body);
    if (r.ok) setEditing(null);
    if (!r.ok) setError(r.code === "primary_required"
      ? t("The category reported as wrong is the site's main category: accepting would leave it without one. Reject the report, or set a new main category under Review.",
          "Yanlış olduğu bildirilen kategori sitenin ana kategorisi; kabul etmek siteyi ana kategorisiz bırakır. Bildirimi reddedin ya da yeni ana kategoriyi İnceleme'den verin.")
      : `${r.message} (${r.code})`);
    void load();
  }
  /** One button in the main colour, the one the card points at: a threat named in the comment goes to threat review,
   *  the model's categories are applied when it has some, else the submission is accepted as it is. */
  function actions(s: Sub) {
    const m = modelChoice(s);
    const canThreat = !isThreat(s) && s.type !== "new_domain";
    const main = canThreat && s.comment && THREAT_WORDS.test(s.comment) ? "threat" : m ? "model" : "accept";
    const look = (k: string) => (k === main ? "" : "secondary");
    return (
      <div className="mod-actions">
        {canThreat && <button className={look("threat")} style={{ order: main === "threat" ? -1 : 0 }}
                  title={t("Opens a threat review of the domain and scans it again; changes no category",
                           "Alan adı için tehdit incelemesi açar ve yeniden tarar; kategoriyi değiştirmez")}
                  onClick={() => act(s.id, "threat_review")}>{t("Send to threat review", "Tehdit olarak incele")}</button>}
        {m && <button className={look("model")} style={{ order: main === "model" ? -1 : 0 }} onClick={() => act(s.id, "accept", m)}>
          {t("Apply the model's categories", "Modelin önerisini uygula")}</button>}
        <button className={look("accept")} style={{ order: main === "accept" ? -1 : 0 }} onClick={() => act(s.id, "accept")}>
          {m ? t("Apply the submitter's proposal", "Gönderenin önerisini uygula") : t("Accept", "Kabul Et")}</button>
        {!isThreat(s) && editing !== s.id && content.length > 0 && (
          <button className="secondary" onClick={() => startEditing(s)}>{t("Change category", "Kategoriyi değiştir")}</button>)}
        <div className="mod-no">
          <button className="secondary" onClick={() => act(s.id, "reject")}>{t("Reject", "Reddet")}</button>
          <button className="secondary" onClick={() => act(s.id, "spam")}>{t("Spam", "Spam")}</button>
        </div>
      </div>);
  }
  return (
    <div className="stack">
      {error && <div className="notice error">{error}</div>}
      {items.length === 0 ? <div className="notice">{t("Nothing to moderate.", "Moderasyon bekleyen bir şey yok.")}</div> : items.map((s) => (
        <div key={s.id} className="panel mod-card">
          <div className="stack">
          <div className="row"><b className="mod-domain">{s.domain}</b><span className="badge pending">{types[s.type] ?? s.type.replaceAll("_", " ")}</span>
            <span className="muted">{t(`score ${s.score} · reporters for domain ${s.reporters_for_domain}`, `puan ${s.score} · bu alan adını bildiren ${s.reporters_for_domain}`)}</span>
            {s.submitter && (s.submitter.account
              ? <span className={`badge ${s.submitter.trusted ? "verified" : s.submitter.spam ? "danger" : ""}`}
                      title={t("Moderator decisions on this account's earlier submissions", "Bu hesabın önceki gönderilerine verilen moderatör kararları")}>
                  {s.submitter.trusted ? t("trusted", "güvenilir") : t("account", "hesap")} · {t(`${s.submitter.accepted} accepted, ${s.submitter.rejected} rejected`, `${s.submitter.accepted} kabul, ${s.submitter.rejected} ret`)}
                  {s.submitter.spam > 0 && ` · ${s.submitter.spam} spam`}</span>
              : <span className="badge">{t("anonymous", "anonim")}</span>)}</div>
          {s.category && <div>{s.type === "false_positive" ? t("Reported as wrong", "Yanlış olduğu bildirilen") : t("Category in question", "Söz konusu kategori")}:{" "}
            <span className="chip">{name(s.category)}</span></div>}
          {s.type !== "false_positive" && s.proposed_categories.length > 0 && (
            <div>{t("Proposed", "Önerilen")}: {s.proposed_categories.map((c) => <span key={c} className="chip">{name(c)}</span>)}</div>)}
          {s.comment && <div style={{ whiteSpace: "pre-wrap" }}>{s.comment}</div>}
          {!isThreat(s) && s.type !== "new_domain" && s.comment && THREAT_WORDS.test(s.comment) && (
            <div className="notice error">{t("The comment speaks of a threat, but this report can only change a category. Send it to threat review: the page is scanned again, the model looks at it, and you decide under Review.",
                                             "Yorum bir tehditten söz ediyor, ama bu bildirim yalnızca kategoriyi değiştirebilir. Tehdit incelemesine gönderin: sayfa yeniden taranır, model bakar, kararı İnceleme'de siz verirsiniz.")}</div>)}
          {s.evidence.length > 0 && <ul>{s.evidence.map((u) => <li key={u} className="mono">{u}</li>)}</ul>}
          {opinion(s)}
          {editing === s.id && (
            <div className="stack moderation-choice">
              <label>{t("Main category", "Ana kategori")}{" "}
                <select value={choice.primary} onChange={(e) => setChoice({ ...choice, primary: e.target.value })}>
                  <option value="">{t("choose…", "seçin…")}</option>
                  {sorted.map((c) => <option key={c} value={c}>{name(c)}</option>)}
                </select></label>
              <div className="row">{t("Secondary", "İkincil")}:{" "}
                {choice.secondary.filter((c) => c !== choice.primary).map((c) => (
                  <span key={c} className="chip">{name(c)}{" "}
                    <button type="button" className="chip-x" aria-label={t(`remove ${name(c)}`, `${name(c)} kaldır`)}
                            onClick={() => setChoice({ ...choice, secondary: choice.secondary.filter((x) => x !== c) })}>×</button></span>))}
                {choice.secondary.length < MAX_SECONDARY && (
                  <select value="" aria-label={t("add a secondary category", "ikincil kategori ekle")}
                          onChange={(e) => e.target.value && setChoice({ ...choice, secondary: [...choice.secondary, e.target.value] })}>
                    <option value="">{t("+ add", "+ ekle")}</option>
                    {sorted.filter((c) => c !== choice.primary && !choice.secondary.includes(c))
                      .map((c) => <option key={c} value={c}>{name(c)}</option>)}
                  </select>)}</div>
              {s.type === "new_domain" && <div className="muted">{t("Published now as checked by a person; the site is still scanned.",
                                                                     "İnsan kontrollü olarak hemen yayımlanır; site yine taranır.")}</div>}
              <div className="row">
                <button disabled={!choice.primary} onClick={() => act(s.id, "accept", choice)}>
                  {t("Accept with this category", "Bu kategoriyle kabul et")}</button>
                <button className="secondary" onClick={() => setEditing(null)}>{t("Cancel", "Vazgeç")}</button></div>
            </div>)}
          </div>
          {actions(s)}
        </div>
      ))}
    </div>
  );
}

export default function ModerationQueue({ api }: { api: string }) {
  return <KeyGate api={api}>{() => <Queue api={api} />}</KeyGate>;
}
