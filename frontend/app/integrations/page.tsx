import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import CopyText from "@/components/CopyText";
import { publicApiUrl } from "@/lib/api";
import { categoryName } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

const FAMILY = ["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons", "hate-and-discrimination", "proxy-services"];

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/integrations" }, title: t("Router and DNS Setup", "Router ve DNS kurulumu"),
           description: t("Use Cat-Egory lists in AdGuard Home, Pi-hole, OPNsense, pfSense, OpenWrt and Unbound.",
                          "Cat-Egory listelerini AdGuard Home, Pi-hole, OPNsense, pfSense, OpenWrt ve Unbound'da kullanın.") };
}

export default async function Integrations() {
  const { locale, t } = await getT();
  const feed = (name: string) => `${publicApiUrl()}/api/v1/feeds/${name}`;
  const unbound = `server:
  module-config: "respip validator iterator"

rpz:
  name: rpz.cat-egory.
  url: ${feed("profile-security.rpz")}
  zonefile: /var/lib/unbound/rpz.cat-egory.zone
  rpz-action-override: nxdomain
  rpz-log: yes`;
  return (
    <div className="about">
      <h1>{t("Router and DNS Setup", "Router ve DNS kurulumu")}</h1>
      <p className="lead">{t("Block threats or whole categories on your network with one address. The lists are rebuilt every hour; most devices fetch them once a day.",
                             "Tehditleri ya da kategorilerin tamamını ağınızda tek bir adresle engelleyin. Listeler saatte bir yenilenir. Çoğu cihaz günde bir kez indirir.")}</p>
      <nav className="jump-nav" aria-label={t("Jump to device", "Cihaza atla")}>
        <a href="#adguard">AdGuard Home</a>
        <a href="#pihole">Pi-hole</a>
        <a href="#opnsense">OPNsense</a>
        <a href="#pfsense">pfSense</a>
        <a href="#openwrt">OpenWrt</a>
        <a href="#unbound">Unbound</a>
        <a href="#browser">{t("Browser", "Tarayıcı")}</a>
      </nav>

      <h2>{t("Pick a List", "Liste seçin")}</h2>
      <div className="panel">
        <table><tbody>
          <tr><th>{t("Security", "Güvenlik")}</th><td>{t("Phishing, malware, scams and look-alikes confirmed by a person or Octryx. The safe default for any network.",
                                                       "Bir kişinin veya Octryx'in onayladığı oltalama, zararlı yazılım, dolandırıcılık ve taklit siteler. Her ağ için güvenli varsayılan.")}</td>
            <td className="mono">profile-security</td></tr>
          <tr><th>{t("Family", "Aile")}</th><td>{t("Security, plus: ", "Güvenlik, artı: ")}{FAMILY.map((c) => categoryName(locale, c, c)).join(", ")}.</td>
            <td className="mono">profile-family</td></tr>
          <tr><th>{t("DNS filter", "DNS filtresi")}</th><td>{t("Security, plus the ads and trackers that Turkish sites load. ", "Güvenlik, artı Türk sitelerinin yüklediği reklam ve izleyiciler. ")}
            <Link href="/feeds/adtech">{t("Every entry and its evidence", "Her kayıt ve kanıtı")}</Link>.</td><td className="mono">profile-dns</td></tr>
          <tr><th>{t("Business", "İş yeri")}</th><td>{t("The family categories plus piracy, for company networks. Company DNS servers: see ", "Şirket ağları için aile profilindeki kategoriler artı korsan içerik. Şirket DNS sunucuları için ")}
            <Link href="/business">{t("For Companies", "Kurumsal")}</Link>{t(".", " sayfasına bakın.")}</td><td className="mono">profile-business</td></tr>
          <tr><th>{t("One category", "Tek kategori")}</th><td>{t("Any category on its own, e.g. gambling. See ", "Herhangi bir kategori tek başına, ör. kumar. Hepsi ")}
            <Link href="/feeds">{t("all lists", "tüm listeler")}</Link>{t(".", " sayfasında.")}</td><td className="mono">gambling</td></tr>
        </tbody></table>
      </div>

      <h2>{t("Pick a Format", "Biçim seçin")}</h2>
      <div className="panel">
        <table>
          <thead><tr><th>{t("Ending", "Uzantı")}</th><th>{t("Content", "İçerik")}</th><th>{t("Subdomains", "Alt alan adları")}</th></tr></thead>
          <tbody>
            <tr><td className="mono">.adblock</td><td className="mono">||example.com^</td><td>{t("blocked", "engellenir")}</td></tr>
            <tr><td className="mono">.rpz</td><td>{t("DNS Response Policy Zone", "DNS Response Policy Zone")}</td><td>{t("blocked", "engellenir")}</td></tr>
            <tr><td className="mono">.txt</td><td>{t("one domain per line", "her satırda bir alan adı")}</td><td>{t("depends on the device", "cihaza bağlı")}</td></tr>
            <tr><td className="mono">.hosts</td><td className="mono">0.0.0.0 example.com</td><td>{t("not blocked", "engellenmez")}</td></tr>
          </tbody>
        </table>
      </div>

      <h2 id="adguard">AdGuard Home</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Filters → DNS blocklists → Add blocklist → Add a custom list.", "Filtreler → DNS engelleme listeleri → Engelleme listesi ekle → Özel liste ekle.")}</li>
          <li>{t("Paste the address and save:", "Adresi yapıştırıp kaydedin:")} <CopyText value={feed("profile-security.adblock")} /></li>
        </ol>
      </div>

      <h2 id="pihole">Pi-hole</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Lists (Adlists) → add the address:", "Lists (Adlists) → adresi ekleyin:")} <CopyText value={feed("profile-security.txt")} /></li>
          <li>{t("Update Gravity (Tools → Update Gravity, or pihole -g).", "Gravity'yi güncelleyin (Tools → Update Gravity ya da pihole -g).")}</li>
        </ol>
        <p className="muted">{t("Pi-hole matches the exact names in a .txt list; it does not block their subdomains.",
                                "Pi-hole .txt listesindeki adları birebir eşler. Alt alan adlarını engellemez.")}</p>
      </div>

      <h2 id="opnsense">OPNsense</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Services → Unbound DNS → Blocklist: enable it.", "Services → Unbound DNS → Blocklist: etkinleştirin.")}</li>
          <li>{t("Add the address to the list URLs and Apply:", "Adresi liste URL'lerine ekleyip Apply'a basın:")} <CopyText value={feed("profile-security.txt")} /></li>
        </ol>
      </div>

      <h2 id="pfsense">pfSense (pfBlockerNG)</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Firewall → pfBlockerNG → DNSBL → DNSBL Groups → Add.", "Firewall → pfBlockerNG → DNSBL → DNSBL Groups → Add.")}</li>
          <li>{t("Source definition: format Auto, state ON, source:", "Kaynak tanımı: biçim Auto, durum ON, kaynak:")} <CopyText value={feed("profile-security.txt")} /></li>
          <li>{t("Action Unbound, save, then Update → Force → Run.", "Action Unbound, kaydedin, ardından Update → Force → Run.")}</li>
        </ol>
        <p className="muted">{t("Turn on wildcard blocking in DNSBL settings to block subdomains as well.",
                                "Alt alan adlarını da engellemek için DNSBL ayarlarında wildcard engellemeyi açın.")}</p>
      </div>

      <h2 id="openwrt">OpenWrt</h2>
      <div className="panel stack">
        <p>{t("With the adblock package (luci-app-adblock), add the address as a custom blocklist source:",
              "adblock paketiyle (luci-app-adblock) adresi özel engelleme listesi kaynağı olarak ekleyin:")}{" "}
          <CopyText value={feed("profile-security.txt")} /></p>
        <p className="muted">{t("Menu names differ between package versions.", "Menü adları paket sürümüne göre değişebilir.")}</p>
      </div>

      <h2 id="unbound">Unbound (RPZ)</h2>
      <div className="panel stack">
        <p>{t("Unbound downloads the zone itself and blocks subdomains too. In unbound.conf:",
              "Unbound bölgeyi kendisi indirir ve alt alan adlarını da engeller. unbound.conf içine:")}</p>
        <pre className="mono">{unbound}</pre>
        <p className="muted">{t("Keep the zonefile line: Unbound saves every good download there and reads it at start, so a restart while our address is unreachable does not switch the blocking off. The folder must be writable by Unbound.",
                                "zonefile satırını silmeyin: Unbound her sağlam indirmeyi oraya kaydeder ve açılışta oradan okur. Adresimize ulaşılamadığı bir anda yeniden başlasa bile engelleme kapanmaz. Klasöre Unbound'un yazabilmesi gerekir.")}</p>
      </div>

      <h2 id="browser">{t("Browser Extension", "Tarayıcı eklentisi")}</h2>
      <div className="panel stack">
        <p>{t("Cat-Egory Guard stops a listed site before it opens: security, family, business or a custom list. The extension downloads the list and the browser's own blocker applies it, so no visited address leaves the device.",
               "Cat-Egory Guard, listedeki bir siteyi açılmadan durdurur: güvenlik, aile, iş yeri ya da özel liste. Eklenti listeyi indirir, tarayıcının kendi engelleyicisi uygular. Ziyaret edilen adreslerin hiçbiri cihazdan çıkmaz.")}</p>
        {/* The stores' own badges, unmodified (their rules): same height, a quarter of it as clear space, each a link
            to the listing. Files in public/badges. */}
        <div className="store-badges">
          <a href="https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh" rel="noopener">
            <img src="/badges/chrome-web-store.png" width={185} height={56} alt={t("Available in the Chrome Web Store", "Chrome Web Store'da mevcut")} /></a>
          <a href="https://addons.mozilla.org/firefox/addon/cat-egory-guard/" rel="noopener">
            <img src="/badges/firefox-add-ons.svg" width={161} height={56} alt={t("Get the add-on for Firefox", "Firefox eklentisini edinin")} /></a>
          <a href="https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk" rel="noopener">
            <img src="/badges/microsoft-edge-add-ons.png" width={212} height={56} alt={t("Get it from Microsoft Edge Add-ons", "Microsoft Edge Add-ons'tan edinin")} /></a>
        </div>
        <p className="muted" style={{ fontSize: 13 }}>{t("Brave and other Chromium browsers install it from the Chrome Web Store.", "Brave ve diğer Chromium tarayıcılar Chrome Web Store'dan kurar.")}</p>
      </div>

      <p className="muted">{t("The security profile is public domain (CC0); the family profile also contains content categories and is CC BY 4.0: credit \"Cat-egory contributors\". Something blocked that should not be? Report it from the domain's page; a person checks every report.",
                              "Güvenlik profili kamu malıdır (CC0). Aile profili içerik kategorilerini de içerdiği için CC BY 4.0 lisanslıdır: \"Cat-egory contributors\" diye kaynak gösterin. Engellenmemesi gereken bir şey mi var? Alan adının sayfasından bildirin. Her bildirime bir kişi bakar.")}</p>

    </div>
  );
}
