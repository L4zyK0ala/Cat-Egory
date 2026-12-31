import Link from "@/components/SiteLink";
import { publicApiUrl } from "@/lib/api";
import ReviewQueue from "@/components/ReviewQueue";
import QuickReview from "@/components/QuickReview";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function Reviews({ searchParams }: { searchParams: Promise<{ view?: string; queue?: string }> }) {
  const sp = await searchParams;
  const list = sp.view === "list";
  const initialQueue = sp.queue === "threats" || sp.queue === "categories" || sp.queue === "bulk" || sp.queue === "sample" ? sp.queue : "today";
  const { t } = await getT();
  return (
    <AdminPage title={t("Review", "İnceleme")} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("The model's answer is a claim. You decide.", "Modelin cevabı bir iddiadır. Kararı siz verirsiniz.")}
      how={t("Approve the answer, set the right category, or reject it. Confirmed threats become public risk flags. Approved and corrected answers become human-verified data.",
             "Cevabı onaylayın, doğru kategoriyi seçin ya da reddedin. Onaylanan tehditler herkese açık risk işaretine dönüşür. Onaylanan ve düzeltilen cevaplar insan tarafından doğrulanmış veri olur.")}
      actions={<Link className="button secondary btn-sm" href={list ? "/admin/reviews" : "/admin/reviews?view=list"}>
        {list ? t("One by one", "Tek tek") : t("As a list", "Liste olarak")}</Link>}>
      {list ? <ReviewQueue api={publicApiUrl()} /> : <QuickReview api={publicApiUrl()} initialQueue={initialQueue} />}
    </AdminPage>);
}
