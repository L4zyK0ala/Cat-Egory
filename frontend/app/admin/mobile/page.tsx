import { publicApiUrl } from "@/lib/api";
import AdminPage from "@/components/AdminPage";
import MobileThreats from "@/components/MobileThreats";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function Mobile() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Mobile Threats", "Mobil Tehditler")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("What scans show of attacks on phones: sites that were broken into, and names that attack.", "Taramalarda görülen, telefonlara yönelik saldırılar: ele geçirilmiş siteler ve saldıran adresler.")}
      how={t(
      "Every scanned home page is searched for published traces of exploit kits. A site that shows one was most likely broken into: it is never put on a block list. You tell the owner and, from Cat-Egory's own mail address, the national CERT (USOM); it is scanned daily until it is clean. The public list holds only attackers: names you confirm here, and confirmed threats that hand out an Android app. Our crawler is a desktop browser, so a kit that shows itself to iPhones alone stays unseen.",
      "Taranan her ana sayfada exploit kitlerinin yayımlanmış izleri aranır. İz görülen site büyük olasılıkla ele geçirilmiştir: engelleme listesine hiç girmez. Sahibine siz haber verirsiniz, USOM'a buradan Cat-Egory adresiyle yazarsınız; site temizlenene kadar her gün taranır. Herkese açık listede yalnız saldırganlar bulunur: burada onayladığınız adresler ve Android uygulaması dağıtan onaylı tehditler. Tarayıcımız masaüstü tarayıcısıdır; kendini yalnız iPhone'a gösteren bir kiti göremez.")}>
      <MobileThreats api={publicApiUrl()} />
    </AdminPage>);
}
