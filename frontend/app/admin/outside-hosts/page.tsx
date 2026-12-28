import { publicApiUrl } from "@/lib/api";
import OutsideHosts from "@/components/OutsideHosts";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function OutsideHostsPage() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Outside Hosts", "Dış Alan Adları")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("The ad networks, trackers and CDNs Türkiye's sites load, and the decisions on them.", "Türkiye'deki sitelerin yüklediği reklam ağları, izleyiciler ve CDN'ler; ve bunlara verilen kararlar.")}
      how={t(
      "Outside names the home pages we scan load: ad networks, trackers, CDNs, fonts, widgets. Host names and request types only, never paths. The Türkiye ad and tracker lists come from the decisions made here. A name on many sites is not an ad server by that alone; CDNs and fonts are on many sites too.",
      "Taradığımız ana sayfaların yüklediği dış alan adları: reklam ağları, izleyiciler, CDN'ler, fontlar, bileşenler. Yalnız alan adı ve istek türü, adres yolu asla. Türkiye reklam ve izleyici listeleri burada verilen kararlardan oluşur. Çok sitede görülmek tek başına reklam sunucusu olmak demek değildir; CDN'ler ve fontlar da çok sitede görülür.")}>
      <OutsideHosts api={publicApiUrl()} />
    </AdminPage>);
}
