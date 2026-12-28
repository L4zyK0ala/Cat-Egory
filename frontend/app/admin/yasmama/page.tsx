import { publicApiUrl } from "@/lib/api";
import YasMama from "@/components/YasMama";
import AdminPage from "@/components/AdminPage";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export default async function YasMamaPage() {
  const { t } = await getT();
  return (
    <AdminPage title={"Yaş Mama"} howLabel={t("How it works", "Nasıl çalışır?")}
      lead={t("Our own local classifier next to EVREN's answers.", "Kendi yerel sınıflandırıcımız, EVREN'in cevaplarının yanında.")}
      how={t(
      "Our own local classifier, in shadow mode: it learns every week from the labels Cat-Egory already has and guesses next to every EVREN answer, without publishing anything. These numbers show how often it would have been right, to decide one day whether it may answer the easy pages alone.",
      "Kendi yerel sınıflandırıcımız, gölge modda: Cat-Egory'deki etiketlerden her hafta öğrenir ve her EVREN cevabının yanında tahmin yapar, ama hiçbir şey yayımlamaz. Bu sayılar ne sıklıkla haklı çıkacağını gösterir; bir gün kolay sayfaları tek başına cevaplayıp cevaplayamayacağına bunlara bakarak karar verilir.")}>
      <YasMama api={publicApiUrl()} />
    </AdminPage>);
}
