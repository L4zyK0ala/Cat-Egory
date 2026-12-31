import type { Metadata } from "next";
import { api, publicApiUrl } from "@/lib/api";
import type { Category } from "@/lib/types";
import SuggestForm from "@/components/SuggestForm";
import { CatSit } from "@/components/CatScene";
import { categoryName } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/submit" }, title: t("Suggest a site", "Site öner"),
           description: t("Suggest a website and, if you like, its category. We scan it and give it a category.",
                          "Bir web sitesini ve isterseniz kategorisini önerin. Siteyi tarar, kategorisini veririz.") };
}

export default async function Submit({ searchParams }: { searchParams: Promise<{ domain?: string }> }) {
  const { domain } = await searchParams;
  const { locale, t } = await getT();
  const taxonomy = await api<{ items: Category[] }>("/api/v1/categories?kind=content", 3600).catch(() => ({ items: [] as Category[] }));
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t("Suggest a Site", "Site öner")}</h1>
          <p className="muted">{t("Most suggestions join the scan queue on their own, within daily limits. Ahmet, who runs the project, looks at the rest and at every category you propose.",
                                  "Önerilerin çoğu günlük sınırlar içinde kendiliğinden tarama sırasına girer. Kalanına ve önerdiğiniz kategorilere projenin moderatörü Ahmet bakar.")}</p>
        </div>
        <CatSit />
      </div>
      <SuggestForm api={publicApiUrl()} initial={(domain ?? "").slice(0, 253)}
                   categories={taxonomy.items.filter((c) => !c.is_group).map((c) => ({ id: c.id, name: categoryName(locale, c.id, c.name) }))} />
    </>
  );
}
