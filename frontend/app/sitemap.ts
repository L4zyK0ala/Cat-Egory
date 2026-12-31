import type { MetadataRoute } from "next";
import { api, UNCACHED } from "@/lib/api";
import { siteUrl } from "@/lib/site";
import type { Category } from "@/lib/types";

export const dynamic = "force-dynamic";

type Dump = { domains: { domain: string; status: string; last_updated: string | null }[] };
type ThreatDump = { threats: { domain: string; status: string; last_seen: string | null }[] };

const PAGES = ["", "/categories", "/radar", "/feeds", "/setup", "/setup/admin", "/setup/office", "/setup/soc", "/setup/isp", "/setup/dev", "/accuracy", "/lookup",
               "/changes", "/submit", "/about", "/privacy", "/contact"];
const CACHE_TTL_MS = 15 * 60 * 1000;
let cached: { at: number; entries: MetadataRoute.Sitemap } | null = null;

/** The public pages, every category, active confirmed threats and published domains (classified or verified).
 *  Kept in one short-lived in-process cache (15 min) instead of Next's disk cache (which caps entries at 2 MB)
 *  so repeated bot requests do not re-download and parse all.json inside the 512 MB container. A sitemap holds
 *  up to 50,000 addresses. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const site = siteUrl();
  if (!site) return [];
  if (cached && Date.now() - cached.at < CACHE_TTL_MS) return cached.entries;
  const at = (path: string) => new URL(path || "/", site).toString();
  const [dump, threats, taxonomy] = await Promise.all([
    // not a download: the demand count (Yönelim) must not count the sitemap
    api<Dump>("/api/v1/feeds/all.json", UNCACHED, { secondary: true }).catch(() => ({ domains: [] }) as Dump),
    api<ThreatDump>("/api/v1/feeds/threats.json", UNCACHED, { secondary: true }).catch(() => ({ threats: [] }) as ThreatDump),
    api<{ items: Category[] }>("/api/v1/categories", 3600).catch(() => ({ items: [] as Category[] })),
  ]);
  const base: MetadataRoute.Sitemap = [
    ...PAGES.map((p) => ({ url: at(p), changeFrequency: "daily" as const, priority: p === "" ? 1 : 0.8 })),
    ...taxonomy.items.filter((c) => !c.is_group && !c.deprecated_in)
      .map((c) => ({ url: at(`/categories/${c.id}`), changeFrequency: "daily" as const, priority: 0.7 })),
  ];
  const budget = Math.max(0, 50_000 - base.length);
  const seen = new Set<string>();
  const threatEntries: MetadataRoute.Sitemap = [];
  for (const t of threats.threats) {
    if (t.status !== "active" || seen.has(t.domain) || threatEntries.length >= budget) continue;
    seen.add(t.domain);
    threatEntries.push({
      url: at(`/domain/${t.domain}`),
      ...(t.last_seen ? { lastModified: new Date(t.last_seen) } : {}),
      changeFrequency: "daily" as const,
      priority: 0.7,
    });
  }
  const domains = dump.domains
    .filter((d) => (d.status === "classified" || d.status === "verified") && !seen.has(d.domain))
    .slice(0, Math.max(0, budget - threatEntries.length))
    .map((d) => ({ url: at(`/domain/${d.domain}`), ...(d.last_updated ? { lastModified: new Date(d.last_updated) } : {}),
                   changeFrequency: "monthly" as const, priority: d.status === "verified" ? 0.6 : 0.5 }));
  const entries = [...base, ...threatEntries, ...domains];
  cached = { at: Date.now(), entries };
  return entries;
}
