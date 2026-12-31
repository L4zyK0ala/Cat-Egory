"use client";
import { useMemo, useState } from "react";
import { intl } from "@/lib/i18n";
import { useLocale, useT } from "./LocaleProvider";

export type FeedList = { id: string; name: string; description: string; records: number; license: string;
                         formats: { format: string; url: string }[] };
type Group = { id: string; name: string; lists: FeedList[]; note?: string; more?: { href: string; label: string } };

/** The format links of one list: small chips instead of four table rows. */
function Formats({ list }: { list: FeedList }) {
  return (
    <span className="fmt-chips">
      {list.formats.map((f) => (
        <a key={f.format} className="fmt" href={f.url} title={f.url}>{f.format.toUpperCase()}</a>
      ))}
    </span>
  );
}

function Row({ list }: { list: FeedList }) {
  const t = useT();
  const locale = useLocale();
  return (
    <li className={list.records === 0 ? "feed-row empty" : "feed-row"}>
      <div className="feed-name">
        <b>{list.name}</b>
        <span className="muted">{list.description}</span>
      </div>
      <span className="feed-count">{list.records.toLocaleString(intl(locale))} <small>{t("sites", "site")}</small></span>
      <Formats list={list} />
    </li>
  );
}

/** Every single list, folded by group, with a filter box. Empty lists are hidden until asked for. */
export default function FeedBrowser({ groups, allThreats }: { groups: Group[]; allThreats: { url: string; records: number } | null }) {
  const t = useT();
  const locale = useLocale();
  const [query, setQuery] = useState("");
  const [showEmpty, setShowEmpty] = useState(false);
  const q = query.trim().toLocaleLowerCase(intl(locale));
  const shownGroups = useMemo(() => {
    const lower = (s: string) => s.toLocaleLowerCase(intl(locale));
    const all = groups.flatMap((g) => g.lists).filter((l) => showEmpty || l.records > 0);
    // Names first: "kumar" should find Gambling, not every description that says "not gambling". Descriptions
    // only when no name matches (e.g. "bahis" finds Gambling through its description).
    const byName = all.filter((l) => !q || lower(`${l.name} ${l.id}`).includes(q));
    const hits = new Set((byName.length || !q ? byName : all.filter((l) => lower(l.description).includes(q))).map((l) => l.id));
    return groups.map((g) => ({ ...g, shown: g.lists.filter((l) => hits.has(l.id)) })).filter((g) => g.shown.length);
  }, [groups, q, showEmpty, locale]);
  const empty = groups.flatMap((g) => g.lists).filter((l) => l.records === 0).length;

  return (
    <div className="feed-browser">
      <div className="feed-filter row">
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
               placeholder={t("Find a list, e.g. gambling", "Liste bulun, ör. kumar")} aria-label={t("Find a list", "Liste bulun")} />
        {empty > 0 && (
          <label className="muted"><input type="checkbox" checked={showEmpty} onChange={(e) => setShowEmpty(e.target.checked)} />{" "}
            {t(`Show ${empty} empty lists`, `${empty} boş listeyi de göster`)}</label>
        )}
      </div>
      {shownGroups.length === 0 ? <div className="notice">{t("No list matches.", "Eşleşen liste yok.")}</div> : shownGroups.map((g) => {
        const total = g.id === "threats" && allThreats && !q ? allThreats.records : g.shown.reduce((n, l) => n + l.records, 0);
        return (
          <details key={g.id} className="panel feed-group" open={!!q || undefined}>
            <summary>
              <b>{g.name}</b>
              <span className="muted">{t(`${g.shown.length} lists · ${total.toLocaleString("en-GB")} sites`,
                                         `${g.shown.length} liste · ${total.toLocaleString("tr-TR")} site`)}</span>
            </summary>
            {g.id === "threats" && allThreats && !q && <p className="muted small">
              {t("All of them as one DNS zone: ", "Hepsi tek bir DNS bölgesi olarak: ")}<a className="fmt" href={allThreats.url}>security.rpz</a>{" "}
              {t("A site can carry several kinds of threat, so the lists add up to more than the total. A single dangerous page on an otherwise fine site is not in them.",
                 "Bir sitede birden çok tehdit türü olabilir, bu yüzden listelerin toplamı genel toplamdan büyüktür. Zararsız bir sitedeki tek bir tehlikeli sayfa listelere girmez.")}</p>}
            {g.note && <p className="muted small">{g.note}{g.more && <> <a href={g.more.href}>{g.more.label}</a></>}</p>}
            <ul className="feed-rows">{g.shown.map((l) => <Row key={l.id} list={l} />)}</ul>
          </details>
        );
      })}
    </div>
  );
}
