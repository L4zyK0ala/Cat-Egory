import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { api, ApiError, publicApiUrl, UNCACHED } from "@/lib/api";
import type { Category, Feed } from "@/lib/types";
import { Stack } from "@/components/HomeScenes";
import { categoryDescription, categoryName } from "@/lib/i18n";
import { getT } from "@/lib/locale";

export const dynamic = "force-dynamic";

/** Must match feeds/builder.py FAMILY_CATEGORIES and BUSINESS_CATEGORIES. */
const FAMILY = new Set(["adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons", "hate-and-discrimination", "proxy-services"]);

type Page = { category: string; items: { domain: string; primary?: boolean }[]; next_cursor: number | null };

export async function generateMetadata({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ cursor?: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const { locale, t } = await getT();
  const all = await api<{ items: Category[] }>("/api/v1/categories", 3600).catch(() => ({ items: [] as Category[] }));
  const category = all.items.find((c) => c.id === id);
  if (!category) return { robots: { index: false, follow: true } };
  const name = categoryName(locale, category.id, category.name);
  return {
    title: t(`${name} websites — list and DNS block list`, `${name} siteleri — liste ve DNS engelleme listesi`),
    description: categoryDescription(locale, category.id, category.description),
    alternates: { canonical: `/categories/${category.id}` },
    // later pages of the same list are for browsing, not for search results
    robots: { index: !(await searchParams).cursor, follow: true },
  };
}

export default async function CategoryPage({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ cursor?: string }>;
}) {
  const { id } = await params;
  const { locale, t } = await getT();
  const { cursor } = await searchParams;
  let category: Category | null = null;
  let page: Page | null = null;
  try {
    // The category comes from the (cached) list, so an id nobody defined never becomes a request or a cache entry.
    const all = await api<{ items: Category[] }>("/api/v1/categories", 3600);
    category = all.items.find((c) => c.id === id) ?? null;
    if (!category) return <div className="notice">{t("Unknown category.", "Bilinmeyen kategori.")}</div>;
    const qs = new URLSearchParams({ limit: "100", ...(cursor && /^\d+$/.test(cursor) ? { cursor } : {}) });
    page = await api<Page>(`/api/v1/categories/${encodeURIComponent(category.id)}/domains?${qs}`, UNCACHED);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return <div className="notice">{t("Unknown category.", "Bilinmeyen kategori.")}</div>;
    return <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>;
  }
  const base = publicApiUrl();
  const feeds = await api<Feed[]>("/api/v1/feeds", 300).catch(() => [] as Feed[]);
  const formats = ["txt", "hosts", "adblock", "rpz"].filter((ext) => feeds.some((f) => f.name === `${category.id}.${ext}`));
  const sites = feeds.find((f) => f.name === `${category.id}.txt`)?.records;
  const risk = category.kind === "risk";
  const blocked = risk ? t("All four ready-made lists block these sites.", "Dört hazır listemiz de bu siteleri engeller.")
    : FAMILY.has(category.id) ? t("The Family and Business lists block these sites.", "Aile ve İş yeri listelerimiz bu siteleri engeller.")
    : category.id === "piracy" ? t("The Business list blocks these sites.", "İş yeri listemiz bu siteleri engeller.")
    : t("None of the ready-made lists blocks these sites. Use the category's own list if you need to.", "Hazır listelerimizin hiçbiri bu siteleri engellemez. Gerekirse kategorinin kendi listesini kullanın.");
  return (
    <div className="category">
      <p><Link href="/categories">← {t("All categories", "Bütün kategoriler")}</Link></p>
      <div className="category-head">
        <Stack id={category.id} sites={sites ?? 0} color={risk ? "#C8352B" : undefined} seed={category.code * 7 + 1} />
        <div><h1>{categoryName(locale, category.id, category.name)}</h1>
          <p className="lead">{categoryDescription(locale, category.id, category.description)}</p></div>
      </div>
      {risk && <div className="notice error" role="note">
        {t("These addresses are dangerous: do not visit them. They are listed so that firewalls and DNS filters can block them.",
           "Bu adresler tehlikelidir, ziyaret etmeyin. Güvenlik duvarları ve DNS filtreleri engelleyebilsin diye listeleniyor.")}
      </div>}
      <div className="panel category-list">
        <p>{sites !== undefined && <b>{t(`${sites.toLocaleString("en-GB")} sites`, `${sites.toLocaleString("tr-TR")} site`)}</b>} <span className="muted">{blocked}</span></p>
        <p className="fmt-chips">{formats.map((ext) => <a key={ext} className="fmt" href={`${base}/api/v1/feeds/${category.id}.${ext}`}>{ext.toUpperCase()}</a>)}
          <Link href="/feeds">{t("Compare the lists →", "Listeleri karşılaştırın →")}</Link></p>
      </div>
      {page.items.length === 0 ? <p className="muted">{t("No published sites in this category yet.", "Bu kategoride henüz yayımlanmış site yok.")}</p> : (<>
        <h2>{cursor ? t("More sites", "Diğer siteler") : t("The sites", "Siteler")}</h2>
        <ul className="site-columns">{page.items.map((d) => (
          <li key={d.domain}><Link href={`/domain/${d.domain}`}>{d.domain}</Link>{d.primary === false && <small className="muted"> {t("side category", "yan kategori")}</small>}</li>))}</ul></>)}
      {page.next_cursor !== null && <p><Link className="button secondary" href={`/categories/${id}?cursor=${page.next_cursor}`}>{t("Next 100 →", "Sonraki 100 →")}</Link></p>}
    </div>
  );
}
