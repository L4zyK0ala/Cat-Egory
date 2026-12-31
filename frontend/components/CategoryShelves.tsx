"use client";
import { useState, type ReactNode } from "react";
import { intl } from "@/lib/i18n";
import { useLocale, useT } from "./LocaleProvider";
import Link from "./SiteLink";

export type ShelfItem = { id: string; name: string; description: string; sites: number; icon: ReactNode };
export type ShelfGroup = { id: string; name: string; risk: boolean; items: ShelfItem[] };

/** Every category on the board of its group, found by name or by what its description says ("bahis" finds gambling). */
export default function CategoryShelves({ groups }: { groups: ShelfGroup[] }) {
  const t = useT();
  const locale = useLocale();
  const [query, setQuery] = useState("");
  const lower = (s: string) => s.toLocaleLowerCase(intl(locale));
  const n = (v: number) => v.toLocaleString(intl(locale));
  const q = lower(query.trim());
  const shown = groups.map((g) => ({ ...g, items: g.items.filter((c) => !q || lower(`${c.name} ${c.id} ${c.description}`).includes(q)) })).filter((g) => g.items.length > 0);
  return (
    <>
      <div className="feed-filter row"><input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder={t("Find a category, e.g. bank", "Kategori bulun, ör. banka")} aria-label={t("Find a category", "Kategori bulun")} /></div>
      {!q && <nav className="jump" aria-label={t("Groups", "Gruplar")}>{groups.map((g) => <a key={g.id} href={`#${g.id}`}>{g.name}</a>)}</nav>}
      {shown.length === 0 && <div className="notice">{t("No category matches.", "Eşleşen kategori yok.")}</div>}
      {shown.map((g) => (
        <section key={g.id} id={g.id} className={`board ${g.risk ? "risk" : ""}`}>
          <h2><span>{g.name}</span></h2>
          {g.risk && <p className="muted">{t("A verdict on the site, not its subject. It takes Ahmet's confirmation or proof on the page. Their pages list dangerous addresses: do not visit them.",
                                             "Sitenin konusu değil, hakkındaki karar. Ahmet'in onayı ya da sayfadaki kanıt gerekir. Bu sayfalarda tehlikeli adresler var, ziyaret etmeyin.")}</p>}
          <ul>{g.items.map((c) => (
            <li key={c.id}><Link href={`/categories/${c.id}`}>{c.icon}<span><b>{c.name}</b> <small>{n(c.sites)}</small><span className="muted">{c.description}</span></span></Link></li>))}</ul>
        </section>))}
    </>
  );
}
