"use client";
import Link from "@/components/SiteLink";
import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/client";
import KeyGate from "./KeyGate";
import { useLocale, useT } from "./LocaleProvider";
import { categoryName, formatDay, intl } from "@/lib/i18n";
import { BarRows, Legend, LineChart, Stat } from "./Charts";

type DomainDemand = { domain: string; lookups: number; callers: number; days: number; known: boolean;
  classification_status: string | null; primary: string | null };
type FeedDemand = { feed: string; downloads: number; callers: number };
type DayTotal = { day: string; lookups: number; domains: number };
type UsageDay = { day: string; people: number; views: number; lookups: number; list_networks: number; guard_browsers: number };
type Data = { days: number; since: string; known: DomainDemand[]; unknown: DomainDemand[]; feeds: FeedDemand[];
  daily: DayTotal[]; usage: UsageDay[]; min_callers: number };

function View({ api, canAdd }: { api: string; canAdd: boolean }) {
  const t = useT();
  const locale = useLocale();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState("");
  const [allUnknown, setAllUnknown] = useState(false);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const n = (v: number) => v.toLocaleString(intl(locale));

  const load = useCallback(async () => {
    const r = await call<Data>(api, `/api/v1/admin/trends?days=${days}&limit=50`);
    if (r.ok) setData(r.data); else setMsg(`${r.message} (${r.code})`);
  }, [api, days]);
  useEffect(() => { void load(); }, [load]);

  async function add(domain: string) {
    const r = await call<{ created: number; scans_queued: number }>(api, "/api/v1/admin/domains", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ domains: [domain], source: "demand", scan: "new", priority: 5 }) });
    if (r.ok) {
      setAdded((s) => new Set(s).add(domain));
      setMsg(t(`${domain} added; the scan is queued.`, `${domain} eklendi; tarama sıraya alındı.`));
    } else setMsg(`${r.message} (${r.code})`);
  }

  if (!data) return <p className="muted">{msg || t("Loading…", "Yükleniyor…")}</p>;
  const empty = <div className="notice">{t("Nothing counted in this period yet.", "Bu dönemde henüz sayılan bir şey yok.")}</div>;
  const total = data.daily.reduce((a, d) => a + d.lookups, 0);
  const downloads = data.feeds.reduce((a, f) => a + f.downloads, 0);
  const peak = data.daily.reduce<DayTotal | null>((best, d) => (!best || d.lookups > best.lookups ? d : best), null);
  const day = (iso: string) => formatDay(locale, iso);
  const lookupsName = t("Lookups", "Sorgu"), domainsName = t("Distinct domains", "Farklı alan adı");
  const mean = (k: Exclude<keyof UsageDay, "day">) => Math.round(data.usage.reduce((a, d) => a + d[k], 0) / data.usage.length);
  const popular = data.unknown.filter((d) => d.callers > 1);
  const once = data.unknown.length - popular.length;
  const list = allUnknown ? data.unknown : popular;
  return (
    <div className="stack">
      <div className="row">
        <div className="sub-tabs" role="group" aria-label={t("Period", "Dönem")}>
          {[7, 30, 90].map((d) => <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}>{t(`${d} days`, `${d} gün`)}</button>)}</div>
        <span className="muted">{t(`Since ${day(data.since)}`, `${day(data.since)} tarihinden beri`)}</span>
      </div>
      {msg && <div className="notice" role="status">{msg}</div>}
      <div className="stats">
        <Stat label={t("Lookups", "Sorgu")} value={n(total)} spark={data.daily.map((d) => d.lookups)}
              sub={peak ? t(`busiest day ${day(peak.day)}: ${n(peak.lookups)}`, `en yoğun gün ${day(peak.day)}: ${n(peak.lookups)}`) : undefined} />
        <Stat label={t("List downloads", "Liste indirme")} value={n(downloads)} sub={t(`${data.feeds.length} different files`, `${data.feeds.length} farklı dosya`)} />
        <Stat label={t("Looked up but unknown", "Sorgulanan ama kayıtsız")} value={`${n(data.unknown.length)}${data.unknown.length >= 50 ? "+" : ""}`}
              sub={t(`${n(popular.length)} by more than one visitor`, `${n(popular.length)} tanesini birden çok ziyaretçi sordu`)} />
      </div>

      <section className="panel"><h2>{t("People", "Kişiler")}</h2>
        {data.usage.length === 0 ? <p className="muted">{t("Counting has begun. The first day shows here after midnight.", "Sayım başladı. İlk gün gece yarısından sonra burada görünür.")}</p> : (<>
          <div className="stats">
            <Stat label={t("People a day", "Günde kişi")} value={n(mean("people"))} spark={data.usage.map((d) => d.people)} sub={t(`${n(mean("views"))} pages`, `${n(mean("views"))} sayfa`)} />
            <Stat label={t("Domain pages they opened", "Baktıkları alan adı")} value={n(mean("lookups"))} spark={data.usage.map((d) => d.lookups)} sub={t("a day", "günde")} />
            <Stat label={t("Networks that take a list", "Liste alan ağ")} value={n(mean("list_networks"))} spark={data.usage.map((d) => d.list_networks)} sub={t("a day", "günde")} />
            <Stat label="Cat-Egory Guard" value={n(mean("guard_browsers"))} spark={data.usage.map((d) => d.guard_browsers)} sub={t("browsers a day", "günde tarayıcı")} />
          </div>
          <details className="admin-how"><summary>{t("As a table", "Tablo olarak")}</summary><table>
            <thead><tr><th>{t("Day", "Gün")}</th><th className="num">{t("People", "Kişi")}</th><th className="num">{t("Pages", "Sayfa")}</th>
              <th className="num">{t("Domains", "Alan adı")}</th><th className="num">{t("Networks", "Ağ")}</th><th className="num">Guard</th></tr></thead>
            <tbody>{[...data.usage].reverse().map((d) => (
              <tr key={d.day}><td>{day(d.day)}</td><td className="num">{n(d.people)}</td><td className="num">{n(d.views)}</td><td className="num">{n(d.lookups)}</td>
                <td className="num">{n(d.list_networks)}</td><td className="num">{n(d.guard_browsers)}</td></tr>))}</tbody>
          </table></details></>)}
        <p className="muted small">{t("Averages. Pages kept open for two seconds in a browser; known crawlers and browsers that ask not to be tracked are left out. The look-ups below include crawlers.",
          "Ortalamalar. Tarayıcıda iki saniye açık kalan sayfalar sayılır. Bilinen botlar ve izlenmek istemediğini söyleyen tarayıcılar sayılmaz. Aşağıdaki sorgulara botlar da dahildir.")}</p>
      </section>

      {data.daily.length > 1 && (
        <section className="panel"><h2>{t("Per day", "Günlük")}</h2>
          <Legend series={[{ name: lookupsName, tone: "a" }, { name: domainsName, tone: "b" }]} />
          <LineChart label={t("Lookups per day", "Günlük sorgu")} labels={data.daily.map((d) => day(d.day))}
            series={[{ name: lookupsName, tone: "a", values: data.daily.map((d) => d.lookups) }, { name: domainsName, tone: "b", values: data.daily.map((d) => d.domains) }]}
            tip={(i) => (<><strong>{day(data.daily[i].day)}</strong>
              <div><i className="key key-a" />{lookupsName}: {n(data.daily[i].lookups)}</div>
              <div><i className="key key-b" />{domainsName}: {n(data.daily[i].domains)}</div></>)} />
          <details className="admin-how"><summary>{t("As a table", "Tablo olarak")}</summary><table>
            <thead><tr><th>{t("Day", "Gün")}</th><th className="num">{lookupsName}</th><th className="num">{domainsName}</th></tr></thead>
            <tbody>{[...data.daily].reverse().map((d) => (
              <tr key={d.day}><td>{day(d.day)}</td><td className="num">{n(d.lookups)}</td><td className="num">{n(d.domains)}</td></tr>))}</tbody>
          </table></details></section>)}

      <div className="two">
        <section className="panel"><h2>{t("Most looked-up sites", "En çok sorgulanan siteler")}</h2>
          {data.known.length === 0 ? empty : <BarRows limit={12} more={(k) => t(`Show all ${k}`, `Tümünü göster (${k})`)} rows={data.known.map((d) => ({
            key: d.domain, value: d.callers, note: t(`${n(d.lookups)} lookups`, `${n(d.lookups)} sorgu`),
            name: <><Link className="mono" href={`/domain/${encodeURIComponent(d.domain)}`}>{d.domain}</Link> <small className="muted">{d.primary ? categoryName(locale, d.primary, d.primary) : d.classification_status}</small></> }))} />}
          <p className="muted small">{t("Bars: visitors, each day's distinct visitors added up.", "Çubuk: ziyaretçi sayısı, her günün farklı ziyaretçilerinin toplamı.")}</p></section>
        <section className="panel"><h2>{t("Most used lists", "En çok kullanılan listeler")}</h2>
          {data.feeds.length === 0 ? empty : <BarRows limit={12} more={(k) => t(`Show all ${k}`, `Tümünü göster (${k})`)} rows={[...data.feeds].sort((x, y) => y.callers - x.callers).map((f) => ({
            key: f.feed, value: f.callers, note: t(`${n(f.downloads)} requests`, `${n(f.downloads)} istek`), name: <span className="mono">{f.feed}</span> }))} />}
          <p className="muted small">{t("Bars: visitors. Requests also count firewalls that only ask whether a list changed.",
            "Çubuk: ziyaretçi sayısı. İstek sayısına, yalnız listenin değişip değişmediğini soran güvenlik duvarları da dahildir.")}</p></section>
      </div>

      <section className="panel"><h2>{t("Looked up, not in the database", "Sorgulanan ama veritabanında olmayan")}</h2>
        <p className="muted">{t(`Names at least ${data.min_callers} visitors ask for on one day are added and scanned by themselves. Add others here when you want them.`,
          `Aynı gün en az ${data.min_callers} ziyaretçinin sorduğu adlar kendiliğinden eklenip taranır. İstediğiniz diğerlerini buradan ekleyebilirsiniz.`)}</p>
        {data.unknown.length === 0 ? empty : (<>
          {list.length > 0 && <div className="cards-sm"><table>
            <thead><tr><th>{t("Domain", "Alan adı")}</th><th className="num">{t("Visitors", "Ziyaretçi")}</th><th className="num">{lookupsName}</th>
              <th className="num">{t("Days", "Gün")}</th><th></th></tr></thead>
            <tbody>{list.map((d) => (
              <tr key={d.domain}><td className="mono card-title">{d.domain}</td><td className="num" data-label={t("Visitors", "Ziyaretçi")}>{n(d.callers)}</td>
                <td className="num" data-label={lookupsName}>{n(d.lookups)}</td><td className="num" data-label={t("Days", "Gün")}>{d.days}</td>
                <td className="card-actions">{added.has(d.domain) ? <span className="badge ok">{t("Added", "Eklendi")}</span>
                  : canAdd && <button className="secondary btn-sm" onClick={() => add(d.domain)}>{t("Add and scan", "Ekle ve tara")}</button>}</td></tr>))}</tbody>
          </table></div>}
          {once > 0 && !allUnknown && <button type="button" className="secondary btn-sm" onClick={() => setAllUnknown(true)}>
            {t(`Show ${n(once)} more, each asked by one visitor`, `Birer ziyaretçinin sorduğu ${n(once)} adı da göster`)}</button>}</>)}
      </section>
    </div>
  );
}

export default function Trends({ api }: { api: string }) {
  return <KeyGate api={api}>{(me) => <View api={api} canAdd={me.scopes.includes("domains:write")} />}</KeyGate>;
}
