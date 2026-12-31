"use client";
import { useState } from "react";
import { call } from "@/lib/client";
import { useT } from "./LocaleProvider";

export default function SuggestForm({ api, initial, categories }: {
  api: string; initial: string; categories: { id: string; name: string }[];
}) {
  const t = useT();
  const [domain, setDomain] = useState(initial);
  const [category, setCategory] = useState("");
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <form className="panel stack" onSubmit={async (e) => {
      e.preventDefault();
      const r = await call(api, "/api/v1/community/submit", { method: "POST", auth: false,
        body: JSON.stringify({ domain, proposed_categories: category ? [category] : [], comment: comment || null }) });
      setStatus(r.ok ? { ok: true, text: t("Thank you. Most suggestions are scanned on their own, Ahmet looks at the rest.", "Teşekkürler. Önerilerin çoğu kendiliğinden taranır, kalanına Ahmet bakar.") }
                     : { ok: false, text: `${r.message} (${r.code})` });
    }}>
      <div className="suggest-fields">
      <label>{t("Site", "Site")}<input type="text" required placeholder="example.com" autoCapitalize="none" spellCheck={false} value={domain} onChange={(e) => setDomain(e.target.value)} /></label>
      <label>{t("Category, if you know it", "Biliyorsanız kategorisi")}<select value={category} onChange={(e) => setCategory(e.target.value)}>
        <option value="">{t("Not sure", "Emin değilim")}</option>
        {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select></label>
      <label className="wide">{t("A note, if you like", "İsterseniz bir not")}<textarea maxLength={2000} rows={3} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
      </div>
      <div className="row"><button type="submit">{t("Suggest", "Öner")}</button>
        {status && <span className={`notice ${status.ok ? "ok" : "error"}`}>{status.text}</span>}</div>
    </form>
  );
}
