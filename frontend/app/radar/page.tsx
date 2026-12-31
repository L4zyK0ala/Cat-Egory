import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { CatHunt } from "@/components/CatScene";
import CopyText from "@/components/CopyText";
import { api, publicApiUrl } from "@/lib/api";
import { categoryName, formatDay, formatWhen, intl, type Locale } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Category } from "@/lib/types";

export const dynamic = "force-dynamic";

type RadarCount = { key: string; count: number };
type RadarDay = { day: string; count: number };
type RadarThreat = {
  domain: string;
  defanged: string;
  types: string[];
  brand: string | null;
  first_seen: string;
  confirmed_by: "person" | "page-analysis";
};
type RadarData = {
  days: number;
  generated_at: string;
  summary: {
    new_threats: number;
    active_threats: number;
    expired_threats: number;
    median_lifetime_days: number | null;
    published_domains: number;
    verified_domains: number;
    tr_published_domains: number;
  };
  threats_by_type: RadarCount[];
  top_brands: RadarCount[];
  top_suffixes: RadarCount[];
  daily_threats: RadarDay[];
  top_categories_tr: RadarCount[];
  recent_threats: RadarThreat[];
  mobile?: {
    sites: number; live: number; told: number; clean: number; traces: number; listed: number;
    reports: { source: string; title: string; url: string; published_at: string; family: string | null; platforms: string[] }[];
  } | null;
};

const WINDOWS = [7, 30, 90] as const;
const NEWEST = 10;  // the rest folds away

const THREAT_EN: Record<string, string> = {
  phishing: "Phishing",
  scam: "Scam",
  malware: "Malware",
  fraud: "Fraud",
  "command-and-control": "Command & control",
  "malicious-downloads": "Malicious downloads",
  suspicious: "Suspicious",
  "lookalike-domain": "Look-alike domain",
};

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/radar" },
    title: t("Threat Radar", "Tehdit radarı"),
    description: t(
      "Live public view of confirmed phishing, scam and malware domains, impersonated brands, .tr web trends, and RSS/MISP feeds.",
      "Onaylanmış oltalama, dolandırıcılık ve zararlı yazılım alan adları, taklit edilen markalar, .tr web eğilimleri ve RSS/MISP akışları.",
    ),
  };
}

