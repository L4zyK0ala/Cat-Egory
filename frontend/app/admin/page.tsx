import { publicApiUrl } from "@/lib/api";
import AdminConsole from "@/components/AdminConsole";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function Admin() {
  const { t } = await getT();
  return (
    <AdminPage title={t("Overview", "Genel bakış")} lead={t("The work that waits, most urgent first.", "Bekleyen işler, en acili üstte.")}>
      <AdminConsole api={publicApiUrl()} />
    </AdminPage>);
}
