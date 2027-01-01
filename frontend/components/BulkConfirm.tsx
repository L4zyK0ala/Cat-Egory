"use client";
import Link from "@/components/SiteLink";
import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "@/lib/client";
import { borrowed } from "@/lib/borrowed";
import { categoryName } from "@/lib/i18n";
import { Screenshot } from "./ReviewQueue";
import VtBadge, { type Vt } from "./VtBadge";
import { useLocale, useT } from "./LocaleProvider";

type Item = { id: number; domain: string; reason: string; page_title: string | null; has_screenshot: boolean; vt?: Vt | null;
  prediction: { primary_category: string | null; description: string | null } | null; suggested_risk: string[] };
type Cat = { id: string; name: string; kind: string; is_group: boolean };
type Out = { confirmed: number[]; refused: { id: number; code: string; message: string }[] };

const PAGE = 12;

/** The candidates people nearly always flag (classification/distill.py "bulk"), a page at a time with their
 *  screenshots: untick what looks wrong, confirm the rest. Each site is its own decision and can be taken back. */
export default function BulkConfirm({ api, reasonText, onChange }:
  { api: string; reasonText: (reason: string) => string; onChange: () => void }) {
  const t = useT();
  const locale = useLocale();
  const [items, setItems] = useState<Item[] | null>(null);
  const [cats, setCats] = useState<Cat[]>([]);
  const [off, setOff] = useState<Set<number>>(new Set());  // unticked: stays open
  const [risk, setRisk] = useState<Record<number, string[]>>({});
  const [passed, setPassed] = useState(0);  // left open on earlier pages of this sitting
  const [last, setLast] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const risks = useMemo(() => cats.filter((c) => c.kind === "risk" && !c.is_group), [cats]);
  const name = useCallback((id: string) => categoryName(locale, id, cats.find((c) => c.id === id)?.name), [cats, locale]);

  const load = useCallback(async (skip: number) => {
    const r = await call<{ items: Item[] }>(api, `/api/v1/admin/reviews?queue=bulk&limit=${PAGE}&skip=${skip}`);
    if (!r.ok) { setItems((xs) => xs ?? []); setMsg({ ok: false, text: `${r.message} (${r.code})` }); return; }
    setItems(r.data.items);
    setOff(new Set());
    setRisk(Object.fromEntries(r.data.items.map((i) => [i.id, i.suggested_risk])));
  }, [api]);
  useEffect(() => {
    void load(0);
    void call<{ items: Cat[] }>(api, "/api/v1/categories", { auth: false }).then((c) => { if (c.ok) setCats(c.data.items); });
  }, [api, load]);

  const chosen = (items ?? []).filter((i) => !off.has(i.id) && (risk[i.id] ?? []).length > 0);

  async function next(skip: number) {
    setPassed(skip);
    await load(skip);
    window.scrollTo({ top: 0 });
  }

  async function confirm() {
    if (busy || chosen.length === 0 || !items) return;
    setBusy(true);
    const r = await call<Out>(api, "/api/v1/admin/reviews/bulk-confirm",
      { method: "POST", body: JSON.stringify({ items: chosen.map((i) => ({ id: i.id, risk: risk[i.id] })) }) });
    if (!r.ok) { setBusy(false); setMsg({ ok: false, text: `${r.message} (${r.code})` }); return; }
    const refused = r.data.refused.filter((x) => x.code !== "already_decided");
    const names = refused.map((x) => items.find((i) => i.id === x.id)?.domain).join(", ");
    setLast(r.data.confirmed);
    setMsg({ ok: refused.length === 0, text: t(`${r.data.confirmed.length} threats confirmed.`, `${r.data.confirmed.length} tehdit onaylandı.`)
      + (refused.length ? " " + t(`Left open, popular or official sites: ${names}. Decide them from their own card.`,
                                  `Açık kaldı, popüler ya da resmî siteler: ${names}. Kendi kartlarından karar verin.`) : "") });
    onChange();
    await next(passed + (items.length - chosen.length) + refused.length);
    setBusy(false);
  }

  /** "Not a threat": the model's category is approved without a flag; with no category the task is only closed. */
  async function harmless(i: Item) {
    if (busy) return;
    setBusy(true);
    const r = await call(api, `/api/v1/admin/reviews/${i.id}/decision`,
      { method: "POST", body: JSON.stringify({ action: i.prediction?.primary_category ? "approve" : "reject", risk: [] }) });
    setBusy(false);
    if (!r.ok) { setMsg({ ok: false, text: `${i.domain}: ${r.message} (${r.code})` }); return; }
    setLast([i.id]);
    setMsg({ ok: true, text: t(`${i.domain}: closed, not a threat.`, `${i.domain}: tehdit değil, kapatıldı.`) });
    onChange();
    const left = (items ?? []).filter((x) => x.id !== i.id);
    if (left.length) setItems(left); else await next(passed);
  }

  async function undo() {
    if (busy || last.length === 0) return;
    setBusy(true);
    let back = 0;
    for (const id of last) if ((await call(api, `/api/v1/admin/reviews/${id}/undo`, { method: "POST" })).ok) back += 1;
    setMsg({ ok: back === last.length, text: t(`${back} of ${last.length} decisions taken back.`, `${last.length} karardan ${back} tanesi geri alındı.`) });
    setLast([]);
    onChange();
    await next(0);
    setBusy(false);
  }

  if (items === null) return <p className="muted">{t("Loading the queue…", "Kuyruk yükleniyor…")}</p>;
  const status = (
    <div className="quick-status bulk-status" role="status">
      {msg && <span className={msg.ok ? "ok" : "error"}>{msg.text}</span>}
      {last.length > 0 && <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => void undo()}>{t("Undo", "Geri Al")}</button>}
    </div>);
  if (items.length === 0) return (<>{status}
    <div className="panel"><p style={{ margin: 0 }}>{passed > 0
      ? <>{t(`That was the last page. ${passed} sites you left open wait here.`, `Son sayfaydı. Açık bıraktığınız ${passed} site burada bekliyor.`)}{" "}
          <button type="button" className="link" onClick={() => void next(0)}>{t("Look again", "Yeniden bak")}</button></>
      : t("Nothing to confirm here.", "Burada onaylanacak bir şey yok.")}</p></div></>);

  return (<>
    {status}
    <p className="muted bulk-lead">{t("Threat lists or VirusTotal name these sites, or the model says why they are dangerous; sites like these were almost always confirmed. Look at the pictures, untick what looks wrong, confirm the rest.",
      "Bu siteler tehdit listelerinde ya da VirusTotal'da geçiyor veya model neden tehlikeli olduklarını söylüyor; benzerleri neredeyse her zaman onaylandı. Görüntülere bakın, yanlış duranın işaretini kaldırın, kalanını onaylayın.")}</p>
    <ul className="bulk-grid">{items.map((i) => {
      const on = !off.has(i.id);
      const kinds = risk[i.id] ?? [];
      return (
        <li key={i.id} className={`panel bulk-card${on ? "" : " off"}`}>
          <label className="bulk-pick">
            <input type="checkbox" checked={on} onChange={() => setOff((s) => { const n = new Set(s); if (on) n.add(i.id); else n.delete(i.id); return n; })} />
            <span className="mono">{i.domain}</span>
          </label>
          <div className="bulk-shot">{i.has_screenshot ? <Screenshot api={api} domain={i.domain} />
            : <p className="muted">{t("No screenshot.", "Ekran görüntüsü yok.")}</p>}</div>
          {i.page_title && <p className="muted bulk-title">“{i.page_title}”</p>}
          <div className="row"><span className="badge pending">{reasonText(i.reason)}</span><VtBadge vt={i.vt} />
            {i.prediction?.primary_category && <span className={`chip${borrowed(i.prediction.primary_category, kinds) ? " cleared" : ""}`}
              title={borrowed(i.prediction.primary_category, kinds) ? t("Will not be set: not this site's own category", "Atanmayacak, bu sitenin kendi kategorisi değil") : undefined}>{name(i.prediction.primary_category)}</span>}</div>
          {i.prediction?.description && <p className="muted bulk-says">“{i.prediction.description}” <i>{t("(model claim)", "(model iddiası)")}</i></p>}
          <div className="risk-pills">{risks.map((c) => (
            <button key={c.id} type="button" aria-pressed={kinds.includes(c.id)} className={`risk-pill${kinds.includes(c.id) ? " active" : ""}`}
                    onClick={() => setRisk((r) => ({ ...r, [i.id]: kinds.includes(c.id) ? kinds.filter((x) => x !== c.id) : [...kinds, c.id] }))}>{name(c.id)}</button>))}</div>
          <div className="row bulk-foot">
            <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => void harmless(i)}>{t("Not a Threat", "Tehdit Değil")}</button>
            <Link className="button secondary btn-sm" href={`/domain/${i.domain}`} target="_blank">{t("Domain page ↗", "Alan adı sayfası ↗")}</Link>
          </div>
        </li>);
    })}</ul>
    <div className="bulk-actions">
      <button type="button" disabled={busy || chosen.length === 0} onClick={() => void confirm()}>
        {t(`Confirm ${chosen.length} Threats`, `${chosen.length} Tehdidi Onayla`)}</button>
      <button type="button" className="secondary" disabled={busy} onClick={() => void next(passed + items.length)}>{t("Skip This Page", "Bu Sayfayı Atla")}</button>
    </div>
  </>);
}
