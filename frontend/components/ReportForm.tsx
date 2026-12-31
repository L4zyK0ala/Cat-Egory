"use client";
import { useState } from "react";
import { call } from "@/lib/client";
import { useT } from "./LocaleProvider";

type Option = { id: string; name: string };

export default function ReportForm({ api, domain, categories, current, risks = [], currentRisks = [] }: {
  api: string; domain: string; categories: Option[]; current: string[];
  risks?: Option[]; currentRisks?: string[];  // security-threat categories, and the flags this domain has now
}) {
  const t = useT();
  const [type, setType] = useState("");
  const [category, setCategory] = useState(current[0] ?? "");
  const [risk, setRisk] = useState(currentRisks[0] ?? "");
  const label = (id: string) => [...categories, ...risks].find((x) => x.id === id)?.name ?? id;
  const [proposed, setProposed] = useState(categories[0]?.id ?? "");
  const [reason, setReason] = useState("");
  const [evidence, setEvidence] = useState("");
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const body: Record<string, unknown> = { domain, type, reason,
      evidence_urls: evidence.split(/\s+/).filter(Boolean).slice(0, 5) };
    // a false alarm is a "wrong category" report naming the security warning
    if (type === "false_alarm") Object.assign(body, { type: "false_positive", category: risk });
    // "the site is dangerous" is a missing security-threat category
    if (type === "threat") Object.assign(body, { type: "false_negative", category: proposed });
    if (type === "false_positive" || type === "false_negative") body.category = type === "false_positive" ? category : proposed;
    if (type === "category_correction") body.proposed_categories = [proposed];
    const r = await call(api, "/api/v1/community/report", { method: "POST", body: JSON.stringify(body), auth: false });
    setBusy(false);
    const applied = r.ok && (r.data as { status?: string }).status === "accepted";
    setStatus(r.ok ? { ok: true, text: applied ? t("Thank you. As a trusted contributor your correction is already applied.", "Teşekkürler. Güvenilir katkıcı olduğunuz için düzeltmeniz hemen uygulandı.")
                                                : t("Thank you. A moderator will review your report.", "Teşekkürler. Bildiriminizi bir moderatör inceleyecek.") }
                   : { ok: false, text: `${r.message} (${r.code})` });
  }

  // a flagged site's visitors most often report the warning, so that comes first
  const kinds: [string, string][] = [
    ...(currentRisks.length > 0 ? [["false_alarm", t("The security warning is wrong, the site is safe", "Güvenlik uyarısı yanlış, site güvenli")]] : []),
    ...(current.length > 0 ? [["false_positive", t("A category is wrong", "Bir kategori yanlış")]] : []),
    ["category_correction", t("The main category should be another one", "Ana kategori başka olmalı")],
    ["false_negative", t("A category is missing", "Bir kategori eksik")],
    ...(risks.length > 0 ? [["threat", t("The site is dangerous", "Site tehlikeli")]] : []),
    ["verification", t("Everything here is right", "Buradaki bilgiler doğru")],
  ] as [string, string][];
  function pickKind(kind: string) {
    setType(kind);
    setStatus(null);
    // a threat can only be reported as missing; the main category must be a content category
    if (kind === "category_correction" && risks.some((r) => r.id === proposed)) setProposed(categories[0]?.id ?? "");
    // visitors wrote "phishing, scam" under "a category is wrong", where a threat cannot be reported
    if (kind === "threat" && !risks.some((r) => r.id === proposed)) setProposed(risks[0]?.id ?? "");
  }

  return (
    <form onSubmit={submit}>
      <fieldset className="report-kinds">
        <legend className="sr-only">{t("What do you want to report?", "Neyi bildirmek istiyorsunuz?")}</legend>
        {kinds.map(([kind, text]) => (
          <label key={kind}><input type="radio" name="report-kind" value={kind} checked={type === kind} onChange={() => pickKind(kind)} />{text}</label>))}
      </fieldset>
      {type && <div className="report-more stack">
      <div className="row">
        {type === "false_positive" && (
          <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label={t("Wrong category", "Yanlış kategori")}>
            {current.map((c) => <option key={c} value={c}>{label(c)}</option>)}
          </select>
        )}
        {type === "false_alarm" && (
          <select value={risk} onChange={(e) => setRisk(e.target.value)} aria-label={t("Wrong warning", "Yanlış uyarı")}>
            {currentRisks.map((c) => <option key={c} value={c}>{label(c)}</option>)}
          </select>
        )}
        {type === "threat" && (
          <select value={proposed} onChange={(e) => setProposed(e.target.value)} aria-label={t("Threat", "Tehdit")}>
            {risks.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
        {(type === "false_negative" || type === "category_correction") && (
          <select value={proposed} onChange={(e) => setProposed(e.target.value)} aria-label={t("Category", "Kategori")}>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            {type === "false_negative" && risks.length > 0 && (
              <optgroup label={t("Security threat (the site is dangerous)", "Güvenlik tehdidi (site tehlikeli)")}>
                {risks.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </optgroup>
            )}
          </select>
        )}
      </div>
      <textarea required minLength={10} maxLength={2000} placeholder={t("What on the site shows this? (min. 10 characters)", "Sitede bunu gösteren ne? (en az 10 karakter)")}
                value={reason} onChange={(e) => setReason(e.target.value)} />
      <input type="text" placeholder={t("Evidence URLs (optional, space separated, max 5)", "Kanıt bağlantıları (isteğe bağlı, boşlukla ayrılmış, en fazla 5)")} value={evidence}
             onChange={(e) => setEvidence(e.target.value)} />
      <div className="row">
        <button type="submit" disabled={busy}>{t("Send Report", "Bildir")}</button>
        {status && <span className={`notice ${status.ok ? "ok" : "error"}`}>{status.text}</span>}
      </div>
      </div>}
    </form>
  );
}
