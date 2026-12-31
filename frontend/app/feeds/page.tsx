import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { api, publicApiUrl } from "@/lib/api";
import type { Category, Feed } from "@/lib/types";
import { CatChase } from "@/components/CatScene";
import CustomFeedBuilder from "@/components/CustomFeedBuilder";
import FeedBrowser, { type FeedList } from "@/components/FeedBrowser";
import ProfileTable from "@/components/ProfileTable";
import { categoryDescription, categoryName, formatWhen, intl } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/feeds" }, title: t("Free DNS block lists", "Ücretsiz DNS engelleme listeleri"),
           description: t("Free, open block lists by category for Pi-hole, AdGuard Home, routers and DNS (hosts, adblock, RPZ): gambling, adult content, phishing and more.", "Pi-hole, AdGuard Home, router ve DNS için kategoriye göre ücretsiz, açık engelleme listeleri (hosts, adblock, RPZ): kumar, yetişkin içerik, oltalama ve daha fazlası.") };
}

const FORMATS = ["txt", "hosts", "rpz", "adblock"] as const;

export default async function Feeds() {
  const { locale, t } = await getT();
  let feeds: Feed[] | null = null;
  let cats: Category[] = [];
  try {
    const [f, c] = await Promise.all([api<Feed[]>("/api/v1/feeds", 300), api<{ items: Category[] }>("/api/v1/categories", 3600)]);
    feeds = f;
    cats = c.items;
  } catch {
    feeds = null;
  }
  const base = publicApiUrl();
  const byName = new Map((feeds ?? []).map((f) => [f.name, f]));

  /** One list (a category or a profile) with its four formats. */
  const list = (id: string, name: string, description: string): FeedList | null => {
    const files = FORMATS.map((fmt) => byName.get(`${id}.${fmt}`)).filter((f): f is Feed => !!f);
    if (files.length === 0) return null;
    return { id, name, description, records: files[0].records, license: files[0].license,
             formats: files.map((f) => ({ format: f.name.split(".").pop()!, url: `${base}${f.url}` })) };
  };

  // the four profiles, from the smallest effect on a network to the largest; ``fits``: who it is for
  const profiles = [
    ["profile-security", t("Security", "Güvenlik"), t("any network", "her ağ için")],
    ["profile-dns", t("DNS filter", "DNS filtresi"), t("fewer ads at home", "evde daha az reklam")],
    ["profile-family", t("Family", "Aile"), t("homes with children, schools", "çocuklu ev, okul")],
    ["profile-business", t("Business", "İş yeri"), t("company networks", "şirket ağı")],
  ].flatMap(([id, label, fits]) => { const x = list(id, label, ""); return x ? [{ ...x, fits }] : []; });

  const name = (c: Category) => categoryName(locale, c.id, c.name);
  const desc = (c: Category) => categoryDescription(locale, c.id, c.description);
  const threats = cats.filter((c) => c.kind === "risk" && !c.is_group)
    .map((c) => list(c.id, name(c), desc(c))).filter((x): x is FeedList => !!x);
  const phones = list("mobile-threats", t("Mobile threats", "Mobil tehditler"),
    t("Sites that attack phones: fake Android apps and exploit kits. Only what our own scans confirmed.",
      "Telefonlara saldıran siteler: sahte Android uygulamaları ve exploit kitleri. Yalnız kendi taramalarımızın doğruladıkları."));
  if (phones) threats.push(phones);
  // the Türkiye ad and tracker lists (shown once published): a group of their own, ahead of the content groups
  const adtech = [
    list("tr-ads", t("Türkiye ads", "Türkiye reklamları"),
         t("Ad networks and pop-unders Türkiye's sites load, decided one by one.",
           "Türkiye'deki sitelerin yüklediği reklam ağları ve pop-under'lar, tek tek karar verilerek.")),
    list("tr-trackers", t("Türkiye trackers", "Türkiye izleyicileri"),
         t("Analytics, tracking pixels and marketing tags Türkiye's sites load.",
           "Türkiye'deki sitelerin yüklediği analitik, izleme pikselleri ve pazarlama etiketleri.")),
  ].filter((x): x is FeedList => !!x);
  const groups = [{ id: "threats", name: t("Security threats", "Güvenlik tehditleri"), lists: threats },
                  ...(adtech.length ? [{ id: "adtech", name: t("Ads and trackers", "Reklam ve izleyiciler"), lists: adtech,
                    note: t("Two AI models have to agree on every name and no test site may break without it.", "Her adda iki yapay zeka modelinin aynı fikirde olması ve onsuz hiçbir deneme sitesinin bozulmaması gerekir."),
                    more: { href: "/feeds/adtech", label: t("Every name and its evidence →", "Her ad ve kanıtı →") } }] : []),
                  ...cats.filter((c) => c.kind === "content" && c.is_group).map((g) => ({
    id: g.id, name: name(g),
    lists: cats.filter((c) => c.parent_id === g.id && !c.is_group).map((c) => list(c.id, name(c), desc(c)))
      .filter((x): x is FeedList => !!x),
  }))].filter((g) => g.lists.length > 0);

  const security = byName.get("security.rpz");
  const data = [
    { file: "all.csv", label: t("All categories (CSV)", "Tüm kategoriler (CSV)"), note: t("Every published site with its main and secondary categories.", "Yayımlanan her site, ana ve ikincil kategorileriyle.") },
    { file: "all.json", label: t("All categories (JSON)", "Tüm kategoriler (JSON)"), note: t("The same, for programs.", "Aynısı, programlar için.") },
    { file: "threats.csv", label: t("Threat dataset (CSV)", "Tehdit veri seti (CSV)"), note: t("Our confirmed threats with dates and history.", "Onayladığımız tehditler, tarihleri ve geçmişiyle.") },
    { file: "threats.json", label: t("Threat dataset (JSON)", "Tehdit veri seti (JSON)"), note: t("The same, for programs.", "Aynısı, programlar için.") },
    { file: "mobile-threats.csv", label: t("Mobile threats (CSV)", "Mobil tehditler (CSV)"), note: t("Names that attack phones, with the kind of danger and dates.", "Telefonlara saldıran adresler, tehlikenin türü ve tarihleriyle.") },
  ].flatMap((d) => { const f = byName.get(d.file); return f ? [{ ...d, url: `${base}${f.url}`, records: f.records, license: f.license }] : []; });

  const newest = (feeds ?? []).reduce<Feed | null>((a, f) => (!a || f.generated_at > a.generated_at ? f : a), null);
  return (
    <>
      <div className="page-head chase-head"><div>
      <h1>{t("Which list fits you?", "Hangi liste size uyar?")}</h1>
      <p className="lead feeds-lead">{t("All of them are free and rebuilt every hour, for routers, DNS filters, firewalls and browsers.",
                                         "Hepsi ücretsiz ve saatte bir yenilenir. Router, DNS filtresi, güvenlik duvarı ve tarayıcıda kullanılır.")}</p>
      </div><CatChase /></div>
      {feeds === null ? <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>
        : feeds.length === 0 ? <div className="notice">{t("No feeds have been built yet.", "Henüz liste oluşturulmadı.")}</div> : (<>
          {profiles.length > 0 && <ProfileTable profiles={profiles} locale={locale} t={t} />}

          <h2>{t("One list at a time", "Tek tek listeler")}</h2>
          <FeedBrowser groups={groups} allThreats={security ? { url: `${base}${security.url}`, records: security.records } : null} />
          <dl className="fmt-legend">
            <div><dt>TXT</dt><dd>{t("one domain per line", "her satırda bir alan adı")}</dd></div>
            <div><dt>HOSTS</dt><dd>{t("hosts file, Pi-hole", "hosts dosyası, Pi-hole")}</dd></div>
            <div><dt>RPZ</dt><dd>BIND, Unbound, PowerDNS</dd></div>
            <div><dt>ADBLOCK</dt><dd>{t("AdGuard Home, uBlock (covers subdomains)", "AdGuard Home, uBlock (alt alan adları dahil)")}</dd></div>
          </dl>

          <CustomFeedBuilder
            base={base}
            categories={cats.filter((c) => c.kind === "content" && !c.is_group).map((c) => ({ id: c.id, name: c.name }))}
            adtech={adtech.length > 0}
          />

          <h2>{t("The whole data", "Bütün veri")}</h2>
          <div className="feed-data">
            {data.map((d) => (
              <a key={d.file} className="panel feed-file" href={d.url}>
                <b>{d.label}</b>
                <span className="muted">{d.note}</span>
                <span className="feed-meta">{d.records.toLocaleString(intl(locale))} {t("entries", "kayıt")} · {d.license}</span>
              </a>
            ))}
            <a className="panel feed-file" href={`${base}/api/v1/feeds/threats.rss`}>
              <b>{t("Threat RSS feed (RSS 2.0)", "Tehdit RSS akışı (RSS 2.0)")}</b>
              <span className="muted">{t("Live confirmed threats for RSS readers, Slack or Teams. Supports ?type= and ?brand= filters.", "RSS okuyucular, Slack veya Teams için canlı onaylı tehditler. ?type= ve ?brand= filtrelerini destekler.")}</span>
              <span className="feed-meta">RSS 2.0 · CC0-1.0</span>
            </a>
            <a className="panel feed-file" href={`${base}/api/v1/feeds/misp/manifest.json`}>
              <b>{t("MISP threat feed (JSON)", "MISP tehdit akışı (JSON)")}</b>
              <span className="muted">{t("Standard MISP feed manifest and daily event files for the last 30 days.", "Son 30 gün için standart MISP manifest ve günlük olay dosyaları.")}</span>
              <span className="feed-meta">MISP · TLP:CLEAR · CC0-1.0</span>
            </a>
          </div>

          <p className="muted feeds-foot">
            {newest && <>{t("Version", "Sürüm")} <span className="mono">{newest.version}</span> · {t("built", "oluşturma")} {formatWhen(locale, newest.generated_at)}. </>}
            {t("Lists use each site's main category. What moved since yesterday is on ", "Listeler her sitenin ana kategorisini kullanır. Son eklenen ve çıkanlar ")}
            <Link href="/changes">{t("the changes page", "Değişiklikler sayfasında")}</Link>{t(", steps for company DNS servers are on ", ", şirket DNS sunucuları ")}
            <Link href="/setup/office">{t("the setup page", "Kurulum sayfasında")}</Link>.
          </p>
        </>)}
    </>
  );
}
