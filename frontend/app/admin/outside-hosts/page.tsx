import { publicApiUrl } from "@/lib/api";
import OutsideHosts from "@/components/OutsideHosts";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function OutsideHostsPage() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Outside Hosts", "Dış Alan Adları")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("The ad and tracker lists, made and checked by the system itself.", "Reklam ve izleyici listeleri. Sistem kendisi hazırlar ve kendisi denetler.")}
      how={t(
      "When a site is opened, it also loads things from other addresses: ads, trackers, fonts, videos. Our crawler notes those names on Türkiye's sites (host names only, never paths). A name on at least five Turkish sites goes through four questions: a model says what it is, the crawler opens a few of the sites with it blocked, a second model looks for reasons not to block it, and once listed it is tested again every month. Names that carry a site's own code as well (Google Tag Manager, form builders, video ad players) are never blocked.",
      "Bir site açılınca başka adreslerden de bir şeyler yükler: reklam, izleyici, yazı tipi, video. Tarayıcımız Türkiye'deki sitelerde bu adları not eder (yalnız alan adı, adres yolu asla). En az beş Türk sitesinde görülen ad dört sorudan geçer: bir model ne olduğunu söyler, tarayıcı birkaç siteyi o ad engelliyken açar, ikinci bir model engellememek için neden arar, listeye girince de her ay yeniden denenir. Sitenin kendi kodunu da taşıyan adlar (Google Tag Manager, form araçları, reklamlı video oynatıcılar) hiç engellenmez.")}>
      <OutsideHosts api={publicApiUrl()} />
    </AdminPage>);
}
