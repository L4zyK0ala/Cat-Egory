"use client";
import { useMemo, useState } from "react";
import { formatDay, intl } from "@/lib/i18n";
import { useLocale, useT } from "./LocaleProvider";

export type AdtechEntry = { name: string; scope: "registrable" | "host" | "hosts"; blocks: string[]; list: "tr-ads" | "tr-trackers";
  kind: "ads" | "popunder" | "tracking"; listed_at: string; turkish_sites: number; request_types: string[];
  decided_by: "person" | "auto"; confidence: number | null; tested_at: string | null };
const STEP = 25;

/** Every listed name with its evidence: found by typing, shown in pieces (all at once it was 24,000 pixels long). */
export default function AdtechTable({ entries }: { entries: AdtechEntry[] }) {
  const t = useT();
  const locale = useLocale();
  const [query, setQuery] = useState("");
  const [list, setList] = useState<"" | AdtechEntry["list"]>("");
  const [shown, setShown] = useState(STEP);
  const n = (v: number) => v.toLocaleString(intl(locale));
  const q = query.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/.*$/, "");
  const sorted = useMemo(() => [...entries].sort((a, b) => b.turkish_sites - a.turkish_sites || a.name.localeCompare(b.name)), [entries]);
  // a host such as stats.g.doubleclick.net finds the name that blocks it
  const hits = sorted.filter((e) => (!list || e.list === list) && (!q || e.name.includes(q) || q.endsWith(`.${e.name}`) || e.blocks.some((h) => h.includes(q))));
  const count = (l: AdtechEntry["list"]) => entries.filter((e) => e.list === l).length;
  const kind = (k: AdtechEntry["kind"]) => (k === "ads" ? t("ads", "reklam") : k === "popunder" ? "pop-under" : t("tracker", "izleyici"));
  return (
    <>
      <div className="feed-filter row">
        <input type="search" value={query} onChange={(e) => { setQuery(e.target.value); setShown(STEP); }} spellCheck={false} autoCapitalize="none"
               placeholder={t("Find a name, e.g. doubleclick.net", "Ad bulun, ör. doubleclick.net")} aria-label={t("Find a name", "Ad bulun")} />
        <div className="sub-tabs" role="group" aria-label={t("List", "Liste")}>
          {([["", t("All", "Hepsi"), entries.length], ["tr-ads", t("Ads", "Reklam"), count("tr-ads")], ["tr-trackers", t("Trackers", "İzleyici"), count("tr-trackers")]] as const).map(([id, label, c]) => (
            <button key={id} type="button" aria-pressed={list === id} onClick={() => { setList(id); setShown(STEP); }}>{label} ({n(c)})</button>))}
        </div>
      </div>
      {hits.length === 0 ? <div className="notice">{t("Not on either list.", "İki listede de yok.")}</div> : (
        <div className="panel"><table className="adtech-table">
          <thead><tr><th>{t("Name", "Ad")}</th><th className="num">{t("Turkish sites", "Türk sitesi")}</th>
            <th>{t("Loaded as", "Yükleme türü")}</th><th>{t("Decided by", "Karar")}</th></tr></thead>
          <tbody>{hits.slice(0, shown).map((e) => (
            <tr key={e.name}>
              <td><b className="mono">{e.name}</b>
                <div className="muted small">{kind(e.kind)} · {e.scope === "registrable" ? t("with its subdomains", "alt alan adlarıyla birlikte")
                  : e.scope === "host" ? t("this host only", "yalnız bu ad") : <>{t("only: ", "yalnız: ")}{e.blocks.slice(0, 4).join(", ")}{e.blocks.length > 4 ? ` +${n(e.blocks.length - 4)}` : ""}</>}</div></td>
              <td className="num">{n(e.turkish_sites)}</td>
              <td className="muted">{e.request_types.join(", ")}</td>
              <td className="muted">{e.decided_by === "auto" ? t(`automatic${e.confidence !== null ? `, ${Math.round(e.confidence * 100)}% sure` : ""}`,
                                                               `otomatik${e.confidence !== null ? `, %${Math.round(e.confidence * 100)} emin` : ""}`) : t("a person", "bir kişi")}
                <div className="small">{e.tested_at ? t(`tested ${formatDay(locale, e.tested_at)}`, `${formatDay(locale, e.tested_at)} denendi`)
                  : t(`listed ${formatDay(locale, e.listed_at)}`, `${formatDay(locale, e.listed_at)} eklendi`)}</div></td>
            </tr>))}</tbody>
        </table></div>)}
      {hits.length > shown && <p><button type="button" className="secondary" onClick={() => setShown(shown + STEP * 2)}>
        {t(`Show more (${n(hits.length - shown)} left)`, `Daha fazla göster (${n(hits.length - shown)} kaldı)`)}</button></p>}
    </>
  );
}
