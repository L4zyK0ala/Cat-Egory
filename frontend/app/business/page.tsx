import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import CopyText from "@/components/CopyText";
import { publicApiUrl } from "@/lib/api";
import { categoryName } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

/** Must match feeds/builder.BUSINESS_CATEGORIES. */
const BUSINESS = ["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons",
                  "hate-and-discrimination", "proxy-services", "piracy"];
const REPO = "https://github.com/L4zyK0ala/Cat-Egory";
const RELEASE_TAG = "v0.5.0";
const IMAGE_TAG = "0.5.0";
const UPDATER = `https://raw.githubusercontent.com/L4zyK0ala/Cat-Egory/${RELEASE_TAG}/dns/updater/cat-egory-dns-update`;

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/business" }, title: t("For Companies", "Kurumsal"),
           description: t("Use Cat-Egory block lists in your company's DNS servers and firewalls: BIND, Unbound, PowerDNS, Windows Server, FortiGate, Palo Alto, Sophos, MikroTik, Squid and MISP. No query leaves your network.",
                          "Cat-Egory engelleme listelerini şirketinizin DNS sunucuları ve güvenlik duvarlarında kullanın: BIND, Unbound, PowerDNS, Windows Server, FortiGate, Palo Alto, Sophos, MikroTik, Squid ve MISP. Hiçbir sorgu ağınızdan çıkmaz.") };
}

