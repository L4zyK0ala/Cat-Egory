import { publicApiUrl } from "@/lib/api";
import OutsideHosts from "@/components/OutsideHosts";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function OutsideHostsPage() {
  const { t } = await getT();
  return (<><h1>{t("Outside Hosts", "Dış Alan Adları")}</h1>
    <p className="muted">{t(
      "Outside names the home pages we scan load: ad networks, trackers, CDNs, fonts, widgets. Host names and request types only, never paths. A measurement towards a Türkiye ad and tracker list: nothing here is published or blocked. A name on many sites is not an ad server by that alone; CDNs and fonts are on many sites too.",
      "Taradığımız ana sayfaların yüklediği dış alan adları: reklam ağları, izleyiciler, CDN'ler, fontlar, bileşenler. Yalnız alan adı ve istek türü, adres yolu asla. Türkiye reklam ve izleyici listesine yönelik bir ölçüm: buradan hiçbir şey yayınlanmaz ya da engellenmez. Çok sitede görülmek tek başına reklam sunucusu olmak demek değildir; CDN'ler ve fontlar da çok sitede görülür.")}</p>
    <OutsideHosts api={publicApiUrl()} /></>);
}
