import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { api } from "@/lib/api";
import type { Category, Feed } from "@/lib/types";
import CategoryShelves from "@/components/CategoryShelves";
import { Stack } from "@/components/HomeScenes";
import { CatNap } from "@/components/CatScene";
import { categoryDescription, categoryName } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/categories" }, title: t("Website categories", "Site kategorileri"),
           description: t("Every category in the open Cat-Egory taxonomy, with the sites in it and a DNS block list for each.", "Açık Cat-Egory kategori ağacındaki bütün kategoriler: içindeki siteler ve her biri için DNS engelleme listesi.") };
}

// the cap of the pages in a group; the most common categories keep the colour they have on the home page's shelf
const COLOR: Record<string, string> = {
  "group-business-technology": "#4F7387", "group-communication-social": "#D9A441", "group-entertainment": "#B98A5E", "group-education-information": "#5E7F4E",
  "group-shopping-lifestyle": "#D9A441", "group-restricted-content": "#33415C", "group-web-infrastructure": "#858C97", "group-security-threats": "#C8352B",
};

export default async function Categories() {
  const { locale, t } = await getT();
  const [data, feeds] = await Promise.all([
    api<{ taxonomy_version: string; items: Category[] }>("/api/v1/categories", 3600).catch(() => null),
    api<Feed[]>("/api/v1/feeds", 300).catch(() => [] as Feed[])]);
  if (!data) return <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>;
  const sites = new Map(feeds.filter((f) => f.name.endsWith(".txt")).map((f) => [f.name.slice(0, -4), f.records]));  // what each list holds
  const groups = data.items.filter((c) => c.is_group).map((g) => ({
    id: g.id, name: categoryName(locale, g.id, g.name), risk: g.kind === "risk",
    items: data.items.filter((c) => c.parent_id === g.id && !c.deprecated_in).map((c, i) => ({
      id: c.id, name: categoryName(locale, c.id, c.name), description: categoryDescription(locale, c.id, c.description), sites: sites.get(c.id) ?? 0,
      icon: <Stack id={c.id} sites={sites.get(c.id) ?? 0} color={COLOR[g.id]} seed={c.code * 7 + i + 1} /> })),
  }));
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t("What is on the shelf?", "Rafta ne var?")}</h1>
          <p className="lead">{t("Every site has one main category. The number beside a name says how many sites its list holds.",
                                 "Her sitenin tek bir ana kategorisi var. Adın yanındaki sayı, listesindeki site sayısı.")}</p>
        </div>
        <CatNap />
      </div>
      <CategoryShelves groups={groups} />
      <p className="muted small">{t(`Taxonomy ${data.taxonomy_version}. A slug such as “e-commerce” is the category's name in the API and in the lists.`,
                                    `Taksonomi ${data.taxonomy_version}. “e-commerce” gibi kısa adlar, kategorinin API'deki ve listelerdeki adıdır.`)}</p>
    </>
  );
}
