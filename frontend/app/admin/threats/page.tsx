import { publicApiUrl } from "@/lib/api";
import UsomQueue from "@/components/UsomQueue";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

function siteName(): string {
  try {
    return new URL(process.env.PUBLIC_SITE_URL || "").host || "cat-egory.org";
  } catch {
    return "cat-egory.org";
  }
}

export default async function Threats() {
  const { locale, t } = await getT();
  return (
    <AdminPage title={t("Confirmed Threats", "Onaylanmış Tehditler")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("Threats we confirmed, and reporting them to the national CERT (USOM).",
              "Onayladığımız tehditler ve bunların USOM'a bildirilmesi.")}
      how={locale === "tr" ? <>
      Onayladığımız tehditleri T.C. Siber Güvenlik Başkanlığı&apos;na (USOM) bildirme kuyruğu. Her alan adı günde bir kez
      ulusal zararlı adres listesiyle karşılaştırılır; listede olmayan oltalama, dolandırıcılık,
      sahtecilik ve zararlı yazılımlar <b>Bildirilecek</b> sekmesinde bekler. Seçip
      metni okuyun ve <b>USOM&apos;a Gönder</b>&apos;e basın: e-posta yalnızca siz bastığınızda gider. Liste bir adresi
      eklediğinde kendiliğinden <b>USOM listeledi</b> sekmesine geçer. Bir işareti geri çekmek için <b>Tüm onaylanmış
      tehditler</b> sekmesini kullanın. Ulusal liste yalnızca iç kullanım içindir; şartları yeniden yayımlamaya izin vermez.
      </> : <>
      The queue for reporting our confirmed threats to the national CERT (USOM). Each domain is checked against the
      national malicious-address list once a day; those it lacks (phishing, scams, fraud and malware) wait under <b>To report</b>. Pick some, read the text
      and press <b>Send to USOM</b>: the e-mail goes only when you press it. When the list adds a domain, it moves to
      <b> Listed by USOM</b> by itself. To withdraw a flag, use <b>All confirmed threats</b>. The national list is for
      internal use only; its terms do not allow republishing it.
      </>}>
      <UsomQueue api={publicApiUrl()} site={siteName()} />
    </AdminPage>);
}
