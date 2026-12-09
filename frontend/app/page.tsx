import { api } from "@/lib/api";
import type { Category, Stats } from "@/lib/types";
import SearchBox from "@/components/SearchBox";
import Mascot from "@/components/Mascot";
import Link from "next/link";
import Hint from "@/components/Hint";
import ScanChart, { lastDays } from "@/components/ScanChart";
import { categoryName, formatDay, formatWhen, intl, type Locale } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Metadata } from "next";

export const dynamic = "force-dynamic";

// one address for the home page: links with ?utm=… or other parameters count as the same page
export const metadata: Metadata = { alternates: { canonical: "/" } };

function Tile({ label, value, hint, locale }: { label: string; value: string | number; hint: string; locale: Locale }) {
  return (
    <div className="panel tile">
      <div className="label">{label} <Hint text={hint} /></div>
      <div className="value">{typeof value === "number" ? value.toLocaleString(intl(locale)) : value}</div>
    </div>
  );
}

export default async function Dashboard() {
  const { locale, t } = await getT();
  let stats: Stats | null = null;
  let names: Record<string, string> = {};
  // who set the main category of published domains (the accuracy page's numbers); optional for the home page
  const origins = await api<{ published_by_origin: Record<string, number> }>("/api/v1/accuracy", 300)
    .then((a) => a.published_by_origin).catch(() => null);
  const published = Object.values(origins ?? {}).reduce((sum, v) => sum + v, 0);
  const aiShare = origins && published > 0 ? Math.round(((origins.ai ?? 0) / published) * 100) : null;
  try {
    const [s, c] = await Promise.all([api<Stats>("/api/v1/stats", 30), api<{ items: Category[] }>("/api/v1/categories", 3600)]);
    stats = s;
    names = Object.fromEntries(c.items.map((x) => [x.id, categoryName(locale, x.id, x.name)]));
  } catch {
    stats = null;
  }
  const rate = stats?.ai_valid_answer_rate_30d;
  const n = (v: number) => v.toLocaleString(intl(locale));
  const maxDist = Math.max(1, ...(stats?.category_distribution ?? []).map((d) => d.domains));
  const days = stats ? lastDays(stats.daily_scans, stats.generated_at, stats.daily_categorized) : [];
  const scanned = days.some((d) => d.succeeded + d.blocked + d.failed > 0);
  // single-page flags are rare: the column shows only when there is one
  const pages = Object.values(stats?.threat_urls ?? {}).some((v) => v > 0);
  return (
    <>
      <section className="hero">
        <div className="hero-text">
          {locale === "tr" ? <h1>Her Web Sitesi, <em>Merakla</em> Kategorilendirilir.</h1>
            : <h1>Every Website, <em>Curiously</em> Categorized.</h1>}
          <p className="lead">{t("Look up how a website is categorized, download category lists, or help correct the data.",
                                 "Bir sitenin hangi kategoride olduğuna bakın, kategori listelerini indirin ya da verinin düzeltilmesine yardım edin.")}</p>
          <SearchBox />
          <p className="muted hero-more" style={{ fontSize: 14 }}>
            {t("Searches the sites we have already scanned and categorized. It does not scan a site on the spot.",
               "Daha önce taranıp sınıflandırılmış siteler arasında arar. Siteyi o anda taramaz.")}{" "}
            <Link href="/lookup">{t("Many domains? Bulk lookup →", "Birden çok alan adı mı? Toplu sorgu →")}</Link></p>
        </div>
        <Mascot />
      </section>
      <section className="why" aria-labelledby="why-title">
        <h2 id="why-title">{t("How it works", "Nasıl çalışır")}</h2>
        <div className="how-it-works">
          <div className="panel stack">
            <p>{t("An isolated browser visits each site. Who decides depends on the list:",
                  "Siteleri yalıtılmış bir tarayıcı ziyaret eder. Kimin karar verdiği listeye göre değişir:")}</p>
            <table className="ai-role">
              <tbody>
                <tr><th scope="row">{t("Threat list (CC0)", "Tehdit listesi (CC0)")}</th>
                  <td>{t("A reviewer, Octryx page proof or the rule-based page detector. The AI only suggests candidates and cannot add an entry on its own.",
                         "Bir inceleyici, Octryx sayfa kanıtı ya da kural tabanlı sayfa dedektörü. Yapay zekâ yalnızca aday önerir, tek başına kayıt ekleyemez.")}</td></tr>
                <tr><th scope="row">{t("Content categories (CC BY 4.0)", "İçerik kategorileri (CC BY 4.0)")}</th>
                  <td>{aiShare != null
                    ? t(`The AI set ${aiShare}% of the published main categories. Its unsure answers go to a person, and a random sample of its confident answers is checked.`,
                        `Yayımlanan ana kategorilerde yapay zekânın payı %${aiShare}. Emin olmadığı cevaplar bir kişiye gider, emin olduklarından rastgele örnekler denetlenir.`)
                    : t("The AI sets most main categories. Its unsure answers go to a person, and a random sample of its confident answers is checked.",
                        "Ana kategorilerin çoğunu yapay zekâ belirler. Emin olmadığı cevaplar bir kişiye gider, emin olduklarından rastgele örnekler denetlenir.")}</td></tr>
              </tbody>
            </table>
            <p className="muted">{t("Code Apache-2.0, categories CC BY 4.0, threat list CC0.", "Kod Apache-2.0, kategoriler CC BY 4.0, tehdit listesi CC0.")}{" "}
              <Link href="/accuracy">{t("Accuracy →", "Doğruluk →")}</Link></p>
          </div>
          <div className="panel ext-strip">
            <div>
              <h3>{t("Browser extension", "Tarayıcı eklentisi")}</h3>
              <p className="muted">{t("Cat-Egory Guard warns you before you open a site on the security list. The addresses you visit never leave your device.",
                                    "Cat-Egory Guard, güvenlik listesindeki bir siteyi açmadan önce sizi uyarır. Ziyaret ettiğiniz adresler cihazınızdan çıkmaz.")}</p>
            </div>
            <div className="store-badges">
              <a href="https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh" rel="noopener">
                <img src="/badges/chrome-web-store.png" width={185} height={56} alt={t("Available in the Chrome Web Store", "Chrome Web Store'da mevcut")} /></a>
              <a href="https://addons.mozilla.org/firefox/addon/cat-egory-guard/" rel="noopener">
                <img src="/badges/firefox-add-ons.svg" width={161} height={56} alt={t("Get the add-on for Firefox", "Firefox eklentisini edinin")} /></a>
              <a href="https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk" rel="noopener">
                <img src="/badges/microsoft-edge-add-ons.png" width={212} height={56} alt={t("Get it from Microsoft Edge Add-ons", "Microsoft Edge Add-ons'tan edinin")} /></a>
            </div>
          </div>
        </div>
        <p className="row">
          <Link href="/radar">{t("Threat radar →", "Tehdit radarı →")}</Link>
          <Link href="/feeds">{t("Free DNS blocklists →", "Ücretsiz DNS listeleri →")}</Link>
          <Link href="/about">{t("About →", "Hakkında →")}</Link>
        </p>
      </section>
      {!stats ? (
        <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>
      ) : (
        <>
          <h2>{t("Overview", "Genel bakış")}</h2>
          <div className="tiles">
            <Tile locale={locale} label={t("Total domains", "Toplam alan adı")} value={stats.total_domains}
                  hint={t("Every domain Cat-Egory knows: added by hand, found in public top-site lists, caught by the certificate watch or suggested by the community. Most are waiting for their first scan.",
                          "Cat-Egory'nin bildiği tüm alan adları: elle eklenenler, popüler site listelerinden gelenler, sertifika izlemenin yakaladıkları ve topluluğun önerdikleri. Çoğu ilk taramasını bekliyor.")} />
            <Tile locale={locale} label={t("Categorized", "Kategorilendirilmiş")} value={stats.categorized_domains}
                  hint={t("Domains with a published category: from the AI (at least 80% sure, 90% in sensitive categories such as gambling or adult content, or two models agree), a reviewer, the community or a registry rule such as .gov.tr.",
                          "Kategorisi yayımlanmış alan adları: yapay zekâdan (en az %80 emin, kumar ya da yetişkin içerik gibi hassas kategorilerde %90, ya da iki model aynı fikirde), bir inceleyiciden, topluluktan veya .gov.tr gibi bir tahsis kuralından.")} />
            <Tile locale={locale} label={t("Verified", "Doğrulanmış")} value={stats.verified_domains}
                  hint={t("Categorized domains whose category a person confirmed: a reviewer, or an accepted community report.",
                          "Kategorisini bir kişinin onayladığı alan adları: bir inceleyici ya da kabul edilmiş bir topluluk bildirimi.")} />
            <Tile locale={locale} label={t("Threat candidates", "Tehdit adayları")} value={stats.pending_threat_candidates ?? 0}
                  hint={t("Possible look-alikes of brands and popular sites, or pages the AI thinks are dangerous, waiting for a reviewer. Nothing is flagged until a person confirms it.",
                          "Markaları ve popüler siteleri taklit ediyor olabilecek ya da yapay zekânın tehlikeli bulduğu, inceleyici bekleyen sayfalar. Bir kişi onaylamadan hiçbiri işaretlenmez.")} />
            <Tile locale={locale} label={t("Scanned today", "Bugün taranan")} value={stats.domains_scanned_today}
                  hint={t("Domains whose page was loaded and stored successfully today (Türkiye time; resets at midnight). Failed and refused scans are not counted.",
                          "Sayfası bugün başarıyla yüklenip kaydedilen alan adları (Türkiye saati, gece yarısı sıfırlanır). Başarısız ve reddedilen taramalar sayılmaz.")} />
          </div>
          <details className="more-stats">
            <summary>{t("Pipeline & AI details", "İşlem hattı ve yapay zekâ ayrıntıları")}</summary>
            <div className="tiles">
              <Tile locale={locale} label={t("Pending reviews", "Bekleyen incelemeler")} value={stats.pending_reviews}
                    hint={t("Category questions waiting for a reviewer: the AI was unsure or two models disagreed. Until then nothing new is published for these domains.",
                            "İnceleyici bekleyen kategori soruları: yapay zekâ emin değildi ya da iki model farklı düşündü. O zamana kadar bu alan adları için yeni bir şey yayımlanmaz.")} />
              <Tile locale={locale} label={t("Screenshots", "Ekran görüntüleri")} value={stats.total_screenshots}
                    hint={t("Page screenshots kept so reviewers can see what the AI saw. Private: never published.",
                            "İnceleyicilerin yapay zekânın gördüğünü görebilmesi için saklanan ekran görüntüleri. Gizlidir, hiç yayımlanmaz.")} />
              <Tile locale={locale} label={t("AI valid answers (30d)", "Geçerli YZ cevabı (30 gün)")} value={rate == null ? "–" : locale === "tr" ? `%${(rate * 100).toFixed(1).replace(".", ",")}` : `${(rate * 100).toFixed(1)}%`}
                    hint={t("Share of AI answers in the last 30 days that were complete and used real category names. This is not accuracy: whether a category is right is checked by reviewers.",
                            "Son 30 günde eksiksiz olan ve gerçek kategori adlarını kullanan yapay zekâ cevaplarının oranı. Bu doğruluk değildir: kategorinin doğru olup olmadığını inceleyiciler denetler.")} />
              <Tile locale={locale} label={t("AI predictions (30d)", "YZ tahmini (30 gün)")} value={stats.ai_predictions_30d}
                    hint={t("AI answers in the last 30 days, second opinions included. One domain can have several (rescans, second model).",
                            "Son 30 gündeki yapay zekâ cevapları, ikinci görüşler dahil. Bir alan adının birden fazla cevabı olabilir (yeniden tarama, ikinci model).")} />
            </div>
          </details>
          <div className="grid2 equal-panels">
            <section>
              <h2>{t("Category Distribution", "Kategori dağılımı")} <Hint text={t("The 15 most common main categories among published domains. A domain counts once, under its main category. Domains flagged as a threat are listed under Security Threats instead.",
                                                                  "Yayımlanan alan adlarında en sık görülen 15 ana kategori. Her alan adı bir kez, ana kategorisinde sayılır. Tehdit olarak işaretlenenler bunun yerine Güvenlik Tehditleri altında yer alır.")} /></h2>
              <div className="panel">
                {stats.category_distribution.length === 0 && <p className="muted">{t("No published classifications yet.", "Henüz yayımlanmış sınıflandırma yok.")}</p>}
                {stats.category_distribution.slice(0, 15).map((d) => (
                  <div className="bar" key={d.category}>
                    <Link href={`/categories/${d.category}`}>{names[d.category] ?? d.category}</Link>
                    <div className="track"><div className="fill" style={{ width: `${(d.domains / maxDist) * 100}%` }} /></div>
                    <span className="num">{d.domains}</span>
                  </div>
                ))}
              </div>
            </section>
            <section>
              <h2>{t("Security Threats", "Güvenlik tehditleri")} <Hint end text={t("Threats on published domains, confirmed by a reviewer, Octryx page proof or our page detector. An AI's suspicion alone does not appear here.",
                                                                       "Yayımlanan alan adlarındaki tehditler. Bunları bir inceleyici, Octryx sayfa kanıtı ya da sayfa dedektörümüz onaylar. Yapay zekânın şüphesi tek başına burada görünmez.")} /></h2>
              <div className="panel">
                {Object.keys(stats.threats).length === 0 && Object.keys(stats.threat_urls ?? {}).length === 0 ? (
                  <p className="muted">{t("No confirmed threats yet. An AI's claim alone does not become a threat flag.",
                                            "Henüz onaylanmış tehdit yok. Yapay zekânın iddiası tek başına tehdit işaretine dönüşmez.")}</p>
                ) : (
                  <table>
                    <thead><tr><th>{t("Threat", "Tehdit")}</th>
                      <th className="num">{t("Domains", "Alan adı")} <Hint end text={t("Whole domains flagged: every page on them, e.g. a look-alike of a bank.", "Tamamı işaretlenen alan adları: tüm sayfaları, örneğin bir bankanın taklidi.")} /></th>
                      {pages && <th className="num">{t("Single pages", "Tek sayfa")} <Hint end text={t("One page flagged on an otherwise legitimate site, usually a hacked one. The site itself is not flagged.", "Genel olarak meşru bir sitede işaretlenen tek bir sayfa, genelde hacklenmiş bir site. Sitenin kendisi işaretlenmez.")} /></th>}</tr></thead>
                    <tbody>
                      {[...new Set([...Object.keys(stats.threats), ...Object.keys(stats.threat_urls ?? {})])].map((k) => (
                        <tr key={k}><td><Link href={`/categories/${k}`}>{names[k] ?? k}</Link></td>
                          <td className="num">{stats.threats[k] ?? 0}</td>{pages && <td className="num">{stats.threat_urls?.[k] ?? 0}</td>}</tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </section>
          </div>
          <h2>{t("Daily Scanning (Last 14 Days)", "Günlük tarama (son 14 gün)")} <Hint text={t("Finished scans per day, Türkiye time. Succeeded: the page was read. Blocked: robots.txt or our safety rules refused it. Failed: the site did not answer, or our scanner had a problem (retried within hours). Categorized (in the table): sites that got their first category that day.", "Türkiye saatine göre günlük biten taramalar. Başarılı: sayfa okundu. Engellendi: robots.txt ya da güvenlik kurallarımız izin vermedi. Başarısız: site yanıt vermedi veya tarayıcımızda bir sorun oldu (birkaç saat içinde yeniden denenir). Kategorilendirilen (tabloda): o gün ilk kez kategori alan siteler.")} /></h2>
          <div className="panel scan-panel">
            {!scanned ? <p className="muted">{t("No finished scans yet.", "Henüz biten tarama yok.")}</p> : (
              <>
                <ScanChart days={days} locale={locale} t={t} />
                <details>
                  <summary>{t("Show the table", "Tabloyu göster")}</summary>
                  <table>
                    <thead><tr><th>{t("Day", "Gün")}</th><th className="num">{t("Succeeded", "Başarılı")}</th><th className="num">{t("Blocked", "Engellendi")}</th><th className="num">{t("Failed", "Başarısız")}</th><th className="num">{t("Categorized", "Kategorilendirilen")}</th></tr></thead>
                    <tbody>
                      {[...days].reverse().map((d) => (
                        <tr key={d.day}><td>{formatDay(locale, d.day)}</td><td className="num">{n(d.succeeded)}</td>
                          <td className="num">{n(d.blocked)}</td><td className="num">{n(d.failed)}</td>
                          <td className="num">{n(d.categorized)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            )}
          </div>
          <p className="muted" style={{ fontSize: 13 }}>{t("Updated", "Güncelleme:")} {formatWhen(locale, stats.generated_at)} (GMT+3)</p>
        </>
      )}
    </>
  );
}
