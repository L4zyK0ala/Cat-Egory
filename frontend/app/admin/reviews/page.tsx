import Link from "next/link";
import { publicApiUrl } from "@/lib/api";
import ReviewQueue from "@/components/ReviewQueue";
import QuickReview from "@/components/QuickReview";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function Reviews({ searchParams }: { searchParams: Promise<{ view?: string; queue?: string }> }) {
  const sp = await searchParams;
  const list = sp.view === "list";
  const initialQueue = sp.queue === "threats" ? "threats" : "categories";
  const { t } = await getT();
  return (<>
    <div className="section-head">
      <h1>{t("Review Queue", "İnceleme Kuyruğu")}</h1>
      <Link className="button secondary btn-sm" href={list ? "/admin/reviews" : "/admin/reviews?view=list"}>
        {list ? t("Quick Mode (Keyboard)", "Hızlı Mod (Klavye)") : t("List View", "Liste Görünümü")}
      </Link>
    </div>
    <p className="muted">{t("Model output is a claim. Approve it, set the right category, or reject. Confirmed threats become public risk flags. Approved and corrected answers become human-verified data.",
                            "Model çıktısı bir iddiadır. Onaylayın, doğru kategoriyi seçin ya da reddedin. Onaylanan tehditler herkese açık risk işaretine dönüşür. Onaylanan ve düzeltilen cevaplar insan tarafından doğrulanmış veri olur.")}</p>
    {list ? <ReviewQueue api={publicApiUrl()} /> : <QuickReview api={publicApiUrl()} initialQueue={initialQueue} />}
  </>);
}
