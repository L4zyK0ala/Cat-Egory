import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { api, ApiError } from "@/lib/api";
import { formatDay, formatWhen, intl } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

// Every name on the Türkiye ad and tracker lists and why (backend/app/adtech.py, adtech_auto.py, GET /api/v1/adtech).
type Entry = { name: string; scope: "registrable" | "host" | "hosts"; blocks: string[]; list: "tr-ads" | "tr-trackers";
  kind: "ads" | "popunder" | "tracking"; listed_at: string; turkish_sites: number; request_types: string[];
  decided_by: "person" | "auto"; confidence: number | null; tested_at: string | null };
type Out = { decided_by: string; license: string; entries: Entry[];
  checks: { days: number; tested: number; confirmed: number; dropped: number } };

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/feeds/adtech" },
           title: t("Türkiye ad and tracker lists: every entry", "Türkiye reklam ve izleyici listeleri: tüm kayıtlar"),
           description: t("Every ad network and tracker on Cat-Egory's Türkiye lists, how many Turkish sites load it, who listed it and when.",
                          "Cat-Egory'nin Türkiye listelerindeki her reklam ağı ve izleyici, kaç Türk sitesinin yüklediği, kimin ve ne zaman listeye aldığı.") };
}

export default async function AdtechEntries() {
  const { locale, t } = await getT();
  let data: Out | null = null;
  let unpublished = false;
  try {
    data = await api<Out>("/api/v1/adtech", 300);
  } catch (e) {
    unpublished = e instanceof ApiError && e.status === 404;
  }
  const n = (v: number) => v.toLocaleString(intl(locale));
  const kind = (k: Entry["kind"]) => (k === "ads" ? t("ads", "reklam") : k === "popunder" ? "pop-under" : t("tracker", "izleyici"));
  return (
    <>
      <h1>{t("Ad and tracker lists: every entry", "Reklam ve izleyici listeleri: tüm kayıtlar")}</h1>
      <p className="lead">
        {t("Our crawler notes which outside names the home pages of Türkiye's sites load. A name loaded by at least five Turkish sites is checked: an AI model judges from the evidence (what the name is loaded as, the sites' ads.txt files, its own home page) whether it serves ads or tracks visitors, and the crawler opens Turkish sites that load it once more with the name blocked. A second model then looks for reasons not to block it. A name is listed only when the first model is sure, no page broke without it and the second agrees that visitors lose nothing. Every entry is tested again each month and comes off by itself when it fails twice. No person checks the entries one by one. Names that would break sites (CDNs, captchas, payments, video players, tag managers) are never listed whole, and a tracker whose name is also a site people visit is blocked only on the hosts that sites load from it.",
           "Tarayıcımız Türkiye'deki sitelerin ana sayfalarının hangi dış alan adlarını yüklediğini not eder. En az beş Türk sitesinin yüklediği her ad incelenir: bir yapay zekâ modeli kanıtlara (adın nasıl yüklendiği, sitelerin ads.txt dosyaları, adın kendi ana sayfası) bakarak reklam sunup sunmadığına ya da ziyaretçiyi izleyip izlemediğine karar verir; tarayıcı da o adı yükleyen Türk sitelerini bir kez de ad engellenmiş olarak açar. Ardından ikinci bir model, engellememek için neden arar. Bir ad yalnızca ilk model eminse, hiçbir sayfa onsuz bozulmadıysa ve ikinci model de ziyaretçinin bir şey kaybetmeyeceğini söylüyorsa listeye girer. Her kayıt her ay yeniden denenir; iki kez üst üste kalırsa kendiliğinden çıkar. Kayıtları tek tek bir insan kontrol etmez. Siteleri bozacak adlar (CDN'ler, captcha'lar, ödeme, video oynatıcılar ve etiket yöneticileri) hiçbir zaman bütünüyle listelenmez. Adı aynı zamanda ziyaret edilen bir site olan izleyicinin yalnızca sitelerin yüklediği alt adları engellenir.")}
      </p>
      {unpublished ? <div className="notice">{t("These lists are not published yet.", "Bu listeler henüz yayımlanmadı.")}</div>
        : data === null ? <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>
        : (<>
          <p className="muted">
            {t(`${n(data.entries.length)} entries · licence ${data.license} (public domain) · `,
               `${n(data.entries.length)} kayıt · lisans ${data.license} (kamu malı) · `)}
            {data.checks.tested > 0
              ? t(`tested again in the last ${data.checks.days} days: ${n(data.checks.tested)}, taken off: ${n(data.checks.dropped)} · `,
                  `son ${data.checks.days} günde yeniden denenen: ${n(data.checks.tested)}, listeden çıkan: ${n(data.checks.dropped)} · `)
              : null}
            {t("Something blocked that should not be? ", "Engellenmemesi gereken bir şey mi var? ")}
            <a href="https://github.com/L4zyK0ala/Cat-Egory/issues">{t("Report it on GitHub", "GitHub'da bildirin")}</a>
            {t(" or through ", " ya da ")}<Link href="/submit">{t("the correction form", "düzeltme formunu kullanın")}</Link>.
          </p>
          <div className="panel"><table>
            <thead><tr><th>{t("Name", "Ad")}</th><th>{t("List", "Liste")}</th>
              <th className="num">{t("Turkish sites", "Türk sitesi")}</th><th>{t("Loaded as", "Yükleme türü")}</th>
              <th>{t("Decided by", "Karar")}</th><th>{t("Listed", "Listeye girdi")}</th></tr></thead>
            <tbody>{data.entries.map((e) => (
              <tr key={e.name}>
                <td className="mono">{e.name}{e.scope === "registrable" ? <span className="muted">{t(" + subdomains", " + alt alan adları")}</span>
                  : e.scope === "hosts" ? <><span className="muted">{t(", only:", ", yalnız:")}</span>
                    <div className="muted small">{e.blocks.slice(0, 6).join(" ")}{e.blocks.length > 6 ? ` +${n(e.blocks.length - 6)}` : ""}</div></> : null}</td>
                <td><span className="mono">{e.list}</span> <span className="muted">({kind(e.kind)})</span></td>
                <td className="num">{n(e.turkish_sites)}</td>
                <td className="muted">{e.request_types.join(", ")}</td>
                <td className="muted">{e.decided_by === "auto"
                  ? t(`automatic${e.confidence !== null ? ` (${Math.round(e.confidence * 100)}%)` : ""}`,
                      `otomatik${e.confidence !== null ? ` (%${Math.round(e.confidence * 100)})` : ""}`)
                  : t("a person", "insan")}
                  {e.tested_at ? t(` · tested ${formatDay(locale, e.tested_at)}`, ` · ${formatDay(locale, e.tested_at)} denendi`) : null}</td>
                <td className="muted">{formatWhen(locale, e.listed_at)}</td>
              </tr>))}</tbody>
          </table></div>
        </>)}
      <p className="muted"><Link href="/feeds">{t("← All feeds", "← Tüm listeler")}</Link></p>
    </>
  );
}
