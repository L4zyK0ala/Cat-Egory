import type { Metadata } from "next";
import Garment from "./Garment";
import OldAnchors from "./OldAnchors";
import { guidesFor, type ListId } from "./SetupGuides";
import SetupScene from "./SetupScene";
import Link from "./SiteLink";
import type { Outfit } from "./CostumedCat";
import { api, publicApiUrl } from "@/lib/api";
import { intl, type T } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Feed } from "@/lib/types";
import "./setup.css";

// One page for every way to use the lists. The visitor picks the clothes, Mr Kostüm puts them on, and only the steps that
// fit are shown. Every profile has an address of its own and works without JavaScript.
type Profile = { who: Outfit; name: [string, string]; line: [string, string]; ask: [string, string]; lists: ListId[] };
const NETWORK: ListId[] = ["profile-business", "profile-security", "profile-family", "profile-dns"];
export const PROFILES: Profile[] = [
  { who: "home", name: ["At home", "Evde"], ask: ["Where do you want it?", "Nereye kurmak istersiniz?"], lists: ["profile-family", "profile-dns", "profile-security"],
    line: ["The children's tablet, the television, the phones. Set it up once and every device at home has it.", "Çocukların tableti, televizyon, telefonlar. Bir kez kurarsınız, evdeki her cihaz yararlanır."] },
  { who: "admin", name: ["System administrator", "Sistem yöneticisi"], ask: ["Which device do you run?", "Hangi cihazı yönetiyorsunuz?"], lists: NETWORK,
    line: ["The firewall or the proxy is yours. The list comes to your device and the decision is made inside your network.", "Güvenlik duvarı ya da proxy sizde. Liste cihazınıza iner, karar ağınızın içinde verilir."] },
  { who: "office", name: ["Large organisation", "Büyük kurum"], ask: ["Which DNS server do you have?", "DNS sunucunuz hangisi?"], lists: NETWORK,
    line: ["Active Directory, several DNS servers, change approval. No query from your network reaches us.", "Active Directory, birden çok DNS sunucusu, değişiklik onayı. Ağınızdaki hiçbir sorgu bize ulaşmaz."] },
  { who: "soc", name: ["SOC team", "SOC ekibi"], ask: ["Where will you read it?", "Veriyi nereden okuyacaksınız?"], lists: [],
    line: ["Look-alikes and phishing aimed at Türkiye, with dates and how each was confirmed. Public domain (CC0).", "Türkiye'yi hedef alan taklit ve oltalama siteleri, tarihi ve nasıl onaylandığıyla. Kamu malı (CC0)."] },
  { who: "isp", name: ["Internet provider", "İnternet sağlayıcı"], ask: ["How would it work?", "Nasıl olur?"], lists: [],
    line: ["A source for a protection your subscribers ask for. The list comes to you, their data does not come to us.", "Abonelerinizin istediği bir koruma için kaynak. Liste size gelir, abone verisi bize gelmez."] },
  { who: "dev", name: ["Developer", "Geliştirici"], ask: ["What do you want to do?", "Ne yapmak istiyorsunuz?"], lists: [],
    line: ["Ask about one site or download the whole data. You get a key without an account.", "Tek bir siteyi sorun ya da bütün veriyi indirin. Hesap açmadan anahtar alırsınız."] },
];
const LISTS: Record<ListId, { name: [string, string]; what: [string, string] }> = {
  "profile-security": { name: ["Security", "Güvenlik"], what: ["Confirmed phishing, malware and scams.", "Onaylanmış oltalama, zararlı yazılım ve dolandırıcılık siteleri."] },
  "profile-dns": { name: ["DNS filter", "DNS filtresi"], what: ["Security plus the ads and trackers that Turkish sites load.", "Güvenlik listesi artı Türk sitelerinin yüklediği reklam ve izleyiciler."] },
  "profile-family": { name: ["Family", "Aile"], what: ["Security plus adult content, gambling, drugs, violence, weapons, hate and proxies.", "Güvenlik listesi artı yetişkin içerik, kumar, uyuşturucu, şiddet, silah, nefret ve proxy siteleri."] },
  "profile-business": { name: ["Business", "İş yeri"], what: ["The family list plus pirated content.", "Aile listesi artı korsan içerik."] },
};
export const pathOf = (who: Outfit) => (who === "home" ? "/setup" : `/setup/${who}`);

export async function setupMetadata(who: Outfit): Promise<Metadata> {
  const { t } = await getT();
  const p = PROFILES.find((x) => x.who === who)!;
  return { alternates: { canonical: pathOf(who) }, title: who === "home" ? t("Setup", "Kurulum") : `${t(...p.name)}: ${t("setup", "kurulum")}`,
           description: `${t(...p.line)} ${who === "home" ? "AdGuard Home, Pi-hole, OpenWrt." : who === "admin" ? "OPNsense, pfSense, FortiGate, Palo Alto, Sophos, MikroTik, Squid."
             : who === "office" ? "Windows Server DNS, BIND, Unbound, PowerDNS." : who === "soc" ? "MISP, SIEM, RSS." : ""}`.trim() };
}

