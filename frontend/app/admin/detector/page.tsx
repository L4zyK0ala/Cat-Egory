import { publicApiUrl } from "@/lib/api";
import Detector from "@/components/Detector";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function DetectorPage() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Laser Pointer", "Lazer Pointer")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("Our page-proof phishing detector, measured against people's decisions.", "Sayfa kanıtına dayanan oltalama dedektörümüz, insan kararlarıyla ölçülür.")}
      how={t(
      "Our page-proof threat detector, named after what every cat chases. Our own phishing rule: a page that asks for a password, card or SMS code, claims a brand, is not that brand's site, and whose name is suspect or certificate new. It is measured against people's decisions; it may flag by itself only once it has proven itself and the switch is on.",
      "Sayfa kanıtına dayanan tehdit dedektörümüz; adını her kedinin peşinden koştuğu ışıktan alır. Kendi oltalama kuralımız: şifre, kart ya da SMS kodu isteyen, bir marka olduğunu söyleyen, o markanın sitesi olmayan, adı şüpheli ya da sertifikası yeni bir sayfa. İnsan kararlarıyla ölçülür; ancak kendini kanıtlayınca ve anahtar açıksa tek başına işaret koyabilir.")}>
      <Detector api={publicApiUrl()} />
    </AdminPage>);
}