function DailyChart({ locale, rows }: { locale: Locale; rows: RadarDay[] }) {
  if (rows.length === 0) return null;
  const max = Math.max(1, ...rows.map((r) => r.count));
  const width = 760;
  const height = 180;
  const padL = 34;
  const padR = 12;
  const padT = 14;
  const padB = 28;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const step = plotW / rows.length;
  const barW = Math.max(2, step - (rows.length > 40 ? 2 : 5));
  const labelEvery = rows.length <= 10 ? 1 : rows.length <= 35 ? 5 : 15;
  const ticks = [0, Math.ceil(max / 2), max];
  const uniqueTicks = [...new Set(ticks)];

  return (
    <div className="chart radar-daily">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={rows.map((r) => `${formatDay(locale, r.day)}: ${r.count}`).join(", ")}>
        {uniqueTicks.map((v) => {
          const y = padT + plotH - (v / max) * plotH;
          return (
            <g key={v}>
              <line className="grid" x1={padL} x2={width - padR} y1={y} y2={y} />
              <text className={v === 0 ? "axis zero" : "axis"} x={padL - 8} y={y + 4} textAnchor="end">{v}</text>
            </g>
          );
        })}
        {rows.map((r, i) => {
          const h = (r.count / max) * plotH;
          const x = padL + i * step + (step - barW) / 2;
          const y = padT + plotH - h;
          const showLabel = i === 0 || i === rows.length - 1 || i % labelEvery === 0;
          return (
            <g key={r.day}>
              <rect
                x={x}
                y={h > 0 ? y : padT + plotH - 1}
                width={barW}
                height={Math.max(h, r.count > 0 ? 2 : 1)}
                rx={Math.min(3, barW / 2)}
                fill={r.count > 0 ? "var(--red)" : "var(--sand)"}
              >
                <title>{`${formatDay(locale, r.day)}: ${r.count}`}</title>
              </rect>
              {showLabel && (
                <text className="axis" x={x + barW / 2} y={height - 8} textAnchor="middle">
                  {formatDay(locale, r.day)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default async function RadarPage({
  searchParams,
}: {
  searchParams: Promise<{ days?: string }>;
}) {
  const { locale, t } = await getT();
  const params = await searchParams;
  const requested = Number(params.days);
  const days: 7 | 30 | 90 = requested === 7 || requested === 90 ? requested : 30;

  let data: RadarData | null = null;
  let catNames: Record<string, string> = {};
  try {
    const [radar, cats] = await Promise.all([
      api<RadarData>(`/api/v1/radar?days=${days}`, 300),
      api<{ items: Category[] }>("/api/v1/categories", 3600),
    ]);
    data = radar;
    catNames = Object.fromEntries(cats.items.map((c) => [c.id, categoryName(locale, c.id, c.name)]));
  } catch {
    data = null;
  }

  if (!data) {
    return (
      <div className="notice error">
        {t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}
      </div>
    );
  }

  const base = publicApiUrl();
  const rssUrl = `${base}/api/v1/feeds/threats.rss`;
  const n = (v: number) => v.toLocaleString(intl(locale));
  const typeLabel = (k: string) => categoryName(locale, k, THREAT_EN[k] ?? k);
  const s = data.summary;

  const maxType = Math.max(1, ...data.threats_by_type.map((x) => x.count));
  const maxBrand = Math.max(1, ...data.top_brands.map((x) => x.count));
  const maxSuffix = Math.max(1, ...data.top_suffixes.map((x) => x.count));
  const maxTrCat = Math.max(1, ...data.top_categories_tr.map((x) => x.count));

  const bars = (rows: RadarCount[], label: (k: string) => React.ReactNode, max: number) => rows.map((x) => (
    <div className="bar" key={x.key}><span>{label(x.key)}</span><div className="track"><div className="fill" style={{ width: `${(x.count / max) * 100}%` }} /></div>
      <span className="num">{n(x.count)}</span></div>));
  const rows = (items: RadarThreat[]) => items.map((item) => (
    <tr key={item.domain}>
      <td className="mono"><Link href={`/domain/${item.domain}`}>{item.defanged}</Link></td>
      <td>{item.types.map(typeLabel).join(", ")}</td>
      <td>{item.brand ?? <span className="muted">–</span>}</td>
      <td className="muted">{item.confirmed_by === "person" ? t("a person", "bir kişi") : t("proof on the page", "sayfadaki kanıt")}</td>
      <td className="num muted when">{formatWhen(locale, item.first_seen, false)}</td>
    </tr>));
  const m = data.mobile;
  const nothing = <p className="muted">{t("Nothing in this window.", "Bu dönemde kayıt yok.")}</p>;

  return (
    <div className="radar">
      <div className="page-head">
        <div>
          <h1>{t("Threat Radar", "Tehdit radarı")}</h1>
          <p className="lead">{t("Phishing, scam and malware sites we confirmed, the brands they copy and the attacks on phones.",
                                 "Onayladığımız oltalama, dolandırıcılık ve zararlı yazılım siteleri, taklit ettikleri markalar ve telefonlara yönelik saldırılar.")}</p>
          <nav className="pill-nav" aria-label={t("Time window", "Zaman aralığı")}>
            {WINDOWS.map((w) => <Link key={w} href={w === 30 ? "/radar" : `/radar?days=${w}`} aria-current={days === w ? "page" : undefined}>{t(`Last ${w} days`, `Son ${w} gün`)}</Link>)}
          </nav>
        </div>
        <CatHunt />
      </div>

      <section className="panel radar-top">
        <div>
          <h2><strong>{n(s.new_threats)}</strong> {t("new threat sites", "yeni tehdit sitesi")}</h2>
          <DailyChart locale={locale} rows={data.daily_threats} />
        </div>
        <dl>
          <div><dt>{t("On the list now", "Şu an listede")}</dt><dd>{n(s.active_threats)}</dd></div>
          <div><dt>{t(`Gone in ${days} days`, `${days} günde kapanan`)}</dt><dd>{n(s.expired_threats)}</dd></div>
          {s.median_lifetime_days != null && <div><dt>{t("Half of them lived at most", "Yarısının ömrü en çok")}</dt><dd>{t(`${s.median_lifetime_days.toLocaleString("en-GB")} days`, `${s.median_lifetime_days.toLocaleString("tr-TR")} gün`)}</dd></div>}
        </dl>
        <p className="muted small">{t("Only whole sites that we confirmed. Flags taken back are not counted.", "Yalnız tamamını onayladığımız siteler. Geri çekilen işaretler sayılmaz.")}</p>
      </section>

      <div className="radar-two">
        <section><h2>{t("Whose name do they use?", "Kimin adını kullanıyorlar?")}</h2>{data.top_brands.length ? bars(data.top_brands, (k) => k, maxBrand) : nothing}</section>
        <section><h2>{t("What do they do?", "Ne yapıyorlar?")}</h2>{data.threats_by_type.length ? bars(data.threats_by_type, typeLabel, maxType) : nothing}
          <p className="muted small">{t("A site can do several things, so these add up to more than the number of sites.", "Bir site birden çok şey yapabilir, bu yüzden toplam site sayısından büyüktür.")}</p></section>
      </div>

      {m && (
        <section className="phones" id="mobile">
          <div>
            <h2>{t("Attacks on phones", "Telefonlara yönelik saldırılar")}</h2>
            <p>{t("Attack code is planted in ordinary websites and waits for phones. We look for its published traces in every home page we scan. These sites are victims: we tell their owners and name none here.",
                  "Saldırı kodu sıradan sitelere yerleştirilip telefonları bekler. Taradığımız her ana sayfada bunun yayımlanmış izlerini ararız. Bu siteler mağdurdur: sahiplerine haber verir, adlarını burada yazmayız.")}</p>
            <p className="soft">{t("Our crawler is a desktop browser, so code that only phones receive stays unseen. No trace does not mean clean. Keep your phone updated.",
                                  "Tarayıcımız masaüstü tarayıcısı olduğu için yalnız telefonlara gönderilen kodu göremez. İz bulunmaması temiz olduğu anlamına gelmez. Telefonunuzu güncel tutun.")}</p>
          </div>
          <dl>
            <div><dt>{t("Traces we look for", "Aradığımız iz")}</dt><dd>{n(m.traces)}</dd></div>
            <div><dt>{t("Sites with a trace", "İz bulunan site")}</dt><dd>{n(m.sites)}</dd></div>
            <div><dt>{t("Owners told", "Haber verilen")}</dt><dd>{n(m.told)}</dd></div>
            <div><dt>{t("Clean again", "Temizlenen")}</dt><dd>{n(m.clean)}</dd></div>
          </dl>
          {m.reports.length > 0 && (
            <details>
              <summary>{t(`The research we learn from (${m.reports.length})`, `Öğrendiğimiz araştırmalar (${m.reports.length})`)}</summary>
              <ul className="mobile-reports">{m.reports.map((r) => (
                <li key={r.url}><a href={r.url} target="_blank" rel="noopener noreferrer" lang="en">{r.title}</a>
                  <span className="soft">{r.source} · {formatWhen(locale, r.published_at, false)}{r.family && ` · ${r.family}`}</span></li>))}</ul>
            </details>)}
        </section>
      )}

      <section>
        <h2>{t("The newest ones", "En yeniler")}</h2>
        {data.recent_threats.length === 0 ? nothing : (<>
          <div className="panel"><table className="recent">
            <thead><tr><th>{t("Site, made harmless", "Site, etkisiz yazımıyla")}</th><th>{t("What it is", "Ne olduğu")}</th><th>{t("Copies", "Taklit ettiği")}</th>
              <th>{t("Confirmed by", "Onaylayan")}</th><th className="num">{t("First seen", "İlk görülme")}</th></tr></thead>
            <tbody>{rows(data.recent_threats.slice(0, NEWEST))}</tbody>
          </table></div>
          {data.recent_threats.length > NEWEST && (
            <details className="more-rows"><summary>{t(`${data.recent_threats.length - NEWEST} more`, `${data.recent_threats.length - NEWEST} tane daha`)}</summary>
              <div className="panel"><table className="recent"><tbody>{rows(data.recent_threats.slice(NEWEST))}</tbody></table></div></details>)}
          <p className="muted small">{t("A click opens our own warning page, never the site itself.", "Tıklayınca bizim uyarı sayfamız açılır, sitenin kendisi değil.")}</p></>)}
      </section>

      <div className="radar-two">
        <section><h2>{t("Which endings?", "Hangi uzantılar?")}</h2>{data.top_suffixes.length ? bars(data.top_suffixes, (k) => <span className="mono">{k}</span>, maxSuffix) : nothing}</section>
        <section><h2>{t("What is on .tr?", ".tr'de ne var?")}</h2>{data.top_categories_tr.length ? bars(data.top_categories_tr, (k) => <Link href={`/categories/${k}`}>{catNames[k] ?? k}</Link>, maxTrCat) : nothing}
          <p className="muted small">{t(`All ${n(s.tr_published_domains)} published .tr sites, not only threats.`, `Yalnız tehditler değil, yayımlanan ${n(s.tr_published_domains)} .tr sitesinin tamamı.`)}</p></section>
      </div>

      <section className="panel follow">
        <div><h2>{t("Follow new threats", "Yeni tehditleri izleyin")}</h2>
          <p className="muted">{t("In an RSS reader, Slack or Teams. Add ?brand=PayPal to follow one brand. Public domain (CC0).", "RSS okuyucuda, Slack ya da Teams'te. Tek marka için sonuna ?brand=PayPal ekleyin. Kamu malı (CC0).")}</p>
          <CopyText value={rssUrl} /></div>
        <p><Link className="button" href="/setup/soc">{t("MISP and SIEM setup", "MISP ve SIEM kurulumu")}</Link></p>
      </section>
      <p className="muted small">{t("Updated", "Güncelleme:")} {formatWhen(locale, data.generated_at)} (GMT+3)</p>
    </div>
  );
}
