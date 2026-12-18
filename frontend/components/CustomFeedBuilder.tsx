"use client";
import { useMemo, useState } from "react";
import CopyText from "./CopyText";
import { useLocale, useT } from "./LocaleProvider";
import { categoryName } from "@/lib/i18n";

type CatOption = { id: string; name: string };
type Fmt = "rpz" | "txt" | "hosts" | "adblock";

const PRESETS: { id: string; en: string; tr: string; security: boolean; cats: string[] }[] = [
  {
    id: "school",
    en: "School / Education",
    tr: "Okul / Eğitim",
    security: true,
    cats: ["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons",
           "hate-and-discrimination", "proxy-services", "piracy", "gaming", "social-media"],
  },
  {
    id: "sme",
    en: "SME / Office",
    tr: "KOBİ / Ofis",
    security: true,
    cats: ["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons",
           "hate-and-discrimination", "proxy-services", "piracy", "cryptocurrency"],
  },
  {
    id: "family-plus",
    en: "Family + Social Media",
    tr: "Aile + Sosyal Medya",
    security: true,
    cats: ["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons",
           "hate-and-discrimination", "proxy-services", "social-media", "dating"],
  },
  {
    id: "security-only",
    en: "Security Only (CC0)",
    tr: "Yalnızca Güvenlik (CC0)",
    security: true,
    cats: [],
  },
];

/** ``adtech``: the Türkiye ad and tracker lists are published, so they can be mixed in (backend/app/adtech.py). */
export default function CustomFeedBuilder({ base, categories, adtech = false }:
  { base: string; categories: CatOption[]; adtech?: boolean }) {
  const t = useT();
  const locale = useLocale();
  const [selected, setSelected] = useState<string[]>(["adult-content", "gambling", "illegal-gambling", "piracy"]);
  const [security, setSecurity] = useState(true);
  const [ads, setAds] = useState(false);
  const [trackers, setTrackers] = useState(false);
  const [fmt, setFmt] = useState<Fmt>("rpz");

  const validIds = useMemo(() => new Set(categories.map((c) => c.id)), [categories]);

  const toggle = (id: string) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const applyPreset = (p: (typeof PRESETS)[number]) => {
    setSecurity(p.security);
    setSelected(p.cats.filter((c) => validIds.has(c)));
  };

  const url = useMemo(() => {
    const sorted = [...selected].sort();
    const params = new URLSearchParams();
    if (sorted.length > 0) params.set("cats", sorted.join(","));
    if (!security) params.set("security", "false");
    if (adtech && ads) params.set("ads", "true");
    if (adtech && trackers) params.set("trackers", "true");
    const qs = params.toString();
    return `${base}/api/v1/feeds/custom.${fmt}${qs ? `?${qs}` : ""}`;
  }, [base, fmt, security, selected, adtech, ads, trackers]);

  const canBuild = security || selected.length > 0 || (adtech && (ads || trackers));

  return (
    <section id="custom-builder" className="panel stack" style={{ marginTop: 24 }}>
      <div className="section-head">
        <div>
          <h2 style={{ margin: 0 }}>{t("Custom Profile Builder", "Özel liste / profil oluşturucu")}</h2>
          <p className="muted" style={{ margin: "4px 0 0", fontSize: 14 }}>
            {t("Combine any categories into one deterministic URL for BIND, Unbound, Pi-hole, AdGuard, FortiGate or Palo Alto.",
               "İstediğiniz kategorileri birleştirip BIND, Unbound, Pi-hole, AdGuard, FortiGate veya Palo Alto için tek bir sabit URL oluşturun.")}
          </p>
        </div>
        <div className="sub-tabs" role="group" aria-label={t("Format", "Biçim")}>
          {(["rpz", "txt", "hosts", "adblock"] as Fmt[]).map((f) => (
            <button key={f} type="button" aria-pressed={fmt === f} onClick={() => setFmt(f)}>
              {f.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      <div className="row">
        <span className="muted" style={{ fontSize: 13 }}>{t("Templates:", "Şablonlar:")}</span>
        {PRESETS.map((p) => (
          <button key={p.id} type="button" className="secondary btn-sm" onClick={() => applyPreset(p)}>
            {t(p.en, p.tr)}
          </button>
        ))}
        {selected.length > 0 && (
          <button type="button" className="secondary btn-sm" onClick={() => setSelected([])}>
            {t("Clear categories", "Kategorileri temizle")}
          </button>
        )}
      </div>

      <label style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
        <input type="checkbox" checked={security} onChange={(e) => setSecurity(e.target.checked)} />
        {t("Include all confirmed security threats (phishing, malware, scams — CC0)",
           "Tüm onaylanmış güvenlik tehditlerini dahil et (oltalama, zararlı yazılım, dolandırıcılık — CC0)")}
      </label>
      {adtech && (<>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
          <input type="checkbox" checked={ads} onChange={(e) => setAds(e.target.checked)} />
          {t("Include the Türkiye ad list (tr-ads — CC0)", "Türkiye reklam listesini dahil et (tr-ads — CC0)")}
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
          <input type="checkbox" checked={trackers} onChange={(e) => setTrackers(e.target.checked)} />
          {t("Include the Türkiye tracker list (tr-trackers — CC0)", "Türkiye izleyici listesini dahil et (tr-trackers — CC0)")}
        </label>
      </>)}

      <div className="risk-pills">
        {categories.map((c) => {
          const active = selected.includes(c.id);
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={active}
              className={`risk-pill${active ? " active" : ""}`}
              onClick={() => toggle(c.id)}
            >
              {categoryName(locale, c.id, c.name)}
            </button>
          );
        })}
      </div>

      {canBuild ? (
        <div className="stack" style={{ paddingTop: 6 }}>
          <CopyText value={url} />
          <div className="muted" style={{ fontSize: 13 }}>
            {selected.length > 0
              ? t(`Includes ${selected.length} content category(ies)${security ? " + all security threats" : ""}. Licence: CC BY 4.0.`,
                  `${selected.length} içerik kategorisi${security ? " + tüm güvenlik tehditleri" : ""} içerir. Lisans: CC BY 4.0.`)
              : t("Security threats, ads and trackers only. Licence: CC0 1.0 (public domain).",
                  "Yalnız güvenlik tehditleri, reklamlar ve izleyiciler. Lisans: CC0 1.0 (kamu malı).")}
          </div>
        </div>
      ) : (
        <div className="notice">{t("Select at least one category or keep security threats enabled.", "En az bir kategori seçin veya güvenlik tehditlerini açık bırakın.")}</div>
      )}
    </section>
  );
}
