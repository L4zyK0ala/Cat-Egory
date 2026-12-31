import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import AdtechTable, { type AdtechEntry } from "@/components/AdtechTable";
import { api, ApiError } from "@/lib/api";
import { formatDay, formatWhen, intl } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

// Every name on the Türkiye ad and tracker lists and why (backend/app/adtech.py, adtech_auto.py, GET /api/v1/adtech).
type Out = { decided_by: string; license: string; entries: AdtechEntry[];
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
  return (
    <>
      <h1>{t("Why is this name blocked?", "Bu ad neden engelleniyor?")}</h1>
      <p className="lead">{t("Every name on the Türkiye ad and tracker lists, with how many Turkish sites load it and how it got there.",
                             "Türkiye reklam ve izleyici listelerindeki her ad, kaç Türk sitesinin yüklediği ve listeye nasıl girdiği.")}</p>
      <ol className="steps">
        <li><b>{t("Seen", "Görülür")}</b>{t("At least five Turkish sites load the name.", "Adı en az beş Türk sitesi yükler.")}</li>
        <li><b>{t("Judged", "Değerlendirilir")}</b>{t("An AI model has to be sure that it serves ads or tracks visitors.", "Bir yapay zekâ modeli reklam sunduğundan ya da izlediğinden emin olmalıdır.")}</li>
        <li><b>{t("Tried", "Denenir")}</b>{t("Our crawler opens those sites with the name blocked. None may break.", "Tarayıcımız o siteleri ad engelliyken açar. Hiçbiri bozulmamalıdır.")}</li>
        <li><b>{t("Doubted", "Sorgulanır")}</b>{t("A second model looks for reasons not to block it.", "İkinci bir model engellememek için neden arar.")}</li>
        <li><b>{t("Tested again", "Yeniden denenir")}</b>{t("Every month. Two failures in a row take it off.", "Her ay. Üst üste iki kez kalan ad listeden çıkar.")}</li>
      </ol>
      <p className="muted">{t("No person checks the names one by one. CDNs, captchas, payment pages, video players and tag managers are never listed whole. When people also visit a tracker's own site, only the hosts that other sites load are blocked.",
                              "Adları tek tek bir insan kontrol etmez. CDN, captcha, ödeme, video oynatıcı ve etiket yöneticileri hiçbir zaman bütünüyle listelenmez. İzleyicinin kendi sitesi de ziyaret ediliyorsa yalnız başka sitelerin yüklediği alt adları engellenir.")}</p>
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
          <AdtechTable entries={data.entries} />
        </>)}
      <p className="muted"><Link href="/feeds">{t("← All feeds", "← Tüm listeler")}</Link></p>
    </>
  );
}
