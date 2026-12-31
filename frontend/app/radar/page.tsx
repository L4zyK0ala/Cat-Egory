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
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Daily confirmed threats">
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
  const mispUrl = `${base}/api/v1/feeds/misp/manifest.json`;
  const n = (v: number) => v.toLocaleString(intl(locale));
  const typeLabel = (k: string) => categoryName(locale, k, THREAT_EN[k] ?? k);
  const s = data.summary;

  const maxType = Math.max(1, ...data.threats_by_type.map((x) => x.count));
  const maxBrand = Math.max(1, ...data.top_brands.map((x) => x.count));
  const maxSuffix = Math.max(1, ...data.top_suffixes.map((x) => x.count));
  const maxTrCat = Math.max(1, ...data.top_categories_tr.map((x) => x.count));

  return (
    <div className="about">
      <div className="page-head">
        <div>
          <h1>{t("Threat Radar", "Tehdit radarı")}</h1>
          <p className="lead">
            {t(
              "Live snapshot of confirmed domain threats found by Cat-Egory, impersonated brands, .tr web trends and open SOC feeds.",
              "Cat-Egory tarafından onaylanan alan adı tehditleri, taklit edilen markalar, .tr web eğilimleri ve açık SOC akışları.",
            )}
          </p>
        </div>
        <CatHunt />
        <nav className="pill-nav" aria-label={t("Time window", "Zaman aralığı")}>
          {WINDOWS.map((w) => (
            <Link
              key={w}
              href={w === 30 ? "/radar" : `/radar?days=${w}`}
              aria-current={days === w ? "page" : undefined}
            >
              {t(`Last ${w} days`, `Son ${w} gün`)}
            </Link>
          ))}
        </nav>
      </div>

      <div className="tiles" style={{ marginTop: 18 }}>
        <div className="panel tile">
          <div className="label">{t(`New threats (${days}d)`, `Yeni tehdit (${days} gün)`)}</div>
          <div className="value">{n(s.new_threats)}</div>
        </div>
        <div className="panel tile">
          <div className="label">{t("Active threats now", "Şu an aktif tehdit")}</div>
          <div className="value">{n(s.active_threats)}</div>
        </div>
        <div className="panel tile">
          <div className="label">{t(`Expired (${days}d)`, `Kapanan (${days} gün)`)}</div>
          <div className="value">{n(s.expired_threats)}</div>
          <div className="muted small">
            {s.median_lifetime_days == null
              ? t("median lifetime –", "ortanca ömür –")
              : t(`median ${s.median_lifetime_days} d`, `ortanca ${s.median_lifetime_days} gün`)}
          </div>
        </div>
        <div className="panel tile">
          <div className="label">{t("Published .tr sites", "Yayımlanan .tr site")}</div>
          <div className="value">{n(s.tr_published_domains)}</div>
          <div className="muted small">
            {t(`of ${n(s.published_domains)} total`, `toplam ${n(s.published_domains)} içinde`)}
          </div>
        </div>
      </div>

      <h2>{t(`Daily confirmed threats (${days} days)`, `Günlük onaylanan tehditler (${days} gün)`)}</h2>
      <div className="panel">
        <DailyChart locale={locale} rows={data.daily_threats} />
        <p className="muted chart-note">
          {t(
            "Counts include only threats Cat-Egory confirmed for a whole domain (CC0 1.0). Withdrawn flags are not counted.",
            "Sayılar yalnızca Cat-Egory'nin alan adının tamamı için onayladığı tehditleri (CC0 1.0) içerir. Geri çekilen işaretler sayılmaz.",
          )}
        </p>
      </div>

      <div className="grid2 equal-panels" style={{ marginTop: 24 }}>
        <section>
          <h2>{t("Most Impersonated Brands", "En çok taklit edilen markalar")}</h2>
          <div className="panel">
            {data.top_brands.length === 0 ? (
              <p className="muted">{t("No brand impersonation recorded in this window.", "Bu dönemde kaydedilmiş marka taklidi yok.")}</p>
            ) : (
              data.top_brands.map((b) => (
                <div className="bar" key={b.key}>
                  <span>{b.key}</span>
                  <div className="track">
                    <div className="fill" style={{ width: `${(b.count / maxBrand) * 100}%` }} />
                  </div>
                  <span className="num">{n(b.count)}</span>
                </div>
              ))
            )}
          </div>
        </section>

        <section>
          <h2>{t("Threats by Type", "Türlere göre tehditler")}</h2>
          <div className="panel">
            {data.threats_by_type.length === 0 ? (
              <p className="muted">{t("No confirmed threats in this window.", "Bu dönemde onaylanmış tehdit yok.")}</p>
            ) : (
              <>
                {data.threats_by_type.map((x) => (
                  <div className="bar" key={x.key}>
                    <span>{typeLabel(x.key)}</span>
                    <div className="track">
                      <div className="fill" style={{ width: `${(x.count / maxType) * 100}%` }} />
                    </div>
                    <span className="num">{n(x.count)}</span>
                  </div>
                ))}
                <p className="muted chart-note">
                  {t(
                    "One domain may carry more than one threat type (e.g. phishing and brand impersonation), so type totals can exceed the distinct domain count.",
                    "Tek bir alan adı birden fazla tehdit türü taşıyabilir (ör. oltalama ve marka taklidi); bu nedenle tür toplamları benzersiz alan adı sayısını aşabilir.",
                  )}
                </p>
              </>
            )}
          </div>
        </section>
      </div>

      <div className="grid2 equal-panels" style={{ marginTop: 12 }}>
        <section>
          <h2>{t("Most Abused Extensions", "En çok kullanılan uzantılar")}</h2>
          <div className="panel">
            {data.top_suffixes.length === 0 ? (
              <p className="muted">{t("No data in this window.", "Bu dönemde veri yok.")}</p>
            ) : (
              data.top_suffixes.map((x) => (
                <div className="bar" key={x.key}>
                  <span className="mono">{x.key}</span>
                  <div className="track">
                    <div className="fill" style={{ width: `${(x.count / maxSuffix) * 100}%` }} />
                  </div>
                  <span className="num">{n(x.count)}</span>
                </div>
              ))
            )}
          </div>
        </section>

        <section>
          <h2>{t("Top Categories on .tr", ".tr alan adlarında öne çıkan kategoriler")}</h2>
          <div className="panel">
            {data.top_categories_tr.length === 0 ? (
              <p className="muted">{t("No categorized .tr domains yet.", "Henüz kategorilenmiş .tr alan adı yok.")}</p>
            ) : (
              data.top_categories_tr.map((c) => (
                <div className="bar" key={c.key}>
                  <Link href={`/categories/${c.key}`}>{catNames[c.key] ?? c.key}</Link>
                  <div className="track">
                    <div className="fill" style={{ width: `${(c.count / maxTrCat) * 100}%` }} />
                  </div>
                  <span className="num">{n(c.count)}</span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <h2>{t("Recent Confirmed Threats", "Son onaylanan tehditler")}</h2>
      <div className="panel">
        {data.recent_threats.length === 0 ? (
          <p className="muted">{t("No active threats right now.", "Şu an aktif tehdit kaydı yok.")}</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>{t("Domain (defanged)", "Alan adı (etkisiz)")}</th>
                <th>{t("Type", "Tür")}</th>
                <th>{t("Target brand", "Hedef marka")}</th>
                <th>{t("Confirmed by", "Onay")}</th>
                <th className="num">{t("First seen", "İlk görülme")}</th>
              </tr>
            </thead>
            <tbody>
              {data.recent_threats.map((item) => (
                <tr key={item.domain}>
                  <td className="mono">
                    <Link href={`/domain/${item.domain}`}>{item.defanged}</Link>
                  </td>
                  <td>
                    {item.types.map((tp) => (
                      <span key={tp} className="badge danger" style={{ marginRight: 6 }}>
                        {typeLabel(tp)}
                      </span>
                    ))}
                  </td>
                  <td>{item.brand ?? <span className="muted">–</span>}</td>
                  <td>
                    <span className={`badge ${item.confirmed_by === "person" ? "verified" : ""}`}>
                      {item.confirmed_by === "person"
                        ? t("Reviewer", "İnceleyici")
                        : t("Page analysis", "Sayfa analizi")}
                    </span>
                  </td>
                  <td className="num muted">{formatWhen(locale, item.first_seen, false)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted panel-foot">
          {t(
            "Links open Cat-Egory's warning page for the domain — never the site itself.",
            "Bağlantılar alan adının Cat-Egory uyarı sayfasını açar; sitenin kendisine gitmez.",
          )}
        </p>
      </div>

      {data.mobile && (
        <>
          <h2 id="mobile">{t("Attacks on Phones", "Telefonlara yönelik saldırılar")}</h2>
          <div className="panel stack">
            <p className="muted">
              {t(
                "Exploit kits planted in ordinary websites. Every scanned home page is searched for their published traces. The sites are victims, so we tell their owners and name none here.",
                "Sıradan web sitelerine yerleştirilen exploit kitleri. Taranan her ana sayfada bunların yayımlanmış izleri aranır. Bu siteler mağdurdur; sahiplerine haber veririz, adlarını burada yazmayız.",
              )}
            </p>
            <dl className="mobile-figures">
              <div><dt>{t("Sites with a trace, so far", "Bugüne kadar iz bulunan site")}</dt><dd>{n(data.mobile.sites)}</dd></div>
              <div><dt>{t("Still there", "İzi hâlâ duran")}</dt><dd>{n(data.mobile.live)}</dd></div>
              <div><dt>{t("Clean again", "Temizlenen")}</dt><dd>{n(data.mobile.clean)}</dd></div>
              <div><dt>{t("Owners told", "Sahibine haber verilen")}</dt><dd>{n(data.mobile.told)}</dd></div>
              <div><dt>{t("Traces looked for", "Aranan iz")}</dt><dd>{n(data.mobile.traces)}</dd></div>
            </dl>
            <p className="muted small">
              {t(
                "Our crawler is a desktop browser: code that only phones receive stays unseen. A site without a trace is not proven clean. Keep your phone updated.",
                "Tarayıcımız masaüstü tarayıcısıdır: yalnız telefonlara gönderilen kodu göremez. İz bulunmayan site temiz demek değildir. Telefonunuzu güncel tutun.",
              )}
            </p>
            {data.mobile.reports.length > 0 && (
              <>
                <h3>{t("New research we learn from", "Öğrendiğimiz yeni araştırmalar")}</h3>
                <ul className="mobile-reports">
                  {data.mobile.reports.map((r) => (
                    <li key={r.url}>
                      <a href={r.url} target="_blank" rel="noopener noreferrer" lang="en">{r.title}</a>
                      <span className="muted small">
                        {r.source} · {formatWhen(locale, r.published_at, false)}{r.family && ` · ${r.family}`}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </>
      )}

      <h2>{t("Subscribe & SOC Feeds (CC0 1.0)", "Abonelik ve SOC Akışları (CC0 1.0)")}</h2>
      <div className="grid2">
        <div className="panel stack">
          <h3>{t("RSS 2.0 Threat Feed", "RSS 2.0 tehdit akışı")}</h3>
          <p className="muted small">
            {t(
              "Follow new threats in any RSS reader, Slack, Teams or Mattermost. Supports ?type=phishing and ?brand= queries.",
              "Yeni tehditleri herhangi bir RSS okuyucu, Slack, Teams veya Mattermost üzerinden izleyin. ?type=phishing ve ?brand= filtrelerini destekler.",
            )}
          </p>
          <CopyText value={rssUrl} />
          <p className="small">
            <a href={rssUrl}>{t("Open RSS feed", "RSS akışını aç")}</a>
          </p>
        </div>

        <div className="panel stack">
          <h3>{t("MISP Threat Feed", "MISP tehdit akışı")}</h3>
          <p className="muted small">
            {t(
              "Add directly in MISP under Sync Actions → Feeds (JSON / MISP format, daily events for the last 30 days, TLP:CLEAR, CC0 1.0).",
              "MISP içinde Sync Actions → Feeds bölümüne doğrudan ekleyin (JSON / MISP formatı, son 30 günün günlük olayları, TLP:CLEAR, CC0 1.0).",
            )}
          </p>
          <CopyText value={mispUrl} />
          <p className="small">
            <a href={mispUrl}>{t("Open manifest.json", "manifest.json dosyasını aç")}</a>
            {" · "}
            <Link href="/business">{t("Firewall & SIEM guides", "Güvenlik duvarı ve SIEM rehberleri")}</Link>
          </p>
        </div>
      </div>

      <p className="muted small" style={{ marginTop: 18 }}>
        {t("Updated", "Güncelleme:")} {formatWhen(locale, data.generated_at)} (GMT+3) ·{" "}
        <Link href="/feeds">{t("Download DNS blocklists", "DNS engelleme listelerini indir")}</Link>
      </p>
    </div>
  );
}
