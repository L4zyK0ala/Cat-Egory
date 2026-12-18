import type { Metadata } from "next";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { formatWhen, intl } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

// Every name on the Türkiye ad and tracker lists and why (backend/app/adtech.py, GET /api/v1/adtech).
type Entry = { name: string; scope: "registrable" | "host"; list: "tr-ads" | "tr-trackers";
  kind: "ads" | "popunder" | "tracking"; listed_at: string; turkish_sites: number; request_types: string[] };
type Out = { decided_by: string; license: string; entries: Entry[] };

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/feeds/adtech" },
           title: t("Türkiye ad and tracker lists: every entry", "Türkiye reklam ve izleyici listeleri: tüm kayıtlar"),
           description: t("Every ad network and tracker on Cat-Egory's Türkiye lists, how many Turkish sites load it and when a person listed it.",
                          "Cat-Egory'nin Türkiye listelerindeki her reklam ağı ve izleyici, kaç Türk sitesinin yüklediği ve bir insanın ne zaman listeye aldığı.") };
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
        {t("Our crawler notes which outside names the home pages of Türkiye's sites load. A name is listed only when a person decides it serves ads or tracks visitors; no model decides. Names that would break sites (CDNs, captchas, payments, video players) are never listed whole.",
           "Tarayıcımız Türkiye'deki sitelerin ana sayfalarının hangi dış alan adlarını yüklediğini not eder. Bir ad yalnızca bir insan reklam sunduğuna ya da ziyaretçiyi izlediğine karar verirse listeye girer; bu kararı hiçbir model vermez. Siteleri bozacak adlar (CDN'ler, captcha'lar, ödeme ve video oynatıcılar) hiçbir zaman bütünüyle listelenmez.")}
      </p>
      {unpublished ? <div className="notice">{t("These lists are not published yet.", "Bu listeler henüz yayımlanmadı.")}</div>
        : data === null ? <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>
        : (<>
          <p className="muted">
            {t(`${n(data.entries.length)} entries · licence ${data.license} (public domain) · `,
               `${n(data.entries.length)} kayıt · lisans ${data.license} (kamu malı) · `)}
            {t("Something blocked that should not be? ", "Engellenmemesi gereken bir şey mi var? ")}
            <a href="https://github.com/L4zyK0ala/Cat-Egory/issues">{t("Report it on GitHub", "GitHub'da bildirin")}</a>
            {t(" or through ", " ya da ")}<Link href="/submit">{t("the correction form", "düzeltme formunu kullanın")}</Link>.
          </p>
          <div className="panel"><table>
            <thead><tr><th>{t("Name", "Ad")}</th><th>{t("List", "Liste")}</th>
              <th className="num">{t("Turkish sites", "Türk sitesi")}</th><th>{t("Loaded as", "Yükleme türü")}</th>
              <th>{t("Listed", "Listeye girdi")}</th></tr></thead>
            <tbody>{data.entries.map((e) => (
              <tr key={e.name}>
                <td className="mono">{e.name}{e.scope === "registrable" ? <span className="muted">{t(" + subdomains", " + alt alan adları")}</span> : null}</td>
                <td><span className="mono">{e.list}</span> <span className="muted">({kind(e.kind)})</span></td>
                <td className="num">{n(e.turkish_sites)}</td>
                <td className="muted">{e.request_types.join(", ")}</td>
                <td className="muted">{formatWhen(locale, e.listed_at)}</td>
              </tr>))}</tbody>
          </table></div>
        </>)}
      <p className="muted"><Link href="/feeds">{t("← All feeds", "← Tüm listeler")}</Link></p>
    </>
  );
}
