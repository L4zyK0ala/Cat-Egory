import { publicApiUrl } from "@/lib/api";
import ModerationQueue from "@/components/ModerationQueue";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function Moderation() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Moderation", "Moderasyon")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("What visitors reported and suggested.", "Ziyaretçilerin bildirdikleri ve önerdikleri.")}
      how={t("Community reports and suggestions. Evidence URLs are shown as text; open them only in an isolated browser.",
                            "Topluluk bildirimleri ve önerileri. Kanıt bağlantıları metin olarak gösterilir; yalnızca yalıtılmış bir tarayıcıda açın.")}>
      <ModerationQueue api={publicApiUrl()} />
    </AdminPage>);
}