const tried = (t: T, how?: "lab" | "docs") => how === "lab" ? <span className="badge ok">{t("tested in our lab", "laboratuvarımızda denendi")}</span>
  : how === "docs" ? <span className="badge">{t("from the vendor's documentation, not run on a device by us", "üreticinin belgesine göre, cihazda denemedik")}</span> : null;

export default async function Setup({ who, wanted }: { who: Outfit; wanted?: string }) {
  const { locale, t } = await getT();
  const p = PROFILES.find((x) => x.who === who)!;
  const base = publicApiUrl();
  const feeds = await api<Feed[]>("/api/v1/feeds", 300).catch(() => null);
  const records = (id: string) => feeds?.find((f) => f.name === `${id}.txt`)?.records;
  const lists = p.lists.filter((id) => !feeds || records(id) !== undefined);  // the ad lists may not be published
  const list = lists.find((id) => id === wanted) ?? lists[0] ?? "profile-security";
  const guides = guidesFor(who, list, base, t);
  // where each guide stands, for links to the old pages (#fortigate)
  const places = Object.fromEntries(PROFILES.flatMap((x) => guidesFor(x.who, "profile-security", "", t).map((g) => [g.id, pathOf(x.who)])));
  return (
    <div className="setup">
      <OldAnchors guides={places} />
      <h1>{locale === "tr" ? <>Mr Kostüm bugün <em>ne giysin?</em></> : <>What should Mr Kostüm <em>wear today?</em></>}</h1>
      <p className="lead">{t("Pick the clothes that fit you. The steps, the right list and the ready address follow.", "Askıdan size uyanı seçin. Adımlar, doğru liste ve hazır adres ona göre gelir.")}</p>
      <div className="stage">
        <nav aria-label={t("Who is it for?", "Kim için?")}><ul className="clothes-rail">
          {PROFILES.map((x) => (
            <li key={x.who}><Link href={pathOf(x.who)} scroll={false} aria-current={x.who === who ? "page" : undefined}><Garment wear={x.who} empty={x.who === who} /><b>{t(...x.name)}</b></Link></li>))}
        </ul></nav>
        <SetupScene who={who} t={t} />
        <p className="role"><b>{t(...p.name)}</b> <span>{t(...p.line)}</span></p>
      </div>

      <div className="setup-work">
        <nav className="setup-menu" aria-label={t(...p.ask)}>
          <h2>{t(...p.ask)}</h2>
          <ul>{guides.map((g) => <li key={g.id}><a href={`#${g.id}`}><b>{g.name}</b> <small>{g.note}</small></a></li>)}</ul>
        </nav>
        <div>
          {lists.length > 0 && <section className="pick-list" aria-label={t("Which list?", "Hangi liste?")}>
            <h2>{t("Which list?", "Hangi liste?")}</h2>
            <div className="list-pills">{lists.map((id) => (
              <Link key={id} href={`${pathOf(who)}?list=${id}`} scroll={false} aria-current={id === list ? "true" : undefined}>{t(...LISTS[id].name)}</Link>))}</div>
            <p className="muted">{t(...LISTS[list].what)}{records(list) !== undefined && ` ${records(list)!.toLocaleString(intl(locale))} ${t("sites.", "site.")}`}{" "}
              {t("The addresses below change with it. ", "Aşağıdaki adresler buna göre değişir. ")}<Link href="/feeds">{t("Compare the lists →", "Listeleri karşılaştırın →")}</Link></p>
          </section>}
          {guides.map((g) => (
            <section key={g.id} id={g.id} className="guide">
              <h2>{g.name} {tried(t, g.tried)}</h2>
              <div className="stack">{g.body}</div>
            </section>))}
          <p className="muted setup-foot">{lists.length > 0 && t("Family and Business hold content categories and are CC BY 4.0: credit “Cat-egory contributors”. Security and DNS filter are public domain. ",
                                                                "Aile ve İş yeri içerik kategorileri içerir, lisansı CC BY 4.0: “Cat-egory contributors” diye kaynak gösterin. Güvenlik ve DNS filtresi kamu malıdır. ")}
            {who !== "dev" && who !== "isp" && t("Something blocked by mistake? Report it from the site's page here, the next list leaves it out once it is corrected.",
                                                "Yanlış engellenen bir site mi var? Buradaki sayfasından bildirin. Düzeltilince sonraki listede yer almaz.")}</p>
        </div>
      </div>
    </div>
  );
}
