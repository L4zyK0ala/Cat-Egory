"use client";
import Link from "@/components/SiteLink";
import { useEffect, useState } from "react";
import { call } from "@/lib/client";
import { categoryName, intl } from "@/lib/i18n";
import { useLocale, useT } from "./LocaleProvider";

type CampaignDomain = { domain: string; defanged: string; types: string[]; first_seen: string };
type Campaign = {
  kind: "content" | "ip" | "ns";
  key: string;
  size: number;
  brands: string[];
  types: string[];
  domains: CampaignDomain[];
};

export default function CampaignsPanel({ api }: { api: string }) {
  const t = useT();
  const locale = useLocale();
  const [days, setDays] = useState(30);
  const [items, setItems] = useState<Campaign[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    let alive = true;
    setItems(null);
    call<{ items: Campaign[] }>(api, `/api/v1/admin/threats/campaigns?days=${days}`).then((r) => {
      if (!alive) return;
      if (r.ok) { setItems(r.data.items); setErr(""); }
      else setErr(`${r.message} (${r.code})`);
    });
    return () => { alive = false; };
  }, [api, days]);

  const kindLabel = (k: Campaign["kind"]) =>
    k === "content" ? t("Page Template", "Sayfa Şablonu")
      : k === "ip" ? t("Origin IP", "Kaynak IP")
      : t("Dedicated NS", "Özel NS");

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <p className="muted" style={{ margin: 0 }}>
          {t("Active confirmed threats sharing identical page text, non-CDN origin IP, or dedicated nameservers.",
             "Aynı sayfa metnini, CDN dışı kaynak IP'yi veya özel ad sunucularını paylaşan aktif onaylı tehdit kümeleri.")}
        </p>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t("Window", "Dönem")}>
          {[7, 30, 90].map((d) => <option key={d} value={d}>{t(`Last ${d} days`, `Son ${d} gün`)}</option>)}
        </select>
      </div>
      {err && <div className="notice error">{err}</div>}
      {!items ? (
        <p className="muted">{t("Loading campaigns…", "Kampanyalar yükleniyor…")}</p>
      ) : items.length === 0 ? (
        <div className="notice">{t("No multi-domain threat clusters found in this window.", "Bu dönemde çoklu alan adlı tehdit kümesi bulunamadı.")}</div>
      ) : (
        items.map((c) => (
          <div className="panel stack" key={`${c.kind}:${c.key}`}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row">
                <span className={`badge ${c.kind === "content" ? "danger" : "pending"}`}>{kindLabel(c.kind)}</span>
                <span className="mono" style={{ fontWeight: 700 }}>{c.key}</span>
                <span className="badge">{c.size} {t("domains", "alan adı")}</span>
              </div>
              <div className="row">
                {c.brands.map((b) => <span key={b} className="chip primary">{b}</span>)}
                {c.types.map((tp) => <span key={tp} className="chip">{categoryName(locale, tp, tp)}</span>)}
              </div>
            </div>
            <table>
              <thead>
                <tr>
                  <th>{t("Domain (defanged)", "Alan adı (etkisiz)")}</th>
                  <th>{t("Types", "Türler")}</th>
                  <th>{t("First seen", "İlk görülme")}</th>
                </tr>
              </thead>
              <tbody>
                {c.domains.map((d) => (
                  <tr key={d.domain}>
                    <td className="mono"><Link href={`/domain/${d.domain}`} target="_blank">{d.defanged}</Link></td>
                    <td>{d.types.map((tp) => categoryName(locale, tp, tp)).join(", ")}</td>
                    <td>{new Date(d.first_seen).toLocaleDateString(intl(locale), { dateStyle: "medium" })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))
      )}
    </div>
  );
}
