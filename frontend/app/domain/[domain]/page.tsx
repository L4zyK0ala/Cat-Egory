import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { cache } from "react";
import { headers } from "next/headers";
import { api, ApiError, UNCACHED, publicApiUrl } from "@/lib/api";
import type { Category, DomainInfo, Feed, HistoryItem, Risk, Stats, UrlLookup } from "@/lib/types";
import SearchBox from "@/components/SearchBox";
import ReportForm from "@/components/ReportForm";
import { CatPlayground } from "@/components/CatScene";
import CostumedCat from "@/components/CostumedCat";
import { categoryDescription, categoryName, formatWhen, type Locale, type T } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import { siteUrl } from "@/lib/site";
import "./domain.css";

export const dynamic = "force-dynamic";

const RISK_IDS: Record<string, string> = {
  malware: "malware", phishing: "phishing", scam: "scam", fraud: "fraud", command_and_control: "command-and-control",
  malicious_downloads: "malicious-downloads", suspicious: "suspicious", lookalike_domain: "lookalike-domain",
};
const RISK_EN: Record<string, string> = {
  malware: "Malware", phishing: "Phishing", scam: "Scam", fraud: "Fraud", command_and_control: "Command & control",
  malicious_downloads: "Malicious downloads", suspicious: "Suspicious", lookalike_domain: "Look-alike domain",
};

/** Who stands behind a label, in words: the slug of a data source, or an origin when the source is unknown. */
function sourceLabel(t: T, source: string | null, origin?: string): string {
  const labels: Record<string, string> = {
    "cat-egory-review": t("Confirmed by Ahmet", "Ahmet onayladı"),
    "cat-egory-ai": t("AI estimate", "Yapay zeka tahmini"),
    "cat-egory-registry-rules": t("Registry rule", "Tahsis kuralı"),
    octryx: t("Proven on the page (Octryx)", "Sayfada kanıtlandı (Octryx)"),
    "cat-egory-detector": t("Proven on the page", "Sayfada kanıtlandı"),
  };
  if (source && labels[source]) return labels[source];
  if (origin === "community") return t("Community report", "Topluluk bildirimi");
  if (origin === "human") return labels["cat-egory-review"];
  return source ? t(`Threat feed: ${source}`, `Tehdit kaynağı: ${source}`) : "–";
}

