import Link from "@/components/SiteLink";
import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { Category, Feed, Stats } from "@/lib/types";
import { Hooks, Rail, Shelf } from "@/components/HomeScenes";
import Mascot from "@/components/Mascot";
import SearchBox from "@/components/SearchBox";
import { categoryName, formatWhen, intl } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import { NEWS } from "@/lib/news";
import { REPO_URL } from "@/components/GitHubStar";
import "./home.css";

export const dynamic = "force-dynamic";

// one address for the home page: links with ?utm=… or other parameters count as the same page
export const metadata: Metadata = { alternates: { canonical: "/" } };

type Accuracy = { published_by_origin: Record<string, number>; published_ai: { n: number; accuracy: number | null } };
type Radar = { summary: { new_threats: number }; top_brands: { key: string; count: number }[];
               mobile?: { sites: number; told: number; traces: number } | null };

const STORES: [string, string][] = [
  ["Chrome, Brave", "https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh"],
  ["Firefox", "https://addons.mozilla.org/firefox/addon/cat-egory-guard/"],
  ["Edge", "https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk"],
];
const ON_THE_SHELF = 12;

export default async function Home() {
  const { locale, t } = await getT();
  const n = (v: number) => v.toLocaleString(intl(locale));
  const pct = (v: number, digits = 0) => {
    const s = (v * 100).toLocaleString(intl(locale), { maximumFractionDigits: digits });
    return locale === "tr" ? `%${s}` : `${s}%`;
  };
  // each part of the page stands on its own: one that has no data is left out
  const [stats, categories, accuracy, radar, feeds] = await Promise.all([
    api<Stats>("/api/v1/stats", 30).catch(() => null),
    api<{ items: Category[] }>("/api/v1/categories", 3600).catch(() => null),
    api<Accuracy>("/api/v1/accuracy", 300).catch(() => null),
    api<Radar>("/api/v1/radar?days=30", 300).catch(() => null),
    api<Feed[]>("/api/v1/feeds", 300).catch(() => null),
  ]);
  const content = (categories?.items ?? []).filter((c) => !c.is_group && c.kind === "content");
  const names = Object.fromEntries(content.map((c) => [c.id, categoryName(locale, c.id, c.name)]));
  // parked names are no subject one would browse
  const shelf = (stats?.category_distribution ?? []).filter((d) => d.category !== "parked-domains").slice(0, ON_THE_SHELF);
  const records = (name: string) => feeds?.find((f) => f.name === name)?.records ?? 0;
  const threats = records("profile-security.txt"), adNames = records("tr-ads.adblock") + records("tr-trackers.adblock");

  // who set the main category of the published domains
  const origin = accuracy?.published_by_origin ?? {};
  const people = (origin.human ?? 0) + (origin.community ?? 0), rules = (origin.rule ?? 0) + (origin.source ?? 0);
  const decided = (origin.ai ?? 0) + people + rules;
  const checked = accuracy?.published_ai;
  const mobile = radar?.mobile;

  return (
    <div className="home">
      <section className="wrap hero">
        <div className="hero-text">
          {locale === "tr" ? <h1>Her Web Sitesi, <em>Merakla</em> Kategorilendirilir.</h1>
            : <h1>Every Website, <em>Curiously</em> Categorized.</h1>}
          <p className="lead">{t("Look up how a website is categorized, download category lists, or help correct the data.",
                                 "Bir sitenin hangi kategoride olduğuna bakın, kategori listelerini indirin ya da verinin düzeltilmesine yardım edin.")}</p>
          <SearchBox />
          <p className="muted hero-more">
            {t("Searches the sites we have already scanned. Try ", "Daha önce taradığımız siteler arasında arar. Örnek: ")}
            <Link href="/domain/wikipedia.org">wikipedia.org</Link>{" · "}
            <Link href="/lookup">{t("Many domains? Bulk lookup →", "Birden çok alan adı mı? Toplu sorgu →")}</Link></p>
        </div>
        <Mascot />
      </section>

      {!stats && <div className="wrap"><div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div></div>}
      {stats && (
        <div className="facts"><p className="wrap">
          <span><b>{n(stats.categorized_domains)}</b> {t("websites with a published category", "sitenin kategorisi yayında")}</span>
          {threats > 0 && <span><b>{n(threats)}</b> {t("sites on the security list", "site güvenlik listesinde")}</span>}
          {adNames > 0 && <span><b>{n(adNames)}</b> {t("ad and tracker names", "reklam ve izleyici adı")}</span>}
          <span className="muted">{t("Updated ", "Güncelleme: ")}{formatWhen(locale, stats.generated_at)}</span>
        </p></div>
      )}

      {shelf.length > 0 && (
        <section className="band"><div className="wrap shelf-row">
          <div>
            <h2>{t("What is on the shelf?", "Rafta ne var?")}</h2>
            <p className="muted">{t("Every site has one main category. Pick a stack to see the sites in it.",
                                    "Her sitenin tek bir ana kategorisi var. Bir yığına dokunun, içindeki siteleri görün.")}</p>
            <p><Link href="/categories">{t(`All ${content.length} categories →`, `${content.length} kategorinin tamamı →`)}</Link></p>
          </div>
          <Shelf rows={shelf} names={names} locale={locale} />
        </div></section>
      )}

      <section className="band rail-band"><div className="wrap">
        <div className="head"><h2>{t("Where will you use it?", "Nerede kullanacaksınız?")}</h2>
          <p className="muted">{t("Pick the clothes that fit you, the steps follow.", "Size uyan kıyafeti seçin, adımlar ona göre gelir.")}</p></div>
        <Rail items={[
          { wear: "home", href: "/setup", name: t("At home", "Evde"), note: "AdGuard Home, Pi-hole, OpenWrt" },
          { wear: "admin", href: "/setup/admin", name: t("System administrator", "Sistem yöneticisi"), note: t("firewalls and proxies", "güvenlik duvarı ve proxy") },
          { wear: "office", href: "/setup/office", name: t("Large organisation", "Büyük kurum"), note: "BIND, Unbound, Windows DNS" },
          { wear: "soc", href: "/setup/soc", name: t("SOC team", "SOC ekibi"), note: "MISP, RSS, CSV" },
          { wear: "isp", href: "/setup/isp", name: t("Internet provider", "İnternet sağlayıcı"), note: t("for subscribers who ask", "isteyen abone için") },
          { wear: "dev", href: "/setup/dev", name: t("Developer", "Geliştirici"), note: t("API and the whole data", "API ve bütün veri") },
        ]} />
        <div className="panel guard-row">
          <div><h3>{t("Only your browser?", "Yalnız tarayıcınız için mi?")}</h3>
            <p className="muted">{t("Cat-Egory Guard warns you before you open a site on the security list. The addresses you visit never leave your device.",
                                  "Cat-Egory Guard, güvenlik listesindeki bir siteyi açmadan önce sizi uyarır. Ziyaret ettiğiniz adresler cihazınızdan çıkmaz.")}</p></div>
          <p className="stores">{STORES.map(([name, href]) => <a key={name} className="store" href={href} rel="noopener">{name}</a>)}</p>
        </div>
      </div></section>

      {radar && radar.top_brands.length >= 3 && (<>
        <section className="sea"><div className="wrap head">
          <h2><strong>{n(radar.summary.new_threats)}</strong> {t("new threat sites", "yeni tehdit sitesi")}<br />{t("confirmed in the last 30 days.", "son 30 günde onaylandı.")}</h2>
          <p className="muted">{t("The names most used as bait", "Oltaya en çok takılan adlar")}</p></div>
          <Hooks brands={radar.top_brands} locale={locale} t={t} />
        </section>
        <div className="under-water"><div className="wrap">
          <p>{mobile ? t(`We also look for attacks on phones planted in ordinary websites: ${n(mobile.traces)} traces in every scan. Found on ${n(mobile.sites)} sites so far, ${n(mobile.told)} owners told.`,
                         `Sıradan sitelere yerleştirilen telefon saldırılarını da arıyoruz: her taramada ${n(mobile.traces)} iz. Bugüne kadar ${n(mobile.sites)} sitede bulduk, ${n(mobile.told)} site sahibine haber verdik.`)
            : t("Brands, endings and the newest threats, day by day.", "Markalar, uzantılar ve en yeni tehditler, gün gün.")}</p>
          <Link className="button" href="/radar">{t("Open the threat radar", "Tehdit radarını aç")}</Link>
        </div></div>
      </>)}

      {decided > 0 && (
        <section className="band"><div className="wrap who">
          <div>
            <h2>{t("Who decides?", "Kim karar veriyor?")}</h2>
            <div className="share" aria-hidden="true">
              {([["ai", origin.ai ?? 0], ["people", people], ["rules", rules]] as const).map(([k, v]) => v > 0 && (
                <span key={k} className={k} style={{ flexGrow: v }}>{v / decided >= 0.08 && pct(v / decided)}</span>))}
            </div>
            <ul className="share-key">
              <li className="ai">{t(`The AI set it: ${pct((origin.ai ?? 0) / decided)}`, `Yapay zekâ belirledi: ${pct((origin.ai ?? 0) / decided)}`)}</li>
              <li className="people">{t(`A person set or confirmed it: ${pct(people / decided)}`, `Bir kişi belirledi ya da onayladı: ${pct(people / decided)}`)}</li>
              <li className="rules">{t(`A rule, such as names reserved for schools and public bodies: ${pct(rules / decided)}`, `Kural, ör. okul ve kamu kurumlarına ayrılmış adlar: ${pct(rules / decided)}`)}</li>
            </ul>
          </div>
          <dl className="who-rules">
            <div><dt>{t("Categories", "Kategoriler")}</dt>
              <dd>{t("When the AI is unsure, its answer is published only if a second model says the same. A person looks at the well-known sites, the .tr ones and those somebody asked about.",
                     "Yapay zekâ emin değilse cevabı ancak ikinci bir model de aynı şeyi söylerse yayımlanır. Bilinen sitelere, .tr olanlara ve birinin sorduklarına bir kişi bakar.")}</dd></div>
            <div><dt>{t("Threat list", "Tehdit listesi")}</dt>
              <dd>{t("The AI cannot add a site to it. That takes a person, or proof found on the page.",
                     "Yapay zekâ bu listeye site ekleyemez. Bir kişi ya da sayfada bulunan kanıt gerekir.")}</dd></div>
            {checked?.accuracy != null && <div><dt>{t("How often is it right?", "Ne kadar doğru?")}</dt>
              <dd>{t(`People checked ${n(checked.n)} published AI answers picked at random and left ${pct(checked.accuracy, 1)} as they were. `,
                     `Rastgele seçilen ${n(checked.n)} yapay zekâ cevabını insanlar denetledi. Değişmeden kalanların oranı ${pct(checked.accuracy, 1)}. `)}
                <Link href="/accuracy">{t("The whole measurement →", "Ölçümün tamamı →")}</Link></dd></div>}
          </dl>
        </div></section>
      )}

      <section className="news"><div className="wrap">
        <div className="head"><h2>{t("What’s new", "Yenilikler")}</h2><a href={`${REPO_URL}/releases`} rel="noopener">{t("All releases →", "Bütün sürümler →")}</a></div>
        <ul>{NEWS.map((x) => {
          const [title, text] = t("en", "tr") === "tr" ? x.tr : x.en;
          return (
            <li key={x.href + x.date}><time dateTime={x.date}>{new Date(`${x.date}T12:00:00Z`).toLocaleDateString(intl(locale), { day: "numeric", month: "long", year: "numeric" })}</time>
              <p><b>{title}</b><span className="muted">{text}</span></p><Link href={x.href}>{t(...x.link)} →</Link></li>);
        })}</ul>
      </div></section>
    </div>
  );
}