export default async function Business() {
  const { locale, t } = await getT();
  const feed = (name: string) => `${publicApiUrl()}/api/v1/feeds/${name}`;
  const install = `curl -fsSLo /usr/local/bin/cat-egory-dns-update ${UPDATER}
chmod 755 /usr/local/bin/cat-egory-dns-update`;
  const allowZone = `$TTL 300
$ORIGIN allow.local.
@ SOA localhost. hostmaster.localhost. (1 3600 600 86400 300)
@ NS localhost.
partner.example CNAME rpz-passthru.
*.partner.example CNAME rpz-passthru.`;

  const bindList = "/var/lib/bind/cat-egory/profile-business.rpz";
  const bindConf = `options {
  // ...
  response-policy {
    zone "allow.local" policy passthru;
    zone "rpz.cat-egory";
  } qname-wait-recurse no;
};
zone "allow.local"   { type primary; file "/etc/bind/allow.rpz"; allow-query { none; }; };
zone "rpz.cat-egory" { type primary; file "${bindList}"; allow-query { none; }; };`;
  const bindCron = `# /etc/cron.d/cat-egory
17 * * * * root /usr/local/bin/cat-egory-dns-update --feed profile-business.rpz --out ${bindList} --check "named-checkzone -q rpz.cat-egory" --reload "rndc reload rpz.cat-egory"`;

  const unboundList = "/var/lib/unbound/profile-business.rpz";
  const unboundConf = `server:
  module-config: "respip validator iterator"
remote-control:
  control-enable: yes
  control-interface: /run/unbound.ctl
rpz:
  name: allow.local.
  zonefile: /etc/unbound/allow.rpz
rpz:
  name: rpz.cat-egory.
  zonefile: ${unboundList}`;
  const unboundCron = `17 * * * * root /usr/local/bin/cat-egory-dns-update --feed profile-business.rpz --out ${unboundList} --reload "unbound-control auth_zone_reload rpz.cat-egory."`;

  const pdnsList = "/etc/powerdns/cat-egory/profile-business.rpz";
  const pdnsConf = `# recursor.yml
recursor:
  lua_config_file: /etc/powerdns/rpz.lua

-- rpz.lua: checked in this order, the allow list first
rpzFile("/etc/powerdns/allow.rpz", {policyName="allow"})
rpzFile("${pdnsList}", {policyName="cat-egory"})`;
  const pdnsCron = `17 * * * * root /usr/local/bin/cat-egory-dns-update --feed profile-business.rpz --out ${pdnsList} --reload "rec_control reload-lua-config && rec_control wipe-cache '.\\$'"`;

  const image = `docker run -d --name cat-egory-dns --restart unless-stopped \\
  -p 10.0.0.53:53:53/udp -p 10.0.0.53:53:53/tcp \\
  -e CATEGORY_PROFILE=profile-business -e REQUIRE_INITIAL_FEED=yes \\
  -v cat-egory-dns:/var/lib/cat-egory-dns ghcr.io/l4zyk0ala/cat-egory-dns:${IMAGE_TAG}`;
  const verifyImage = `gh attestation verify oci://ghcr.io/l4zyk0ala/cat-egory-dns:${IMAGE_TAG} --owner L4zyK0ala`;
  const buildLocal = `git clone ${REPO}.git && cd Cat-Egory && docker build -f dns/image/Dockerfile -t cat-egory-dns dns`;
  const windows = `# on each domain controller; 10.0.0.53 and 10.0.0.54 are two Cat-Egory DNS hosts
Set-DnsServerForwarder -IPAddress 10.0.0.53, 10.0.0.54 -UseRootHint $false`;
  const fortigate = `config system external-resource
  edit "cat-egory-business"
    set type domain
    set resource "${feed("profile-business.txt")}"
    set refresh-rate 60
  next
end
# Security Profiles -> DNS Filter -> Remote Categories: set "cat-egory-business" to Block`;
  const mikrotik = `/ip/dns/adlist/add url="${feed("profile-business.hosts")}" ssl-verify=yes`;
  const squidConf = `# /etc/squid/squid.conf
acl cat_block dstdomain "/etc/squid/profile-business.txt"
http_access deny cat_block`;
  const squidCron = `17 * * * * root /usr/local/bin/cat-egory-dns-update --feed profile-business.txt --out /etc/squid/profile-business.txt --reload "squid -k reconfigure"`;

  return (
    <div className="about">
      <h1>{t("For Companies", "Kurumsal")}</h1>
      <p className="lead">{t("Use Cat-Egory lists in your company's own DNS servers and firewalls. Your server downloads the list and decides locally: no query from your network ever reaches us.",
                             "Cat-Egory listelerini şirketinizin kendi DNS sunucuları ve güvenlik duvarlarında kullanın. Sunucunuz listeyi indirir ve kararı yerelde verir: ağınızdaki hiçbir sorgu bize ulaşmaz.")}</p>
      <nav className="jump-nav" aria-label={t("Jump to integration", "Entegrasyona atla")}>
        <a href="#bind">BIND 9</a>
        <a href="#unbound">Unbound</a>
        <a href="#powerdns">PowerDNS</a>
        <a href="#windows">Windows DNS / Docker</a>
        <a href="#fortigate">FortiGate</a>
        <a href="#paloalto">Palo Alto</a>
        <a href="#sophos">Sophos</a>
        <a href="#mikrotik">MikroTik</a>
        <a href="#squid">Squid</a>
        <a href="#soc">MISP &amp; RSS</a>
      </nav>

      <h2>{t("How It Works", "Nasıl çalışır")}</h2>
      <div className="panel stack">
        <ol>
          <li>{t("A small updater checks for a new list every hour and downloads it only when it changed.",
                 "Küçük bir güncelleyici saatte bir yeni liste olup olmadığına bakar. Yalnızca değiştiyse indirir.")}</li>
          <li>{t("Before installing, it checks the checksum, the format of every line, the entry count and that the list did not suddenly shrink. Anything wrong: the last good list stays.",
                 "Kurmadan önce sağlama toplamını, her satırın biçimini, kayıt sayısını ve listenin birden küçülmediğini denetler. Bir sorun varsa son sağlam liste yerinde kalır.")}</li>
          <li>{t("Your DNS server answers \"does not exist\" (NXDOMAIN) for listed domains and their subdomains. Your own allow list is checked first.",
                 "DNS sunucunuz listedeki alan adları ve alt alan adları için \"yok\" (NXDOMAIN) yanıtı verir. Önce sizin izin listeniz denetlenir.")}</li>
        </ol>
        <p className="muted">{t("If our address is unreachable, nothing changes on your side: the filter never empties because of us.",
                                "Adresimize ulaşılamazsa sizin tarafınızda hiçbir şey değişmez: filtre bizim yüzümüzden asla boşalmaz.")}</p>
      </div>

      <h2>{t("Pick a List", "Liste seçin")}</h2>
      <div className="panel">
        <table><tbody>
          <tr><th>{t("Business", "İş yeri")}</th><td>{t("Security, plus: ", "Güvenlik, artı: ")}{BUSINESS.map((c) => categoryName(locale, c, c)).join(", ")}.</td>
            <td className="mono">profile-business</td></tr>
          <tr><th>{t("Security", "Güvenlik")}</th><td>{t("Phishing, malware, scams and look-alikes confirmed by a person or Octryx.",
                                                       "Bir kişinin veya Octryx'in onayladığı oltalama, zararlı yazılım, dolandırıcılık ve taklit siteler.")}</td>
            <td className="mono">profile-security</td></tr>
          <tr><th>{t("Other", "Diğer")}</th><td>{t("The family profile or any single category, e.g. gambling. See ", "Aile profili ya da herhangi bir kategori, ör. kumar. Hepsi ")}
            <Link href="/feeds">{t("all lists", "tüm listeler")}</Link>{t(".", " sayfasında.")}</td><td className="mono">gambling</td></tr>
        </tbody></table>
      </div>
      <p className="muted">{t("The examples below use profile-business.rpz; replace the name to use another list. Every list exists in the RPZ format the servers below read.",
                              "Aşağıdaki örnekler profile-business.rpz kullanır. Başka bir liste için adı değiştirin. Her liste, aşağıdaki sunucuların okuduğu RPZ biçiminde de vardır.")}{" "}
        <CopyText value={feed("profile-business.rpz")} /></p>

      <h2>{t("The Updater", "Güncelleyici")}</h2>
      <div className="panel stack">
        <p>{t("A POSIX shell script of about 170 lines; it needs curl and sha256sum, which every Linux server has. The URL below is pinned to a release tag—read it before you run it:",
              "Yaklaşık 170 satırlık bir POSIX kabuk betiği. Her Linux sunucusunda bulunan curl ve sha256sum yeterli. Aşağıdaki adres belirli bir sürüm etiketine sabitlenmiştir—çalıştırmadan önce okuyun:")}{" "}
          <a href={`${REPO}/blob/${RELEASE_TAG}/dns/updater/cat-egory-dns-update`} rel="noopener">dns/updater ({RELEASE_TAG})</a></p>
        <pre className="mono">{install}</pre>
        <p className="muted">{t("Run it once with --init before you start the DNS server: if the download fails, it installs an empty list with a DEGRADED/UNPROTECTED warning so the server can start, and the next hourly run fills it. Add --require-initial-feed to fail closed instead. It exits 0 when the list is up to date and 1 when it kept the old one, so any monitoring can watch it.",
                                "DNS sunucusunu başlatmadan önce bir kez --init ile çalıştırın: indirme başarısız olursa sunucunun açılabilmesi için DEGRADED/UNPROTECTED uyarısıyla boş bir liste kurar, saatlik çalışma onu doldurur. Bunun yerine ilk indirme başarısız olduğunda durması için --require-initial-feed ekleyin. Liste güncelse 0, eskisini koruduysa 1 ile çıkar. Böylece izleme sisteminiz onu takip edebilir.")}</p>
      </div>

      <h2>{t("Local Allow List", "Yerel izin listesi")}</h2>
      <div className="panel stack">
        <p>{t("Domains you never want blocked, whatever the list says. One zone file, read before the Cat-Egory list; the examples below call it allow.rpz:",
              "Liste ne derse desin hiç engellenmesini istemediğiniz alan adları. Cat-Egory listesinden önce okunan tek bir bölge dosyası. Aşağıdaki örneklerde adı allow.rpz:")}</p>
        <pre className="mono">{allowZone}</pre>
      </div>

      <h2 id="bind">BIND 9</h2>
      <div className="panel stack">
        <p>{t("In named.conf:", "named.conf içine:")}</p>
        <pre className="mono">{bindConf}</pre>
        <p>{t("Every hour, as root:", "Saatte bir, root olarak:")}</p>
        <pre className="mono">{bindCron}</pre>
        <p className="muted">{t("BIND applies a reloaded policy zone within a minute (min-update-interval). On Debian and Ubuntu, AppArmor lets named read /var/lib/bind, hence the path.",
                                "BIND yeniden yüklenen politika bölgesini en geç bir dakika içinde uygular (min-update-interval). Debian ve Ubuntu'da AppArmor named'in /var/lib/bind'i okumasına izin verir. Yol bu yüzden orada.")}</p>
      </div>

      <h2 id="unbound">Unbound</h2>
      <div className="panel stack">
        <p>{t("In unbound.conf:", "unbound.conf içine:")}</p>
        <pre className="mono">{unboundConf}</pre>
        <p>{t("Every hour, as root:", "Saatte bir, root olarak:")}</p>
        <pre className="mono">{unboundCron}</pre>
        <p className="muted">{t("Unbound can also download the list by itself (url:), as on the ", "Unbound listeyi kendisi de indirebilir (url:), ")}
          <Link href="/integrations">{t("router setup page", "router kurulum sayfasındaki gibi")}</Link>
          {t(". The updater adds the checks above.", ". Güncelleyici yukarıdaki denetimleri ekler.")}</p>
      </div>

      <h2 id="powerdns">PowerDNS Recursor 5</h2>
      <div className="panel stack">
        <pre className="mono">{pdnsConf}</pre>
        <p>{t("Every hour, as root:", "Saatte bir, root olarak:")}</p>
        <pre className="mono">{pdnsCron}</pre>
        <p className="muted">{t("Recursor 5.4 reads only recursor.yml. wipe-cache drops answers cached before the new list, so a newly listed domain is blocked at once.",
                                "Recursor 5.4 yalnızca recursor.yml okur. wipe-cache yeni listeden önce önbelleğe alınmış yanıtları siler. Böylece listeye yeni giren alan adı hemen engellenir.")}</p>
      </div>

      <h2 id="windows">{t("Windows Server DNS (Active Directory)", "Windows Server DNS (Active Directory)")}</h2>
      <div className="panel stack">
        <p>{t("Windows DNS cannot load a policy zone. Keep it for your Active Directory zones and let it forward everything else to Cat-Egory DNS: a ready-made multi-architecture image (amd64 and arm64, incl. Raspberry Pi) running Unbound with DNSSEC validation and the updater.",
              "Windows DNS politika bölgesi yükleyemez. Active Directory bölgeleriniz için onu kullanmaya devam edin, geri kalan her şeyi Cat-Egory DNS'e yönlendirsin: DNSSEC doğrulamalı Unbound ve güncelleyici içeren hazır çoklu mimari imaj (amd64 ve arm64, Raspberry Pi dahil).")}</p>
        <pre className="mono">{image}</pre>
        <p className="muted">{t("Verify release image provenance before running:", "Çalıştırmadan önce sürüm imajının kaynağını doğrulayın:")} <span className="mono">{verifyImage}</span></p>
        <p className="muted">{t("Prefer to build the image yourself?", "İmajı kendiniz derlemek isterseniz:")} <span className="mono">{buildLocal}</span></p>
        <p>{t("Then, in PowerShell on each domain controller:", "Ardından her etki alanı denetleyicisinde PowerShell'de:")}</p>
        <pre className="mono">{windows}</pre>
        <table><tbody>
          <tr><td className="mono">CATEGORY_PROFILE</td><td>{t("the list (default profile-security)", "liste (varsayılan profile-security)")}</td></tr>
          <tr><td className="mono">ALLOW_FROM</td><td>{t("who may ask, CIDRs separated by spaces (default the private ranges)", "kimin sorabileceği, boşlukla ayrılmış CIDR'ler (varsayılan özel ağlar)")}</td></tr>
          <tr><td className="mono">FORWARD_TO</td><td>{t("upstream resolvers; empty = it resolves from the root servers itself", "üst çözümleyiciler (boşsa kök sunuculardan kendisi çözer)")}</td></tr>
          <tr><td className="mono">UPDATE_INTERVAL</td><td>{t("seconds between checks (default 3600)", "denetimler arası saniye (varsayılan 3600)")}</td></tr>
          <tr><td className="mono">LOG_BLOCKED</td><td>{t("yes = log every blocked query with the asking address (default no)", "yes = engellenen her sorguyu soran adresle kaydeder (varsayılan no)")}</td></tr>
          <tr><td className="mono">REQUIRE_INITIAL_FEED</td><td>{t("yes = abort startup if the first download fails instead of starting with an empty list (default no)", "yes = ilk indirme başarısız olursa boş listeyle başlamak yerine açılışı durdurur (varsayılan no)")}</td></tr>
          <tr><td className="mono">/etc/cat-egory/allow.txt</td><td>{t("optional file, one domain per line: never blocked", "isteğe bağlı dosya, her satırda bir alan adı: hiç engellenmez")}</td></tr>
        </tbody></table>
        <p className="muted">{t("10.0.0.53 stands for the host's own address: on Ubuntu, systemd-resolved already holds port 53 on 127.0.0.53. Run two copies on two hosts and list both as forwarders. The image is tested in our lab against broken and unreachable lists; our Windows Server test is next.",
                                "10.0.0.53 sunucunun kendi adresinin yerine geçer: Ubuntu'da 127.0.0.53'teki 53. portu systemd-resolved tutar. İki ayrı sunucuda iki kopya çalıştırın ve ikisini de yönlendirici olarak ekleyin. İmaj laboratuvarımızda bozuk ve ulaşılamayan listelere karşı test edildi. Windows Server testi sırada.")}</p>
      </div>

      <h2 id="fortigate">FortiGate (External Connector)</h2>
      <div className="panel stack">
        <p>{t("Add Cat-Egory as a Domain Name Threat Feed (Security Fabric → External Connectors → Threat Feeds → Domain Name), or via CLI:",
              "Cat-Egory'yi Alan Adı Tehdit Akışı olarak ekleyin (Security Fabric → External Connectors → Threat Feeds → Domain Name) ya da CLI ile:")}</p>
        <pre className="mono">{fortigate}</pre>
        <p className="muted">{t("FortiGate ignores lines starting with #, matches subdomains, and refreshes every 60 minutes. Use profile-security.txt if you only want confirmed threats.",
                                "FortiGate # ile başlayan yorum satırlarını yok sayar, alt alan adlarını kapsar ve 60 dakikada bir yeniler. Yalnızca onaylı tehditler için profile-security.txt kullanın.")}</p>
      </div>

      <h2 id="paloalto">Palo Alto Networks (PAN-OS EDL)</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Objects → External Dynamic Lists → Add → Type: Domain List.", "Objects → External Dynamic Lists → Add → Type: Domain List.")}</li>
          <li>{t("Source URL:", "Kaynak URL:")} <CopyText value={feed("profile-business.txt")} /></li>
          <li>{t("Check for Updates: Hourly. Attach the list in Objects → Security Profiles → Anti-Spyware → DNS Policies (Action: sinkhole or block) or URL Filtering.",
                 "Check for Updates: Hourly. Listeyi Objects → Security Profiles → Anti-Spyware → DNS Policies (sinkhole/block) veya URL Filtering altına ekleyin.")}</li>
        </ol>
      </div>

      <h2 id="sophos">Sophos Firewall</h2>
      <div className="panel stack">
        <ol>
          <li>{t("Active Threat Response → Third-party threat feeds → Add.", "Active Threat Response → Third-party threat feeds → Add.")}</li>
          <li>{t("Indicator type: Domain, Polling interval: 60 minutes, External URL:", "Gösterge türü: Domain, Yoklama aralığı: 60 dakika, Dış URL:")} <CopyText value={feed("profile-security.txt")} /></li>
          <li>{t("Set Action to Log and Drop (or Log only first while testing).", "Eylemi Log and Drop (test aşamasında önce Log only) olarak ayarlayın.")}</li>
        </ol>
      </div>

      <h2 id="mikrotik">MikroTik RouterOS (DNS Adlist)</h2>
      <div className="panel stack">
        <p>{t("RouterOS 7.15 and newer can load hosts-format lists directly:", "RouterOS 7.15 ve sonrası hosts biçimindeki listeleri doğrudan yükleyebilir:")}</p>
        <pre className="mono">{mikrotik}</pre>
        <p className="muted">{t("RouterOS matches the listed names directly; check your router's available RAM before loading large category lists.",
                                "RouterOS listedeki adları birebir eşler. Büyük kategori listelerini yüklemeden önce cihazın boş RAM miktarını kontrol edin.")}</p>
      </div>

      <h2 id="squid">Squid Proxy</h2>
      <div className="panel stack">
        <pre className="mono">{squidConf}</pre>
        <p>{t("Refresh hourly with the updater:", "Güncelleyici ile saatte bir yenileyin:")}</p>
        <pre className="mono">{squidCron}</pre>
      </div>

      <h2 id="soc">{t("SOC / Threat Intelligence Feeds (MISP & RSS)", "SOC / tehdit istihbaratı akışları (MISP ve RSS)")}</h2>
      <div className="panel stack">
        <p>{t("Confirmed domain threats (CC0 public domain) are also available for SIEM/SOAR tools and alert channels:",
              "Onaylanmış alan adı tehditleri (CC0 kamu malı) SIEM/SOAR araçları ve uyarı kanalları için de hazırdır:")}</p>
        <table><tbody>
          <tr><th>MISP Feed</th><td><CopyText value={feed("misp")} /></td></tr>
          <tr><th>RSS 2.0</th><td><CopyText value={feed("threats.rss")} /></td></tr>
        </tbody></table>
        <p className="muted">{t("Filter the RSS feed by threat type (?type=phishing) or brand (?brand=Ziraat). Live overview on ",
                                "RSS akışını tehdit türüne (?type=phishing) veya markaya (?brand=Ziraat) göre süzebilirsiniz. Canlı özet: ")}
          <Link href="/radar">{t("Threat Radar", "Tehdit radarı")}</Link>{t(".", ".")}</p>
      </div>

      <h2>{t("Privacy", "Gizlilik")}</h2>
      <div className="panel stack">
        <p>{t("Your DNS server asks us for one list, not for the names your people visit. The download is counted like any other list download (see ",
              "DNS sunucunuz bizden yalnızca listeyi ister, çalışanlarınızın ziyaret ettiği adları değil. İndirme diğer tüm liste indirmeleri gibi sayılır (bkz. ")}
          <Link href="/privacy">{t("Privacy", "Gizlilik")}</Link>
          {t("). Cat-Egory DNS keeps no query log unless you set LOG_BLOCKED=yes; if you do, that log is yours and stays on your network.",
             "). Cat-Egory DNS, LOG_BLOCKED=yes demediğiniz sürece sorgu kaydı tutmaz. Derseniz o kayıt sizindir ve ağınızda kalır.")}</p>
      </div>

      <h2>{t("Blocked by Mistake?", "Yanlışlıkla mı Engellendi?")}</h2>
      <div className="panel stack">
        <p>{t("Add it to your allow list right away, and report it from the domain's page; a person checks every report, and once it is corrected the next list no longer contains it.",
              "Hemen izin listenize ekleyin ve alan adının sayfasından bildirin. Her bildirime bir kişi bakar ve düzeltilirse sonraki listede yer almaz.")}</p>
      </div>

      <p className="muted">{t("Running Cat-Egory in a company network, or planning to? We would like to hear how it goes: ",
                              "Cat-Egory'yi bir şirket ağında kullanıyor ya da kullanmayı mı düşünüyorsunuz? Nasıl gittiğini duymak isteriz: ")}
        <Link href="/contact">{t("contact", "iletişim")}</Link>
        {t(". The business profile contains content categories and is CC BY 4.0: credit \"Cat-Egory contributors\".",
           ". İş yeri profili içerik kategorileri içerdiği için CC BY 4.0 lisanslıdır: \"Cat-Egory contributors\" diye kaynak gösterin.")}</p>
    </div>
  );
}
