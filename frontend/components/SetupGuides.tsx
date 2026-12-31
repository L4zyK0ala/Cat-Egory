import type { ReactNode } from "react";
import Code from "./CodeBlock";
import CopyText from "./CopyText";
import DeveloperKeys from "./DeveloperKeys";
import Link from "./SiteLink";
import type { Outfit } from "./CostumedCat";
import type { T } from "@/lib/i18n";

// The guides behind the clothes rail (/setup). A guide says how far we have tried it: "lab" ran in dns/lab against broken
// and unreachable lists, "docs" follows the vendor's documentation and was not run on the device. Leave a step out rather
// than guess it.
export type Guide = { id: string; name: string; note: string; tried?: "lab" | "docs"; body: ReactNode };
export type ListId = "profile-security" | "profile-dns" | "profile-family" | "profile-business";

const REPO = "https://github.com/L4zyK0ala/Cat-Egory";
const RELEASE = "0.7.0";  // the updater and the DNS image visitors get: a published release, raised by hand after it is out
const UPDATER = `https://raw.githubusercontent.com/L4zyK0ala/Cat-Egory/v${RELEASE}/dns/updater/cat-egory-dns-update`;
const IMAGE = `ghcr.io/l4zyk0ala/cat-egory-dns:${RELEASE}`;

