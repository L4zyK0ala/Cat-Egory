import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import LanguageSwitch from "@/components/LanguageSwitch";
import MainNav from "@/components/MainNav";
import GitHubStar, { REPO_URL } from "@/components/GitHubStar";
import MobileMenu from "@/components/MobileMenu";
import VisitCount from "@/components/VisitCount";
import { LocaleProvider } from "@/components/LocaleProvider";
import { getT } from "@/lib/locale";
import { siteUrl } from "@/lib/site";
import pkg from "@/package.json";
import "./globals.css";

// Read at request time: the same image runs as the public site and, with UI_ADMIN=true, as the admin UI.
export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  const site = siteUrl();
  return {
    ...(site ? { metadataBase: site } : {}),
    title: { default: t("Cat-Egory — open web categorization", "Cat-Egory — açık web kategorilendirme"),
             template: "%s · Cat-Egory" },
    description: t("Open database of website categories, built by AI classification and community review.",
                   "Yapay zeka sınıflandırması ve topluluk incelemesiyle oluşturulan açık web sitesi kategori veri tabanı."),
    // the admin UI is on the home network only, but say it anyway
    ...(process.env.UI_ADMIN === "true" ? { robots: { index: false, follow: false } } : {}),
  };
}

function Brand({ size = 30 }: { size?: number }) {
  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/logo.svg" alt="" width={size} height={size} />
      <span>Cat-<b>Egory</b></span>
    </>
  );
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const adminUi = process.env.UI_ADMIN === "true";
  const { locale, t } = await getT();
  const links = [
    { href: "/setup", label: t("Setup", "Kurulum") }, { href: "/feeds", label: t("Lists", "Listeler") },
    { href: "/radar", label: t("Radar", "Radar") }, { href: "/categories", label: t("Categories", "Kategoriler") },
    { href: "/accuracy", label: t("Accuracy", "Doğruluk") }, { href: "/about", label: t("About", "Hakkında") },
  ];
  const footer: { title: string; links: { href: string; label: string }[] }[] = [
    { title: t("Use it", "Kullanın"), links: [
      { href: "/setup", label: t("Setup at home", "Evde kurulum") }, { href: "/setup/office", label: t("For companies", "Kurumsal") },
      { href: "/setup#browser", label: t("Browser extension", "Tarayıcı eklentisi") }, { href: "/lookup", label: t("Bulk lookup", "Toplu sorgu") },
      { href: "/setup/dev", label: "API" }] },
    { title: t("Explore", "Keşfedin"), links: [
      { href: "/radar", label: t("Threat radar", "Tehdit radarı") }, { href: "/categories", label: t("Categories", "Kategoriler") },
      { href: "/feeds", label: t("All lists", "Bütün listeler") }, { href: "/feeds/adtech", label: t("Ads and trackers", "Reklam ve izleyiciler") },
      { href: "/changes", label: t("Latest changes", "Son değişiklikler") }] },
    { title: t("Trust", "Güven"), links: [
      { href: "/accuracy", label: t("Accuracy", "Doğruluk ölçümü") }, { href: "/privacy", label: t("Privacy", "Gizlilik ve KVKK") },
      { href: "/contact", label: t("Report a vulnerability", "Güvenlik açığı bildirin") }] },
    { title: t("Project", "Proje"), links: [
      { href: "/about", label: t("About", "Hakkında") }, { href: "/submit", label: t("Suggest a site", "Site önerin") },
      { href: "/contact", label: t("Contact", "İletişim") }, { href: `${REPO_URL}/releases`, label: t("Releases", "Sürümler") },
      { href: REPO_URL, label: "GitHub" }] },
  ];
  return (
    <html lang={locale}>
      <body>
        <LocaleProvider locale={locale}>
        <header className="top">
          <div className="inner">
            <Link href={adminUi ? "/admin" : "/"} className="brand" aria-label={t("Cat-Egory home", "Cat-Egory ana sayfa")}><Brand />{adminUi && <span className="badge pending">admin</span>}</Link>
            {!adminUi && <MainNav links={links} label={t("Main", "Ana menü")} />}
            {!adminUi && <span className="desktop-gh"><GitHubStar label="GitHub" title={t("Source code on GitHub", "Kaynak kodu GitHub'da")} /></span>}
            <span className="desktop-lang"><LanguageSwitch /></span>
            {!adminUi && <MobileMenu links={links} footer={footer.flatMap((g) => g.links).filter((l, i, all) => l.href.startsWith("/") && !links.some((m) => m.href === l.href) && all.findIndex((x) => x.href === l.href) === i)} />}
          </div>
        </header>
        <main>{children}</main>
        {!adminUi && <VisitCount />}
        {adminUi ? (
          <footer className="plain"><div className="inner"><span className="brand"><Brand size={22} /></span><span>{t("Version", "Sürüm")} {pkg.version}</span></div></footer>
        ) : (
          <footer>
            <div className="inner">
              <div className="foot-cols">
                <div>
                  <span className="brand"><Brand size={26} /></span>
                  <p>{t("An independent, open project from Türkiye. The AI sets most categories, and every label shows its source.",
                        "Türkiye'den bağımsız ve açık bir proje. Kategorilerin çoğunu yapay zeka verir, her etiketin kaynağı görünür.")}</p>
                </div>
                {footer.map((group) => (
                  <nav key={group.title} aria-label={group.title}>
                    <b>{group.title}</b>
                    {group.links.map((l) => l.href.startsWith("/") ? <Link key={l.href + l.label} href={l.href}>{l.label}</Link>
                      : <a key={l.href} href={l.href} target="_blank" rel="noopener noreferrer">{l.label}</a>)}
                  </nav>
                ))}
              </div>
              <p className="foot-line">{t("Version", "Sürüm")} {pkg.version} · {t("Code Apache-2.0 · Categories CC BY 4.0 (Cat-Egory contributors) · Threat, ad and tracker lists CC0",
                                                "Kod Apache-2.0 · Kategoriler CC BY 4.0 (Cat-Egory contributors) · Tehdit, reklam ve izleyici listeleri CC0")}</p>
            </div>
          </footer>
        )}
        </LocaleProvider>
      </body>
    </html>
  );
}
