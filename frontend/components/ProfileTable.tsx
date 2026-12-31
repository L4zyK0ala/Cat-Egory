import Link from "@/components/SiteLink";
import type { FeedList } from "./FeedBrowser";
import { intl, type Locale, type T } from "@/lib/i18n";

// What each ready-made profile blocks (feeds/builder.py FAMILY_CATEGORIES, BUSINESS_CATEGORIES, adtech_files).
const FAMILY = ["profile-family", "profile-business"];
const ROWS: { en: string; tr: string; in: string[] | "all" }[] = [
  { en: "Phishing, malware, scams", tr: "Oltalama, zararlı yazılım, dolandırıcılık", in: "all" },
  { en: "Ads and trackers", tr: "Reklam ve izleyiciler", in: ["profile-dns"] },
  { en: "Adult content, gambling", tr: "Yetişkin içerik, kumar", in: FAMILY },
  { en: "Drugs, violence, weapons, hate", tr: "Uyuşturucu, şiddet, silah, nefret", in: FAMILY },
  { en: "Proxies that get round the filter", tr: "Filtreyi aşan proxy siteleri", in: FAMILY },
  { en: "Pirated content", tr: "Korsan içerik", in: ["profile-business"] },
];

export default function ProfileTable({ profiles, locale, t }: { profiles: (FeedList & { fits: string })[]; locale: Locale; t: T }) {
  return (
    <div className="panel compare-wrap">
      <table className="compare">
        <thead><tr><th><span className="muted">{t("What it blocks", "Neyi engeller?")}</span></th>
          {profiles.map((p) => <th key={p.id} scope="col"><b>{p.name}</b><span>{p.records.toLocaleString(intl(locale))}</span><small>{p.fits}</small></th>)}</tr></thead>
        <tbody>
          {ROWS.map((r) => (
            <tr key={r.en}><th scope="row">{t(r.en, r.tr)}</th>
              {profiles.map((p) => {
                const yes = r.in === "all" || r.in.includes(p.id);
                return <td key={p.id}>{yes ? <span className="tick" role="img" aria-label={t("yes", "evet")}>✓</span>
                  : <span className="dash" role="img" aria-label={t("no", "hayır")}>–</span>}</td>;
              })}</tr>))}
          <tr className="get"><th scope="row">{t("Address, by format", "Biçimine göre adresi")}</th>
            {profiles.map((p) => <td key={p.id}><span className="fmt-chips">{p.formats.map((f) =>
              <a key={f.format} className="fmt" href={f.url} title={f.url}>{f.format.toUpperCase()}</a>)}</span></td>)}</tr>
        </tbody>
      </table>
      <p className="compare-foot">
        <Link className="button" href="/integrations">{t("Set one up", "Birini kurun")}</Link>
        <span className="muted">{t("Security and DNS filter are public domain (CC0). Family and Business are CC BY 4.0: credit “Cat-egory contributors”.",
                                 "Güvenlik ve DNS filtresi kamu malıdır (CC0). Aile ve İş yeri CC BY 4.0: “Cat-egory contributors” diye kaynak gösterin.")}</span>
      </p>
    </div>
  );
}