/** The page of a profile: its lists (the first is the one the examples start with) and its guides. */
export function guidesFor(who: Outfit, list: ListId, api: string, t: T): Guide[] {
  const feed = (ext: string, name: string = list) => `${api}/api/v1/feeds/${name}.${ext}`;
  const address = (ext: string) => <CopyText value={feed(ext)} />;
  const cron = (ext: string, out: string, reload: string, check = "") =>
    `17 * * * * root /usr/local/bin/cat-egory-dns-update --feed ${list}.${ext} --out ${out} ${check}--reload "${reload}"`;

  const updater: Guide = { id: "updater", name: t("The updater", "Güncelleyici"), note: t("first step for the servers below", "aşağıdaki sunucular için ilk adım"), tried: "lab", body: <>
    <p>{t("A short shell script that fetches the list every hour. It checks the checksum, every line and the number of entries before it installs anything. When something is wrong, or our address does not answer, your last good list stays.",
          "Listeyi saatte bir alan kısa bir kabuk betiği. Kurmadan önce sağlama toplamını, her satırı ve kayıt sayısını denetler. Bir sorun varsa ya da adresimiz yanıt vermiyorsa son sağlam listeniz yerinde kalır.")}</p>
    <Code>{`curl -fsSLo /usr/local/bin/cat-egory-dns-update ${UPDATER}\nchmod 755 /usr/local/bin/cat-egory-dns-update`}</Code>
    <p className="muted"><a href={`${REPO}/blob/v${RELEASE}/dns/updater/cat-egory-dns-update`} rel="noopener">{t("Read it before you run it", "Çalıştırmadan önce okuyun")}</a>
      {t(". Run it once with --init before the DNS server starts. It exits 0 when the list is up to date and 1 when it kept the old one, so your monitoring can watch it.",
         ". DNS sunucusu açılmadan önce bir kez --init ile çalıştırın. Liste güncelse 0, eskisini koruduysa 1 ile çıkar, izleme sisteminiz bunu takip edebilir.")}</p>
    <h4>{t("Names you never want blocked", "Hiç engellenmesini istemediğiniz adlar")}</h4>
    <p>{t("One zone file of your own, read before our list. The examples below call it allow.rpz:", "Bizim listemizden önce okunan, size ait tek bir bölge dosyası. Aşağıdaki örneklerde adı allow.rpz:")}</p>
    <Code>{`$TTL 300
$ORIGIN allow.local.
@ SOA localhost. hostmaster.localhost. (1 3600 600 86400 300)
@ NS localhost.
partner.example CNAME rpz-passthru.
*.partner.example CNAME rpz-passthru.`}</Code></> };

  if (who === "home") return [
    { id: "browser", name: t("Browser extension", "Tarayıcı eklentisi"), note: t("the easiest, one device", "en kolayı, tek cihaz"), body: <>
      <p>{t("Cat-Egory Guard stops a listed site before it opens. The browser's own blocker applies the list, so no address you visit leaves the device.",
            "Cat-Egory Guard, listedeki bir siteyi açılmadan durdurur. Listeyi tarayıcının kendi engelleyicisi uygular, gezdiğiniz adresler cihazınızdan çıkmaz.")}</p>
      {/* The stores' own badges, unmodified (public/badges/SOURCES.md) */}
      <div className="store-badges">
        <a href="https://chromewebstore.google.com/detail/cat-egory-guard/gijbgonihkfbijbbimehhlgfflngkekh" rel="noopener">
          <img src="/badges/chrome-web-store.png" width={185} height={56} alt={t("Available in the Chrome Web Store", "Chrome Web Store'da mevcut")} /></a>
        <a href="https://addons.mozilla.org/firefox/addon/cat-egory-guard/" rel="noopener">
          <img src="/badges/firefox-add-ons.svg" width={161} height={56} alt={t("Get the add-on for Firefox", "Firefox eklentisini edinin")} /></a>
        <a href="https://microsoftedge.microsoft.com/addons/detail/category-guard/obgniimbgalccobmoejfedhkbdceadhk" rel="noopener">
          <img src="/badges/microsoft-edge-add-ons.png" width={212} height={56} alt={t("Get it from Microsoft Edge Add-ons", "Microsoft Edge Add-ons'tan edinin")} /></a>
      </div>
      <p className="muted">{t("Brave and other Chromium browsers use the Chrome Web Store. Pick your list in the extension's settings.", "Brave ve diğer Chromium tarayıcılar Chrome Web Store'u kullanır. Listenizi eklentinin ayarlarından seçin.")}</p></> },
    { id: "adguard", name: "AdGuard Home", note: t("the whole home", "bütün ev"), body: <ol>
      <li>{t("Filters → DNS blocklists → Add blocklist → Add a custom list.", "Filtreler → DNS engelleme listeleri → Engelleme listesi ekle → Özel liste ekle.")}</li>
      <li>{t("Paste the address and save:", "Adresi yapıştırıp kaydedin:")} {address("adblock")}</li></ol> },
    { id: "pihole", name: "Pi-hole", note: t("the whole home", "bütün ev"), body: <>
      <ol><li>{t("Lists (Adlists) → add the address:", "Lists (Adlists) → adresi ekleyin:")} {address("txt")}</li>
        <li>{t("Tools → Update Gravity, or pihole -g.", "Tools → Update Gravity ya da pihole -g.")}</li></ol>
      <p className="muted">{t("Pi-hole blocks exactly the names in the list, not their subdomains.", "Pi-hole listedeki adları birebir engeller, alt alan adlarını engellemez.")}</p></> },
    { id: "openwrt", name: "OpenWrt", note: "router", tried: "docs", body: <>
      <p>{t("With the adblock package (luci-app-adblock), add the address as a custom blocklist source:", "adblock paketiyle (luci-app-adblock) adresi özel engelleme listesi kaynağı olarak ekleyin:")} {address("txt")}</p>
      <p className="muted">{t("Menu names differ between package versions.", "Menü adları paket sürümüne göre değişir.")}</p></> },
  ];

  if (who === "admin") return [
    { id: "opnsense", name: "OPNsense", note: "Unbound", tried: "docs", body: <ol>
      <li>{t("Services → Unbound DNS → Blocklist: enable it.", "Services → Unbound DNS → Blocklist: etkinleştirin.")}</li>
      <li>{t("Add the address to the list URLs and press Apply:", "Adresi liste URL'lerine ekleyip Apply'a basın:")} {address("txt")}</li></ol> },
    { id: "pfsense", name: "pfSense", note: "pfBlockerNG", tried: "docs", body: <>
      <ol><li>Firewall → pfBlockerNG → DNSBL → DNSBL Groups → Add.</li>
        <li>{t("Source definition: format Auto, state ON, source:", "Kaynak tanımı: biçim Auto, durum ON, kaynak:")} {address("txt")}</li>
        <li>{t("Action Unbound, save, then Update → Force → Run.", "Action Unbound, kaydedin, ardından Update → Force → Run.")}</li></ol>
      <p className="muted">{t("Turn on wildcard blocking in the DNSBL settings to block subdomains as well.", "Alt alan adlarını da engellemek için DNSBL ayarlarında wildcard engellemeyi açın.")}</p></> },
    { id: "fortigate", name: "FortiGate", note: "External Connector", tried: "docs", body: <>
      <p>{t("Security Fabric → External Connectors → Threat Feeds → Domain Name, or on the command line:", "Security Fabric → External Connectors → Threat Feeds → Domain Name ya da komut satırında:")}</p>
      <Code>{`config system external-resource
  edit "cat-egory"
    set type domain
    set resource "${feed("txt")}"
    set refresh-rate 60
  next
end
# Security Profiles -> DNS Filter -> Remote Categories: set "cat-egory" to Block`}</Code></> },
    { id: "paloalto", name: "Palo Alto", note: "PAN-OS EDL", tried: "docs", body: <ol>
      <li>Objects → External Dynamic Lists → Add → Type: Domain List.</li>
      <li>{t("Source, checked hourly:", "Kaynak, Check for Updates: Hourly:")} {address("txt")}</li>
      <li>{t("Attach it in Objects → Security Profiles → Anti-Spyware → DNS Policies, action sinkhole or block.", "Objects → Security Profiles → Anti-Spyware → DNS Policies altına ekleyin, eylem sinkhole ya da block.")}</li></ol> },
    { id: "sophos", name: "Sophos Firewall", note: t("threat feeds", "tehdit akışı"), tried: "docs", body: <ol>
      <li>Active Threat Response → Third-party threat feeds → Add.</li>
      <li>{t("Indicator type Domain, polling interval 60 minutes, address:", "Gösterge türü Domain, aralık 60 dakika, adres:")} {address("txt")}</li>
      <li>{t("Start with Log only, then change to Log and Drop.", "Önce Log only ile başlayın, sonra Log and Drop yapın.")}</li></ol> },
    { id: "mikrotik", name: "MikroTik", note: "RouterOS 7.15+", tried: "docs", body: <>
      <Code>{`/ip/dns/adlist/add url="${feed("hosts")}" ssl-verify=yes`}</Code>
      <p className="muted">{t("RouterOS blocks exactly the names in the list. Check the device's free memory before you load a large one.", "RouterOS listedeki adları birebir engeller. Büyük bir listeden önce cihazın boş belleğine bakın.")}</p></> },
    { id: "squid", name: "Squid", note: "proxy", tried: "docs", body: <>
      <p>{t("Install the updater from the ", "Önce ")}<Link href="/setup/office#updater">{t("large organisation page", "büyük kurum sayfasındaki")}</Link>{t(" first, then:", " güncelleyiciyi kurun, sonra:")}</p>
      <Code>{`# /etc/squid/squid.conf
acl cat_block dstdomain "/etc/squid/${list}.txt"
http_access deny cat_block

# /etc/cron.d/cat-egory
${cron("txt", `/etc/squid/${list}.txt`, "squid -k reconfigure")}`}</Code>
      <p className="muted">{t("Squid compares the names as they stand, subdomains are not covered.", "Squid adları olduğu gibi karşılaştırır, alt alan adlarını kapsamaz.")}</p></> },
  ];

  if (who === "office") {
    const bind = `/var/lib/bind/cat-egory/${list}.rpz`, unbound = `/var/lib/unbound/${list}.rpz`, pdns = `/etc/powerdns/cat-egory/${list}.rpz`;
    return [updater,
      { id: "windows", name: "Windows Server DNS", note: t("Active Directory, ready-made image", "Active Directory, hazır imaj"), body: <>
        <p>{t("Windows DNS cannot load a policy zone. It keeps your Active Directory zones and sends everything else to Cat-Egory DNS: an image with Unbound, DNSSEC validation and the updater, for amd64 and arm64. Run it on two hosts:",
              "Windows DNS politika bölgesi yükleyemez. Active Directory bölgeleriniz onda kalır, geri kalan her şeyi Cat-Egory DNS'e gönderir: Unbound, DNSSEC doğrulaması ve güncelleyici içeren, amd64 ve arm64 için hazır bir imaj. İki ayrı sunucuda çalıştırın:")}</p>
        <Code>{`docker run -d --name cat-egory-dns --restart unless-stopped \\
  -p 10.0.0.53:53:53/udp -p 10.0.0.53:53:53/tcp \\
  -e CATEGORY_PROFILE=${list} -e REQUIRE_INITIAL_FEED=yes \\
  -v cat-egory-dns:/var/lib/cat-egory-dns ${IMAGE}`}</Code>
        <p>{t("Then, in PowerShell on each domain controller:", "Ardından her etki alanı denetleyicisinde PowerShell'de:")}</p>
        <Code>{"Set-DnsServerForwarder -IPAddress 10.0.0.53, 10.0.0.54 -UseRootHint $false"}</Code>
        <p className="muted">{t("The image is tested in our lab, the Windows Server side is not yet. 10.0.0.53 stands for the host's own address.", "İmaj laboratuvarımızda denendi, Windows Server tarafı henüz denenmedi. 10.0.0.53 sunucunun kendi adresinin yerine geçer.")}</p>
        <details><summary>{t("Settings and checking the image", "Ayarlar ve imajı doğrulama")}</summary>
          <table><tbody>
            <tr><td className="mono">CATEGORY_PROFILE</td><td>{t("the list (default profile-security)", "liste (varsayılan profile-security)")}</td></tr>
            <tr><td className="mono">ALLOW_FROM</td><td>{t("who may ask, CIDRs separated by spaces (default the private ranges)", "kimin sorabileceği, boşlukla ayrılmış CIDR'ler (varsayılan özel ağlar)")}</td></tr>
            <tr><td className="mono">FORWARD_TO</td><td>{t("upstream resolvers, empty: it asks the root servers itself", "üst çözümleyiciler, boşsa kök sunuculardan kendisi çözer")}</td></tr>
            <tr><td className="mono">UPDATE_INTERVAL</td><td>{t("seconds between checks (default 3600)", "denetimler arası saniye (varsayılan 3600)")}</td></tr>
            <tr><td className="mono">LOG_BLOCKED</td><td>{t("yes: log every blocked query with the asking address (default no)", "yes: engellenen her sorguyu soran adresle kaydeder (varsayılan no)")}</td></tr>
            <tr><td className="mono">REQUIRE_INITIAL_FEED</td><td>{t("yes: do not start without a list (default no)", "yes: liste inmeden açılmaz (varsayılan no)")}</td></tr>
            <tr><td className="mono">/etc/cat-egory/allow.txt</td><td>{t("optional file, one domain per line: never blocked", "isteğe bağlı dosya, her satırda bir alan adı: hiç engellenmez")}</td></tr>
          </tbody></table>
          <Code>{`gh attestation verify oci://${IMAGE} --owner L4zyK0ala`}</Code></details></> },
      { id: "bind", name: "BIND 9", note: "RPZ", tried: "lab", body: <>
        <Code>{`// named.conf
options {
  // ...
  response-policy {
    zone "allow.local" policy passthru;
    zone "rpz.cat-egory";
  } qname-wait-recurse no;
};
zone "allow.local"   { type primary; file "/etc/bind/allow.rpz"; allow-query { none; }; };
zone "rpz.cat-egory" { type primary; file "${bind}"; allow-query { none; }; };`}</Code>
        <Code>{`# /etc/cron.d/cat-egory
${cron("rpz", bind, "rndc reload rpz.cat-egory", '--check "named-checkzone -q rpz.cat-egory" ')}`}</Code>
        <p className="muted">{t("BIND applies a new list within a minute. On Debian and Ubuntu, AppArmor lets named read /var/lib/bind, hence the path.", "BIND yeni listeyi en geç bir dakika içinde uygular. Debian ve Ubuntu'da AppArmor named'in /var/lib/bind'i okumasına izin verir, yol bu yüzden orada.")}</p></> },
      { id: "unbound", name: "Unbound", note: "RPZ", tried: "lab", body: <>
        <Code>{`# unbound.conf
server:
  module-config: "respip validator iterator"
remote-control:
  control-enable: yes
  control-interface: /run/unbound.ctl
rpz:
  name: allow.local.
  zonefile: /etc/unbound/allow.rpz
rpz:
  name: rpz.cat-egory.
  zonefile: ${unbound}`}</Code>
        <Code>{`# /etc/cron.d/cat-egory
${cron("rpz", unbound, "unbound-control auth_zone_reload rpz.cat-egory.")}`}</Code>
        <details><summary>{t("Without the updater, at home for example", "Güncelleyici olmadan, örneğin evde")}</summary>
          <p>{t("Unbound can fetch the zone itself. Keep the zonefile line: a restart while our address does not answer then does not switch the blocking off.",
                "Unbound bölgeyi kendisi de indirebilir. zonefile satırını silmeyin: adresimiz yanıt vermezken yeniden başlasa bile engelleme kapanmaz.")}</p>
          <Code>{`server:
  module-config: "respip validator iterator"
rpz:
  name: rpz.cat-egory.
  url: ${feed("rpz")}
  zonefile: /var/lib/unbound/rpz.cat-egory.zone
  rpz-action-override: nxdomain
  rpz-log: yes`}</Code></details></> },
      { id: "powerdns", name: "PowerDNS Recursor 5", note: "RPZ", tried: "lab", body: <>
        <Code>{`# recursor.yml
recursor:
  lua_config_file: /etc/powerdns/rpz.lua

-- rpz.lua: the allow list first
rpzFile("/etc/powerdns/allow.rpz", {policyName="allow"})
rpzFile("${pdns}", {policyName="cat-egory"})`}</Code>
        <Code>{`# /etc/cron.d/cat-egory
${cron("rpz", pdns, "rec_control reload-lua-config && rec_control wipe-cache '.\\$'")}`}</Code>
        <p className="muted">{t("Recursor 5.4 reads only recursor.yml. wipe-cache drops older answers, so a newly listed name is blocked at once.", "Recursor 5.4 yalnız recursor.yml okur. wipe-cache eski yanıtları siler, listeye yeni giren ad hemen engellenir.")}</p></> },
    ];
  }

  if (who === "soc") return [
    { id: "soc", name: "MISP", note: t("threat feed", "tehdit akışı"), body: <>
      <ol><li>{t("Sync Actions → Feeds → Add Feed. Source format: MISP Feed, input source: Network.", "Sync Actions → Feeds → Add Feed. Source format: MISP Feed, input source: Network.")}</li>
        <li>{t("Address, without a slash at the end:", "Adres, sonunda eğik çizgi olmadan:")} <CopyText value={`${api}/api/v1/feeds/misp`} /></li>
        <li>{t("Enable it and fetch. One event a day comes, for the last 30 days.", "Etkinleştirip çekin. Son 30 gün için günde bir olay gelir.")}</li></ol>
      <p className="muted">{t("We read the feed the way MISP does, event by event, but not on a MISP server of our own. Menu names differ between versions.", "Akışı MISP'in okuduğu yolla olay olay denedik, ama kendi MISP sunucumuzda değil. Menü adları sürüme göre değişir.")}</p></> },
    { id: "siem", name: "SIEM", note: t("match your DNS log", "DNS kaydınızla eşleştirin"), body: <>
      <p>{t("As a lookup table, without the comment lines and with active threats only:", "Arama tablosu olarak, açıklama satırları olmadan ve yalnız etkin tehditlerle:")}</p>
      <Code>{`curl -fsS ${api}/api/v1/feeds/threats.csv | grep -v '^#' | awk -F, 'NR==1 || $3 == "active"' > cat-egory-threats.csv`}</Code>
      <p>{t("To try it on a log file first. $4 is the column with the name, subdomains match too:", "Önce bir kayıt dosyasında denemek için. $4, adın bulunduğu sütun. Alt alan adları da eşleşir:")}</p>
      <Code>{`curl -fsS ${api}/api/v1/feeds/profile-security.txt | grep -v '^#' > threats.txt
awk 'NR == FNR { bad[$1]; next }
     { n = tolower($4); sub(/\\.$/, "", n)
       while (n != "") { if (n in bad) { print; break }; if (!sub(/^[^.]*\\./, "", n)) break } }' threats.txt dns.log`}</Code>
      <p className="muted">{t("The table says when a site was confirmed and by whom: a person or proof on the page.", "Tabloda sitenin ne zaman ve nasıl onaylandığı yazar: bir kişi ya da sayfadaki kanıt.")}</p></> },
    { id: "rss", name: "RSS", note: "Slack, Teams", body: <>
      <p><CopyText value={`${api}/api/v1/feeds/threats.rss`} /></p>
      <p>{t("Only one kind: add ?type=phishing. Only one brand: add ?brand=PayPal.", "Tek tür için sonuna ?type=phishing, tek marka için ?brand=PayPal ekleyin.")}</p></> },
  ];

  if (who === "isp") return [
    { id: "offer", name: t("What we offer", "Ne sunuyoruz?"), note: t("an extra service your subscriber asks for", "abonenin istediği ek hizmet"), body: <>
      <p>{t("A list for your own resolvers, for the subscribers who ask for protection. Your resolver fetches it every hour and answers by itself. No subscriber data and no query comes to us.",
            "Koruma isteyen aboneleriniz için kendi çözümleyicilerinizde kullanacağınız bir liste. Çözümleyiciniz listeyi saatte bir alır, yanıtı kendisi verir. Bize abone verisi de sorgu da gelmez.")}</p>
      <p>{t("The format is RPZ, which BIND, Unbound and PowerDNS read. The guides are on the ", "Biçim RPZ. BIND, Unbound ve PowerDNS okur. Adımlar ")}<Link href="/setup/office">{t("large organisation page", "büyük kurum sayfasında")}</Link>.</p></> },
    { id: "trial", name: t("A trial first", "Önce deneme"), note: t("a month, nothing blocked", "bir ay, engelleme yok"), body: <>
      <ol><li>{t("For a month your resolver only counts, it blocks nothing.", "Bir ay boyunca çözümleyiciniz yalnız sayar, hiçbir şeyi engellemez.")}</li>
        <li>{t("We look at the hits and the mistakes together.", "Takılan adlara ve yanlışlara birlikte bakarız.")}</li>
        <li>{t("Then you decide whether it is good enough for your subscribers.", "Sonra aboneleriniz için yeterli mi, siz karar verirsiniz.")}</li></ol>
      <p>{t("No provider uses it yet. If you would like to be the first, ", "Henüz kullanan bir sağlayıcı yok. İlk siz olmak isterseniz ")}<Link href="/contact">{t("write to us", "bize yazın")}</Link>.</p></> },
  ];

  return [
    { id: "ask", name: t("Ask about a site", "Bir siteyi sorun"), note: "API", body: <>
      <Code>{`curl ${api}/api/v1/domain/wikipedia.org`}</Code>
      <p>{t("The answer has the categories, where each came from, confirmed threats and the ready-made lists that block the site. 60 requests a minute work without a key. /api/v1/lookup takes 100 names at once, 1,000 with a key.",
            "Yanıtta kategoriler, her birinin kaynağı, onaylanmış tehditler ve siteyi engelleyen hazır listeler var. Anahtarsız dakikada 60 istek yapabilirsiniz. /api/v1/lookup tek seferde 100 ad alır, anahtarla 1.000.")}{" "}
        <a href={`${api}/api/docs`}>{t("Every endpoint →", "Bütün uç noktalar →")}</a></p></> },
    { id: "key", name: t("Your key", "Anahtarınız"), note: t("free, no account", "ücretsiz, hesapsız"), body: <>
      <p>{t("A key raises the limit and gives you a daily quota of your own. We do not ask your name or e-mail. It is read-only, shown once, and only its fingerprint is stored.",
            "Anahtar sınırı yükseltir ve size ayrı bir günlük kota verir. Adınızı ya da e-postanızı sormuyoruz. Salt okunurdur, bir kez gösterilir, yalnız parmak izi saklanır.")}</p>
      <DeveloperKeys api={api} /></> },
    { id: "data", name: t("The whole data", "Bütün veri"), note: "JSON, CSV", body: <>
      <table><tbody>
        <tr><th>{t("Categories", "Kategoriler")}</th><td><CopyText value={feed("json", "all")} /></td><td>CC BY 4.0</td></tr>
        <tr><th>{t("Threats with history", "Tehditler, geçmişiyle")}</th><td><CopyText value={feed("csv", "threats")} /></td><td>CC0</td></tr>
      </tbody></table>
      <p>{t("Instead of downloading everything again, ask for what changed: ", "Her şeyi yeniden indirmek yerine değişenleri sorun: ")}<Link href="/changes">{t("the change feed", "değişiklik akışı")}</Link>.</p></> },
  ];
}
