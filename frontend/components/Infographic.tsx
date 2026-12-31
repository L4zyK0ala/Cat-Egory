"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { call } from "@/lib/client";
import type { Locale } from "@/lib/i18n";
import { Card, SIZE, makeCtx, monthName, postText, slidesFor, type Cat, type Data } from "./InfographicCards";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";

function months(today = new Date()): string[] {
  return Array.from({ length: 12 }, (_, i) => {
    const d = new Date(today.getFullYear(), today.getMonth() - i, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  });
}

async function png(svg: SVGSVGElement): Promise<Blob> {
  const xml = new XMLSerializer().serializeToString(svg);
  const img = new Image();
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
  await img.decode();
  const canvas = document.createElement("canvas");
  canvas.width = SIZE.width; canvas.height = SIZE.height;
  canvas.getContext("2d")!.drawImage(img, 0, 0, SIZE.width, SIZE.height);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("png"))), "image/png"));
}

function save(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function View({ api, site }: { api: string; site: string }) {
  const ui = useT();
  const uiLocale = useLocale();
  const choices = useMemo(() => months(), []);
  const [month, setMonth] = useState(choices[1]);
  const [lang, setLang] = useState<Locale>("tr");
  const [data, setData] = useState<Data | null>(null);
  const [cats, setCats] = useState<Cat[]>([]);
  const [msg, setMsg] = useState("");
  const [skip, setSkip] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const refs = useRef<Record<string, SVGSVGElement | null>>({});
  const text = useRef<HTMLTextAreaElement>(null);

  const load = useCallback(async () => {
    setMsg("");
    const [r, c] = await Promise.all([call<Data>(api, `/api/v1/admin/infographic?month=${month}`),
                                      call<{ items: Cat[] }>(api, "/api/v1/categories", { auth: false })]);
    if (r.ok) setData(r.data); else { setData(null); setMsg(`${r.message} (${r.code})`); }
    if (c.ok) setCats(c.data.items);
  }, [api, month]);
  useEffect(() => { void load(); }, [load]);

  const ctx = useMemo(() => makeCtx(lang, month, site, cats), [cats, lang, month, site]);

  const slides = data ? slidesFor(data) : [];
  const shown = slides.filter((s) => !skip.has(s.id));

  async function download(ids: string[]) {
    setBusy(true);
    try {
      for (const [i, id] of ids.entries()) {
        const svg = refs.current[id];
        if (!svg) continue;
        const page = shown.findIndex((s) => s.id === id) + 1;
        save(await png(svg), `cat-egory-${month}-${page}-${id}.png`);
        if (i < ids.length - 1) await new Promise((r) => setTimeout(r, 300));  // browsers drop rapid downloads
      }
    } catch { setMsg(ui("The image could not be made in this browser.", "Bu tarayıcıda görsel oluşturulamadı.")); }
    setBusy(false);
  }

  async function copy() {
    const value = text.current?.value ?? "";
    try { await navigator.clipboard.writeText(value); setMsg(ui("Post text copied.", "Gönderi metni kopyalandı.")); }
    catch {  // no clipboard API on plain http (the admin UI on the home network): select and copy the old way
      text.current?.select();
      setMsg(document.execCommand("copy") ? ui("Post text copied.", "Gönderi metni kopyalandı.")
                                          : ui("Select the text and copy it.", "Metni seçip kopyalayın."));
    }
  }

  return (
    <div className="stack">
      <div className="row">
        <label>{ui("Month", "Ay")}{" "}
          <select value={month} onChange={(e) => setMonth(e.target.value)}>
            {choices.map((m, i) => <option key={m} value={m}>{monthName(m, uiLocale)}{i === 0 ? ui(" (in progress)", " (sürüyor)") : ""}</option>)}
          </select></label>
        <label>{ui("Card language", "Kart dili")}{" "}
          <select value={lang} onChange={(e) => setLang(e.target.value as Locale)}>
            <option value="tr">Türkçe</option><option value="en">English</option>
          </select></label>
        <button disabled={!data || busy || shown.length === 0} onClick={() => void download(shown.map((s) => s.id))}>
          {ui(`Download All (${shown.length} PNG)`, `Tümünü İndir (${shown.length} PNG)`)}</button>
      </div>
      {data && !data.complete && <div className="notice">{ui("This month is not over yet: the numbers are partial.", "Bu ay henüz bitmedi: sayılar eksik.")}</div>}
      {msg && <div className="notice" role="status">{msg}</div>}
      {data && <>
        <div className="infographic-grid">
          {slides.map((slide) => {
            const { id, en, tr } = slide;
            const page = shown.findIndex((s) => s.id === id) + 1;
            return (
              <figure key={id} className={`infographic-card ${skip.has(id) ? "skipped" : ""}`}>
                <Card ref={(el) => { refs.current[id] = el; }} d={data} c={ctx} slide={slide} page={page || 1} pages={shown.length || 1} />
                <figcaption className="row">
                  <label><input type="checkbox" checked={!skip.has(id)} onChange={(e) => setSkip((s) => {
                    const next = new Set(s); if (e.target.checked) next.delete(id); else next.add(id); return next; })} /> {ui(en, tr)}</label>
                  <button className="secondary" disabled={busy || skip.has(id)} onClick={() => void download([id])}>PNG</button>
                </figcaption>
              </figure>
            );
          })}
        </div>
        <h2>{ui("Post text", "Gönderi metni")}</h2>
        <textarea ref={text} className="infographic-text" readOnly value={postText(data, ctx)} rows={12} />
        <div className="row"><button className="secondary" onClick={() => void copy()}>{ui("Copy", "Kopyala")}</button></div>
      </>}
    </div>
  );
}

export default function Infographic({ api, site }: { api: string; site: string }) {
  return <KeyGate api={api}>{() => <View api={api} site={site} />}</KeyGate>;
}
