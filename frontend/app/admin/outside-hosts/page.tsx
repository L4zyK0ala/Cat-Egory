import { publicApiUrl } from "@/lib/api";
import OutsideHosts from "@/components/OutsideHosts";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function OutsideHostsPage() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Outside Hosts", "Dış Alan Adları")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("Which outside names our ad and tracker lists block. The system decides, you check a sample.", "Reklam ve izleyici listelerimizin hangi dış adları engelleyeceği. Sistem karar verir, siz bir örneğini denetlersiniz.")}
      how={t(
      "When a site is opened, it also loads things from other addresses: ads, trackers, fonts, videos. Our crawler notes those names on Türkiye's sites (host names only, never paths). A name on at least five Turkish sites is judged by the AI, and the crawler opens a few of the sites with it blocked. If the AI is sure and nothing breaks, it goes on a list. Your part is to check a random sample every week and to take off what should not be there.",
      "Bir site açılınca başka adreslerden de bir şeyler yükler: reklam, izleyici, yazı tipi, video. Tarayıcımız Türkiye'deki sitelerde bu adları not eder (yalnız alan adı, adres yolu asla). En az beş Türk sitesinde görülen adı yapay zekâ değerlendirir, tarayıcı da birkaç siteyi o ad engelliyken açar. Yapay zekâ eminse ve hiçbir site bozulmuyorsa ad listeye girer. Size düşen, her hafta rastgele bir örneği denetlemek ve listede olmaması gerekeni çıkarmak.")}>
      <OutsideHosts api={publicApiUrl()} />
    </AdminPage>);
}
