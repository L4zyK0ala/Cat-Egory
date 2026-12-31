import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import CopyText from "@/components/CopyText";
import { api, publicApiUrl, UNCACHED } from "@/lib/api";
import { categoryName, formatWhen } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Category } from "@/lib/types";

export const dynamic = "force-dynamic";

type Change = { at: string; domain: string; kind: "category" | "threat_added" | "threat_removed";
                old: string | null; new: string | null; reason: "withdrawn" | "expired" | null };
type Changes = { since: string; until: string; more: boolean; items: Change[] };

const DAYS = 7;
const SHOWN = 60;

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/changes" }, title: t("Changes", "Değişiklikler"),
           description: t("Which sites changed category or threat status recently.", "Hangi sitelerin kategorisi ya da tehdit durumu yakın zamanda değişti.") };
}

export default async function ChangesPage() {
  const { locale, t } = await getT();
  const since = new Date(Date.now() - DAYS * 86400_000).toISOString();
  let data: Changes | null = null;
  let names: Record<string, string> = {};
  try {
    const [c, cats] = await Promise.all([api<Changes>(`/api/v1/changes?since=${encodeURIComponent(since)}&limit=${SHOWN}&newest=true`, UNCACHED),  // "since" differs on every request
                                         api<{ items: Category[] }>("/api/v1/categories", 3600)]);
    data = c;
    names = Object.fromEntries(cats.items.map((x) => [x.id, categoryName(locale, x.id, x.name)]));
  } catch {
    data = null;
  }
  const base = publicApiUrl();
  const name = (id: string | null) => (id == null ? "" : names[id] ?? categoryName(locale, id, id));
  // The latest changes, newest first. (Reversing the oldest-first feed showed only the oldest 1,000 of a busy week.)
  const items = data?.items ?? [];

  // a site that got a category and two flags at once is one row
  const sites: { at: string; domain: string; changes: Change[] }[] = [];
  for (const c of items.slice(0, SHOWN)) {
    const row = sites.find((x) => x.domain === c.domain && Date.parse(x.at) - Date.parse(c.at) < 3600_000);
    if (row) row.changes.push(c); else sites.push({ at: c.at, domain: c.domain, changes: [c] });
  }

  const event = (c: Change) => {
    if (c.kind === "category") {
      return c.old == null ? <><span className="badge ok">{t("New", "Yeni")}</span> {name(c.new)}</>
        : <><span className="badge">{t("Category", "Kategori")}</span> {name(c.old)} → {name(c.new)}</>;
    }
    if (c.kind === "threat_added") return <><span className="badge danger">{t("Threat", "Tehdit")}</span> {name(c.new)}</>;
    return <><span className="badge ok">{t("Cleared", "Kaldırıldı")}</span> {name(c.new)} · {c.reason === "expired"
      ? t("no longer seen", "artık görülmüyor") : t("withdrawn after review", "inceleme sonrası geri alındı")}</>;
  };

  return (
    <div className="about">
      <h1>{t("What changed lately?", "Son zamanda ne değişti?")}</h1>
      <p className="lead">{t(`The newest ${SHOWN} changes of the last ${DAYS} days: new categories, corrected ones and threat flags.`,
                             `Son ${DAYS} günün en yeni ${SHOWN} değişikliği: yeni kategoriler, düzeltilenler ve tehdit işaretleri.`)}</p>

      <div className="panel stack">
        {!data ? <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>
          : items.length === 0 ? <div className="notice">{t("Nothing changed in the last 7 days.", "Son 7 günde değişiklik yok.")}</div> : (<>
            <table>
              <thead><tr><th>{t("When", "Zaman")}</th><th>{t("Site", "Site")}</th><th>{t("Change", "Değişiklik")}</th></tr></thead>
              <tbody>{sites.map((s) => (
                <tr key={`${s.at}-${s.domain}`}>
                  <td className="muted when">{formatWhen(locale, s.at)}</td>
                  <td className="mono"><Link href={`/domain/${s.domain}`}>{s.domain}</Link></td>
                  <td>{s.changes.map((c, i) => <div key={i}>{event(c)}</div>)}</td>
                </tr>))}
              </tbody>
            </table>
            {(items.length > SHOWN || data.more) && <p className="muted">{t("More changes are available through the API below.", "Daha fazla değişiklik aşağıdaki API ile alınabilir.")}</p>}
          </>)}
      </div>

      <h2>{t("Follow them with a program", "Bir programla izleyin")}</h2>
      <div className="panel stack">
        <p>{t("Ask for the changes since your last check, oldest first. Keep the until value of the answer and send it as since next time; while more is true, ask again straight away. Up to 30 days back.",
              "Son kontrolünüzden bu yana olan değişiklikleri eskiden yeniye isteyin. Cevaptaki until değerini saklayıp bir sonraki seferde since olarak gönderin. More true olduğu sürece hemen tekrar isteyin. En fazla 30 gün geriye gidilebilir.")}</p>
        <CopyText value={`${base}/api/v1/changes?since=2026-11-01T00:00:00Z`} />
        <p>{t("A list filter can apply only what changed since the version it already has: lines starting with + were added, lines starting with - were removed.",
              "Bir liste filtresi, elindeki sürümden bu yana yalnız değişeni uygulayabilir: + ile başlayan satırlar eklendi, - ile başlayanlar çıkarıldı.")}</p>
        <CopyText value={`${base}/api/v1/feeds/profile-security.txt/diff?from=2026.11.01.1`} />
        <p className="muted">{t("The version you have is in the X-Feed-Version header and at the top of every list. See ", "Elinizdeki sürüm X-Feed-Version başlığında ve her listenin başında yazar. Ayrıntılar: ")}
          <Link href="/setup/dev">API</Link> · <Link href="/feeds">{t("Feeds", "Listeler")}</Link></p>
      </div>
    </div>
  );
}