/** "Ahmet onayladı · 15 Kas 2026": where a label came from and since when. A person's decision wears a tick. */
function Stamp({ t, locale, label, since, person }: { t: T; locale: Locale; label: string; since: string | null; person: boolean }) {
  return (
    <span className={`stamp ${person ? "person" : ""}`}>
      {person && <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m5 12 5 5 9-10" /></svg>}
      {label}{since && <span className="since">{formatWhen(locale, since, false)}</span>}
    </span>
  );
}

function flagged(locale: Locale, risk: Risk) {
  return Object.keys(RISK_EN).filter((k) => risk[k as keyof Risk] === true)
    .map((k) => [k, categoryName(locale, RISK_IDS[k], RISK_EN[k])] as const);
}

const DOWNLOADS = new Set(["malware", "malicious_downloads", "command_and_control"]);

/** First thing on the page when the site or the searched link is a confirmed threat: most visitors arrive with a
 *  link from an SMS or a mail and ask "is this safe?". What not to do, what to do if it already happened, where to
 *  report it. The listed name is never a link out (see tests/unit/test_frontend_links.py). */
function ThreatWarning({ t, locale, risks, link, sources }: {
  t: T; locale: Locale; risks: readonly (readonly [string, string])[]; link: boolean; sources: Risk["sources"];
}) {
  const labels = risks.map(([, label]) => label).join(", ");
  const files = risks.some(([k]) => DOWNLOADS.has(k));
  const kinds = new Set(risks.map(([k]) => RISK_IDS[k] ?? k));
  const backing = sources.filter((s) => kinds.has(s.type)).sort((a, b) => a.first_seen.localeCompare(b.first_seen));
  const who = [...new Set(backing.map((s) => sourceLabel(t, s.source)))].join(" · ");
  return (
    <div className="danger-card" role="alert">
      <svg className="guard-cat" viewBox="0 0 200 215" aria-hidden="true"><CostumedCat id="guard-cat" wear="soc" x={100} y={206} /></svg>
      <div>
        <strong>{link ? t("Do not open this link.", "Bu bağlantıyı açmayın.") : t("Do not visit this site.", "Bu siteye girmeyin.")}</strong>
        <p>{link ? t(`Confirmed as: ${labels}.`, `Onaylanan tehdit: ${labels}.`) : t(`This site is confirmed as: ${labels}.`, `Bu sitede onaylanan tehdit: ${labels}.`)}</p>
        <ul>
          <li>{t("Do not enter a password, card number, ID number or verification code there, and download nothing.",
                 "Orada şifre, kart numarası, kimlik numarası ya da doğrulama kodu girmeyin, bir şey indirmeyin.")}</li>
          <li>{t("If you already did, change that password everywhere you use it. If you gave card or bank details, call your bank now.",
                 "Girdiyseniz o şifreyi kullandığınız her yerde değiştirin. Kart ya da banka bilgisi verdiyseniz bankanızı hemen arayın.")}</li>
          {files && <li>{t("If you downloaded a file, do not open it, and scan the device with security software.",
                           "Bir dosya indirdiyseniz açmayın ve cihazı bir güvenlik yazılımıyla tarayın.")}</li>}
          <li>{t("Report it to the national cyber security centre (USOM) on ", "Ulusal siber güvenlik merkezine (USOM) bildirin: ")}
            <a href="https://siberguvenlik.gov.tr" target="_blank" rel="noopener noreferrer">siberguvenlik.gov.tr</a>{t(".", ", İhbar Formu.")}</li>
        </ul>
        {backing.length > 0 && <p className="who">{who} · {formatWhen(locale, backing[0].first_seen, false)}</p>}
      </div>
    </div>
  );
}

const PROFILES: [string, string, string][] = [["profile-security", "Security", "Güvenlik"], ["profile-dns", "DNS filter", "DNS filtresi"],
  ["profile-family", "Family", "Aile"], ["profile-business", "Business", "İş yeri"]];

type Event = { at: string; texts: string[]; flag?: boolean };
const STORY_SHOWN = 6;  // the rest folds away

function Story({ events, locale }: { events: Event[]; locale: Locale }) {
  return (
    <ol className="story">
      {events.map((e) => (
        <li key={e.at} className={e.flag ? "flag" : undefined}><time dateTime={e.at}>{formatWhen(locale, e.at)}</time>
          {e.texts.map((text) => <div key={text}>{text}</div>)}</li>))}
    </ol>
  );
}

/** The site's story, newest first: categories given and taken, threat flags, the first time we saw it. What happened within
 *  a minute is one entry, a replaced main category one change, and a side category taken and given again no change. */
function story(t: T, locale: Locale, info: DomainInfo, history: HistoryItem[], names: Record<string, string>): Event[] {
  const near = (a: string, b: string | null) => b !== null && Math.abs(Date.parse(a) - Date.parse(b)) < 60_000;
  const by = (h: HistoryItem) => originLabel(t, h.origin);
  const name = (h: HistoryItem) => names[h.category] ?? h.category;
  const events: { at: string; text: string; flag?: boolean; main?: boolean }[] = [];
  const again = (h: HistoryItem, gone: boolean) => !h.primary && history.some((o) => o !== h && !o.primary && o.category === h.category
    && (gone ? near(o.valid_from, h.valid_to) : near(h.valid_from, o.valid_to)));
  for (const h of history) {
    const before = h.primary ? history.find((o) => o !== h && o.primary && near(h.valid_from, o.valid_to) && o.valid_from < h.valid_from) : undefined;
    if (!again(h, false)) events.push({ at: h.valid_from, main: h.primary, text: before
      ? (before.category === h.category ? t(`${name(h)} confirmed again (${by(h)})`, `${name(h)} yeniden doğrulandı (${by(h)})`)
        : t(`Main category changed: ${name(before)} → ${name(h)} (${by(h)})`, `Ana kategori değişti: ${name(before)} → ${name(h)} (${by(h)})`))
      : h.primary ? t(`Main category: ${name(h)} (${by(h)})`, `Ana kategori: ${name(h)} (${by(h)})`)
        : t(`Also: ${name(h)} (${by(h)})`, `Yan kategori: ${name(h)} (${by(h)})`) });
    if (h.valid_to && !again(h, true) && !(h.primary && history.some((o) => o !== h && o.primary && near(o.valid_from, h.valid_to))))
      events.push({ at: h.valid_to, text: t(`Removed: ${name(h)}`, `Kaldırıldı: ${name(h)}`) });
  }
  const kinds = new Map<string, string[]>();
  for (const f of info.risk.sources) kinds.set(f.first_seen.slice(0, 16), [...(kinds.get(f.first_seen.slice(0, 16)) ?? []), f.type]);
  for (const [, types] of kinds) {
    const first = info.risk.sources.find((x) => x.type === types[0])!;
    const list = [...new Set(types)].map((k) => categoryName(locale, k, RISK_EN[k.replaceAll("-", "_")] ?? k)).join(", ");
    events.push({ at: first.first_seen, flag: true, text: t(`Flagged as a threat: ${list}`, `Tehdit olarak işaretlendi: ${list}`) });
  }
  events.push({ at: info.first_seen, text: t("Seen for the first time", "İlk kez görüldü") });
  const out: Event[] = [];
  for (const e of events.sort((a, b) => b.at.localeCompare(a.at))) {
    const last = out.at(-1);
    if (last && near(e.at, last.at)) {
      last.texts[e.main ? "unshift" : "push"](e.text);
      last.flag ||= e.flag;
    } else out.push({ at: e.at, texts: [e.text], flag: e.flag });
  }
  return out;
}

function originLabel(t: T, origin: string) {
  const labels: Record<string, string> = { human: "Ahmet", ai: t("AI", "yapay zeka"),
    community: t("community", "topluluk"), rule: t("rule", "kural"), source: t("source", "kaynak") };
  return labels[origin] ?? origin;
}

function statusLabel(t: T, status: string) {
  const labels: Record<string, string> = {
    verified: t("verified", "doğrulandı"), classified: t("classified", "sınıflandırıldı"),
    needs_review: t("needs review", "incelemede"), reanalyze: t("reanalyse", "yeniden incelenecek"),
    unclassified: t("unclassified", "sınıflandırılmadı"), unreachable: t("unreachable", "erişilemiyor"),
    disputed: t("disputed", "itiraz edildi"),
  };
  return labels[status] ?? status.replace("_", " ");
}

type Found = { info: DomainInfo | null; error: ApiError | null; viaParent: boolean };

/** The domain as the page shows it. Wrapped in React's cache: the page and its metadata (title, description for
 *  search engines) ask once per request, so the visitor is counted once and the API is called once. */
const findDomain = cache(async (name: string, visitor: string | null): Promise<Found> => {
  try {
    return { info: await api<DomainInfo>(`/api/v1/domain/${encodeURIComponent(name)}`, UNCACHED, { visitor }),
             error: null, viaParent: false };
  } catch (e) {
    const error = e instanceof ApiError ? e : new ApiError(0, "network", "API unreachable");
    if (error.status === 404) {
      // e.g. www.example.com is not stored but example.com is: show the registrable domain, and say so.
      try {
        const r = await api<{ match: string; result: DomainInfo }>(`/api/v1/url?url=${encodeURIComponent(`http://${name}/`)}`,
          UNCACHED, { secondary: true });
        if (r.match === "registrable_domain") return { info: r.result, error: null, viaParent: true };
      } catch {
        /* keep the 404 */
      }
    }
    return { info: null, error, viaParent: false };
  }
});

function decoded(domain: string): string {
  try {
    return decodeURIComponent(domain);
  } catch {
    return domain; // a broken %-escape: the API will refuse the name as it is
  }
}

/** What a search result shows: the domain, its main category and whether it is flagged. Only classified and
 *  verified domains may be indexed; unknown, pending and borrowed (www.x -> x) pages are not worth a search hit. */
export async function generateMetadata({ params }: { params: Promise<{ domain: string }> }): Promise<Metadata> {
  const name = decoded((await params).domain);
  const { locale, t } = await getT();
  const { info, viaParent } = await findDomain(name, (await headers()).get("cf-connecting-ip"));
  if (!info) return { title: name, robots: { index: false, follow: true } };
  const main = info.categories.find((c) => c.primary) ?? info.categories[0];
  const category = main ? categoryName(locale, main.id, main.name) : t("not categorised yet", "henüz kategorisi yok");
  const risks = flagged(locale, info.risk).map(([, label]) => label);
  const shown = info.display_domain;
  const title = risks.length
    ? t(`${shown}: ${risks.join(", ")} warning`, `${shown}: ${risks.join(", ")} uyarısı`)
    : t(`${shown}: ${category} — website category`, `${shown}: ${category} — site kategorisi`);
  const others = info.categories.filter((c) => c !== main).map((c) => categoryName(locale, c.id, c.name));
  const description = risks.length
    ? t(`${shown} is flagged in Cat-Egory as ${risks.join(", ")}. Main category: ${category}. Open data, free DNS lists.`,
        `${shown}, Cat-Egory'de ${risks.join(", ")} olarak işaretli. Ana kategori: ${category}. Açık veri, ücretsiz DNS listeleri.`)
    : t(`${shown} is categorised as ${category}${others.length ? ` (also ${others.join(", ")})` : ""}. `
        + "No security warning. Open, free website category data and DNS block lists.",
        `${shown} sitesinin kategorisi: ${category}${others.length ? ` (ayrıca ${others.join(", ")})` : ""}. `
        + "Güvenlik uyarısı yok. Açık ve ücretsiz site kategorisi verisi, DNS engelleme listeleri.");
  const indexable = !viaParent && (info.classification_status === "classified"
    || info.classification_status === "verified" || risks.length > 0);
  return {
    title: { absolute: `${title} · Cat-Egory` },
    description,
    alternates: { canonical: `/domain/${info.domain}` },
    robots: { index: indexable, follow: true },
    openGraph: { title, description, type: "website" },
  };
}

export default async function DomainPage({ params, searchParams }: {
  params: Promise<{ domain: string }>; searchParams: Promise<{ url?: string | string[] }>;
}) {
  const name = decoded((await params).domain);
  const { locale, t } = await getT();
  const link = (v => (Array.isArray(v) ? v[0] : v))((await searchParams).url)?.slice(0, 2000);
  // A full link was searched: also check that exact page (a phishing page can sit on an otherwise fine site).
  // Set by the Cloudflare tunnel only; absent when the site is opened on the home network.
  const visitor = (await headers()).get("cf-connecting-ip");
  const lookup = link
    ? await api<UrlLookup>(`/api/v1/url?url=${encodeURIComponent(link)}`, UNCACHED, { secondary: true }).catch(() => null)
    : null;
  const { info, error, viaParent } = await findDomain(name, visitor);
  if (!info) {
    return (
      <>
        <SearchBox initial={name} />
        <h1 className="domain-name">{name}</h1>
        <div className={`notice ${error?.status === 404 ? "" : "error"}`}>
          {error?.status === 404 ? <>{t("This domain is not in the database yet. Sites are not scanned on the spot: ",
                                      "Bu alan adı henüz veri tabanında yok. Siteler anında taranmaz: ")}
            <Link href={`/submit?domain=${encodeURIComponent(name)}`}>{t("suggest it", "önerebilirsiniz")}</Link>
            {t(", and a site several different visitors look up on the same day is queued for a scan the next day by itself.",
               ". Aynı gün birkaç farklı ziyaretçinin aradığı siteler de ertesi gün kendiliğinden tarama sırasına alınır.")}</>
            : error?.status === 422 ? `${t("Not a valid public domain", "Geçerli bir alan adı değil")}: ${error.message}`
            : t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}
        </div>
      </>
    );
  }
  const [history, taxonomy, stats, feeds] = await Promise.all([
    api<{ history: HistoryItem[] }>(`/api/v1/history/${encodeURIComponent(info.domain)}`, UNCACHED).catch(() => ({ history: [] })),
    api<{ items: Category[] }>("/api/v1/categories", 3600).catch(() => ({ items: [] as Category[] })),
    api<Stats>("/api/v1/stats", 30).catch(() => null),
    api<Feed[]>("/api/v1/feeds", 300).catch(() => [] as Feed[]),
  ]);
  const names = Object.fromEntries(taxonomy.items.map((c) => [c.id, categoryName(locale, c.id, c.name)]));
  const risks = flagged(locale, info.risk);
  const pick = (kind: Category["kind"]) => taxonomy.items
    .filter((c) => c.kind === kind && !c.is_group && !c.deprecated_in).map((c) => ({ id: c.id, name: categoryName(locale, c.id, c.name) }));
  const linkRisks = lookup ? flagged(locale, lookup.url_risk) : [];
  const main = info.categories.find((c) => c.primary);
  const mainSince = history.history.find((h) => h.primary && !h.valid_to && h.category === main?.id)?.valid_from ?? info.last_updated;
  // our own domain and its API: Kostüm and friends play round the page (an easter egg; the admin UI has no site URL)
  const site = (siteUrl()?.hostname ?? "cat-egory.org").replace(/^www\./, "");
  const home = info.domain === site || info.domain === `api.${site}`;
  const about = taxonomy.items.find((c) => c.id === main?.id);
  const others = info.categories.filter((c) => c !== main);
  const same = stats?.category_distribution.find((d) => d.category === main?.id)?.domains ?? 0;
  const profiles = PROFILES.filter(([id]) => feeds.some((f) => f.name === `${id}.txt`));
  const blocked = new Set(info.blocked_by ?? []);
  const pct = (v: number) => (locale === "tr" ? `%${Math.round(v * 100)}` : `${Math.round(v * 100)}%`);
  const danger = risks.length > 0 || linkRisks.length > 0;
  const events = story(t, locale, info, history.history, names);
  return (
    <div className="domain">
      {home && <CatPlayground />}
      <SearchBox initial={info.display_domain} />
      <div className="domain-head"><h1 className="domain-name">{info.display_domain}</h1>
        {info.classification_status !== "classified" && info.classification_status !== "verified" &&
          <span className={`badge ${info.classification_status}`}>{statusLabel(t, info.classification_status)}</span>}</div>
      {home && <p className="cat-name home-note">{t("Home sweet home.", "Burası bizim evimiz.")}</p>}
      {info.display_domain !== info.domain && <div className="mono muted">{info.domain}</div>}
      {danger &&
        <ThreatWarning t={t} locale={locale} risks={linkRisks.length ? linkRisks : risks} link={linkRisks.length > 0}
                       sources={linkRisks.length && lookup ? lookup.url_risk.sources : info.risk.sources} />}
      {info.phone_attack_trace_since && (
        <div className="notice phone-trace" role="note">
          <b>{t("We saw a trace of an attack on phones on this site's home page.", "Bu sitenin ana sayfasında telefonlara yönelik bir saldırının izini gördük.")}</b>{" "}
          {t(`Code was probably added without the owner's knowledge. We told them on ${formatWhen(locale, info.phone_attack_trace_since, false)}, and the trace is still there. Do not open the site on a phone that is not updated. The site is not on our block lists; this note goes away once the trace is gone.`,
             `Koda büyük olasılıkla sahibinin bilgisi dışında ekleme yapılmış. Kendilerine ${formatWhen(locale, info.phone_attack_trace_since, false)} tarihinde haber verdik, iz hâlâ duruyor. Güncel olmayan bir telefonla siteyi açmayın. Site engelleme listelerimizde değil. İz kalkınca bu uyarı da kalkar.`)}
        </div>)}
      {viaParent && <div className="notice">{t(`${name} is not listed itself; showing its registrable domain ${info.domain}.`,
                                             `${name} kendisi listede yok. Kayıtlı üst alan adı ${info.domain} gösteriliyor.`)}</div>}
      {lookup && (
        <div className={`notice ${linkRisks.length ? "error" : ""}`}>
          <div className="mono" style={{ overflowWrap: "anywhere" }}>{lookup.normalized_url}</div>
          {linkRisks.length ? <>{t("This exact link is confirmed as:", "Bu bağlantı şu olarak onaylandı:")}{" "}
            {linkRisks.map(([k, label]) => <span key={k} className="badge danger" style={{ marginRight: 6 }}>{label}</span>)}</>
            : t("No confirmed threat report for this exact link. The site's own result is below.",
                "Bu bağlantı için onaylanmış bir tehdit kaydı yok. Sitenin kendi sonucu aşağıda.")}
        </div>
      )}

      <div className="panel verdict">
        <section>
          <h2>{danger ? t("What does it look like?", "Kendini ne gibi gösteriyor?") : t("What kind of site?", "Ne tür bir site?")}</h2>
          {!main && others.length === 0 ? <p className="muted">{danger
            ? t("No category. A confirmed threat does not get the category of the site it imitates.", "Kategorisi yok. Onaylanmış bir tehdit, taklit ettiği sitenin kategorisini almaz.")
            : t("Not classified yet.", "Henüz sınıflandırılmadı.")}</p> : (<>
            {main && <p className="main-category"><Link href={`/categories/${main.id}`}>{categoryName(locale, main.id, main.name)}</Link></p>}
            {main && !danger && <Stamp t={t} locale={locale} since={mainSince}
                            label={sourceLabel(t, info.data_source, main.origin) + (main.confidence != null && main.origin === "ai" ? t(`, ${pct(main.confidence)} sure`, `, ${pct(main.confidence)} emin`) : "")}
                            person={info.data_source === "cat-egory-review" || main.origin === "human"} />}
            {main && danger ? <p className="muted">{t("The subject of its page, or the kind of site it copies. It does not mean that the site is real or safe.",
                                                    "Sayfanın konusu ya da taklit ettiği site türü. Sitenin gerçek ya da güvenli olduğu anlamına gelmez.")}</p>
              : about && <p className="muted">{categoryDescription(locale, about.id, about.description)}</p>}
            {others.length > 0 && <p>{t("Also: ", "Ayrıca: ")}{others.map((c, i) => <span key={c.id}>{i > 0 && ", "}<Link href={`/categories/${c.id}`}>{categoryName(locale, c.id, c.name)}</Link></span>)}</p>}
            {main && same > 0 && !danger && <p><Link href={`/categories/${main.id}`}>{t(`${same.toLocaleString("en-GB")} sites on the same shelf →`, `Aynı rafta ${same.toLocaleString("tr-TR")} site →`)}</Link></p>}
          </>)}
        </section>
        <section>
          <h2>{t("Which of our lists block it?", "Hangi listelerimiz engeller?")}</h2>
          <ul className="blocked-by">
            {profiles.map(([id, en, tr]) => (
              <li key={id}><Link href="/feeds">{t(en, tr)}</Link>
                {blocked.has(id) ? <b className="blocks">{t("Blocks it", "Engeller")}</b> : <span className="opens">{t("Opens", "Açılır")}</span>}</li>))}
          </ul>
          {risks.length === 0 && <p className="muted">{t("No confirmed threat on this domain. A threat flag takes Ahmet's confirmation or proof found on the page, an AI claim is not enough.",
                                                         "Bu alan adında onaylanmış bir tehdit yok. Tehdit işareti için Ahmet'in onayı ya da sayfada bulunan kanıt gerekir, yapay zekanın iddiası yetmez.")}</p>}
          {info.risk.reported_urls > 0 && (
            <p className="notice">
              {locale === "tr"
                ? `Bu sitede ${info.risk.reported_urls === 1 ? "bir sayfa" : `${info.risk.reported_urls} sayfa`} tehdit olarak onaylandı. Sitenin kendisi işaretli değil, bu genelde sitenin hacklendiği anlamına gelir. O sayfayı denetlemek için tam bağlantıyı arama kutusuna yapıştırın.`
                : `${info.risk.reported_urls === 1 ? "One page" : `${info.risk.reported_urls} pages`} on this site ${info.risk.reported_urls === 1 ? "is" : "are"} confirmed as a threat. The site itself is not flagged; this usually means it was hacked. Paste a full link into the search box to check that page.`}
            </p>
          )}
        </section>
      </div>

      <div className="domain-foot">
        <section>
          <h2>{t("History", "Geçmiş")}</h2>
          <Story events={events.slice(0, STORY_SHOWN)} locale={locale} />
          {events.length > STORY_SHOWN && (
            <details className="facts-list"><summary>{t(`${events.length - STORY_SHOWN} older entries`, `Daha eski ${events.length - STORY_SHOWN} kayıt`)}</summary>
              <Story events={events.slice(STORY_SHOWN)} locale={locale} /></details>)}
          <details className="facts-list">
            <summary>{t("Technical details", "Teknik ayrıntılar")}</summary>
            <table><tbody>
              <tr><th>{t("Registrable domain", "Kayıtlı alan adı")}</th><td className="mono">{info.registrable_domain}</td></tr>
              <tr><th>{t("Last scanned", "Son tarama")}</th><td>{formatWhen(locale, info.last_scanned)}</td></tr>
              <tr><th>{t("Last updated", "Son güncelleme")}</th><td>{formatWhen(locale, info.last_updated)}</td></tr>
              <tr><th>{t("Taxonomy", "Taksonomi")}</th><td>{info.taxonomy_version}</td></tr>
              <tr><th>{t("Licence", "Lisans")}</th><td>{info.license} · {info.attribution}</td></tr>
            </tbody></table>
          </details>
        </section>
        <section>
          <h2>{t("Is Something Wrong?", "Bir yanlışlık mı var?")}</h2>
          <ReportForm api={publicApiUrl()} domain={info.domain} current={info.categories.map((c) => c.id)}
                      categories={pick("content")} risks={pick("risk")}
                      currentRisks={[...new Set(info.risk.sources.map((s) => s.type))]} />
        </section>
      </div>
    </div>
  );
}
