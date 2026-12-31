import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { CatCheck } from "@/components/CatScene";
import ScanLog from "@/components/ScanLog";
import WhoDecides from "@/components/WhoDecides";
import { api } from "@/lib/api";
import { categoryName, formatWhen, intl, type Locale } from "@/lib/i18n";
import { getT } from "@/lib/locale";
import type { Category, Stats } from "@/lib/types";

export const dynamic = "force-dynamic";

type Share = { n: number; correct: number; rejected: number; accuracy: number | null; low: number | null; high: number | null };
type Accuracy = {
  generated_at: string;
  published_ai: Share & { categories: (Share & { category: string })[]; min_per_category: number };
  hard_cases: Share;
  threats: { total: number; active: number; withdrawn: number; expired: number; withdrawn_share: number | null;
             median_hours_to_withdraw: number | null; withdrawals_timed: number;
             active_domains_by_source?: Record<string, number> };
  published_by_origin: Record<string, number>;
};

const pct = (locale: Locale, x: number | null) => x == null ? "–"
  : locale === "tr" ? `%${(x * 100).toFixed(1).replace(".", ",")}` : `${(x * 100).toFixed(1)}%`;
const RELIABLE = 30;

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/accuracy" }, title: t("Accuracy", "Doğruluk"),
           description: t("How right Cat-Egory's data is, checked by hand.", "Cat-Egory verisinin ne kadar doğru olduğu, elle yapılan denetimle ölçülmüş hâli.") };
}

export default async function AccuracyPage() {
  const { locale, t } = await getT();
  let data: Accuracy | null = null;
  let names: Record<string, string> = {};
  const stats = await api<Stats>("/api/v1/stats", 30).catch(() => null);
  try {
    const [a, c] = await Promise.all([api<Accuracy>("/api/v1/accuracy", 300), api<{ items: Category[] }>("/api/v1/categories", 3600)]);
    data = a;
    names = Object.fromEntries(c.items.map((x) => [x.id, categoryName(locale, x.id, x.name)]));
  } catch {
    data = null;
  }
  if (!data) return <div className="notice error">{t("The API is not reachable right now.", "API'ye şu an ulaşılamıyor.")}</div>;
  const p = data.published_ai;
  const interval = (s: Share) => s.low == null ? "" : t(`95% interval ${pct(locale, s.low)}–${pct(locale, s.high)}`,
                                                       `%95 aralık ${pct(locale, s.low)}–${pct(locale, s.high)}`);
  const th = data.threats;
  const flagSources: [string, string][] = [["cat-egory-review", "Ahmet"],
    ["octryx", t("Octryx (imitation proven on the page)", "Octryx (taklit sayfada kanıtlandı)")],
    ["cat-egory-detector", t("Page detector (rule-based, measured against Ahmet's decisions)", "Sayfa dedektörü (kural tabanlı, Ahmet'in kararlarıyla ölçülmüş)")]];
  const bySource = th.active_domains_by_source ?? {};
  const sourceMax = Math.max(1, ...Object.values(bySource));
  return (
    <div className="about">
      <div className="page-head">
        <div>
          <h1>{t("Accuracy", "Doğruluk")}</h1>
          <p className="lead">{t("How right is the data? Measured by the checks of Ahmet, the project's moderator, not by the model itself, and published with how much it can be trusted.",
                                 "Veri ne kadar doğru? Modelin kendisiyle değil, projenin moderatörü Ahmet'in denetimiyle ölçülür. Ne kadar güvenilebileceği de yazar.")}</p>
        </div>
        <CatCheck />
      </div>

      <section className="answer">
        <div>
          <h2>{t("How often is the AI right?", "Yapay zeka ne kadar doğru?")}</h2>
          {p.n === 0 ? <p className="muted">{t("No sample checked yet.", "Henüz denetlenmiş örnek yok.")}</p> : (<>
            <p className="big">{pct(locale, p.accuracy)}</p>
            <p>{t(`Ahmet checked ${p.n.toLocaleString("en-GB")} published answers picked at random and changed ${p.n - p.correct} of them.`,
                  `Rastgele seçilen ${p.n.toLocaleString("tr-TR")} yayımlanmış cevabı Ahmet denetledi, ${p.n - p.correct} tanesini değiştirdi.`)}</p>
            <p className="muted small">{t(`With a sample this size the true figure lies between ${pct(locale, p.low)} and ${pct(locale, p.high)} (95% interval).`,
                                          `Bu büyüklükte bir örnekle gerçek oran ${pct(locale, p.low)} ile ${pct(locale, p.high)} arasındadır (%95 aralık).`)}</p></>)}
        </div>
        <div>
          <h2>{t("Who decides?", "Kim karar veriyor?")}</h2>
          <WhoDecides origins={data.published_by_origin} pct={(v) => (locale === "tr" ? `%${Math.round(v * 100)}` : `${Math.round(v * 100)}%`)} t={t} />
        </div>
      </section>

      <h2>{t("Category by category", "Kategori kategori")}</h2>
      <div className="panel stack">
        <p className="muted">{t("Confident AI answers are published without asking Ahmet. The random checks among them show how many hold.",
                                "Yapay zekanın emin olduğu cevaplar Ahmet'e sorulmadan yayımlanır. Aralarından rastgele seçilenler, ne kadarının doğru olduğunu gösterir.")}</p>
        {p.n > 0 && (<>
          {p.n < RELIABLE && <div className="notice">{t(`The sample is still small (${p.n}).`, `Örnek henüz küçük (${p.n}).`)}</div>}
          {p.categories.length > 0 && (
            <table>
              <thead><tr><th>{t("Main category the AI gave", "Yapay zekanın verdiği ana kategori")}</th><th className="num">{t("Checked", "Denetlenen")}</th>
                <th className="num">{t("Kept", "Değişmeyen")}</th><th>{t("95% interval", "%95 aralık")}</th></tr></thead>
              <tbody>{p.categories.map((c) => (
                <tr key={c.category}><td><Link href={`/categories/${c.category}`}>{names[c.category] ?? c.category}</Link></td>
                  <td className="num">{c.n}</td><td className="num">{pct(locale, c.accuracy)}</td>
                  <td className="muted">{pct(locale, c.low)}–{pct(locale, c.high)}</td></tr>
              ))}</tbody>
            </table>
          )}
          <p className="muted" style={{ fontSize: 13 }}>{t(`Categories with fewer than ${p.min_per_category} checked answers are not listed.`,
                                                           `${p.min_per_category} denetimden az olan kategoriler listelenmez.`)}</p>
        </>)}
      </div>

      <h2>{t("When the AI is unsure", "Yapay zeka emin olmadığında")}</h2>
      <div className="panel stack">
        <p className="muted">{t("An unsure answer is published only when a second model gives the same one. When the two disagree, nothing is published until Ahmet has looked. This is how often the first model was right on the cases Ahmet decided. It is lower by design and is not the accuracy of the published data.",
                                "Emin olunmayan cevap ancak ikinci bir model de aynı şeyi söylerse yayımlanır. İkisi anlaşamazsa Ahmet bakana kadar hiçbir şey yayımlanmaz. Aşağıdaki oran, Ahmet'in karara bağladığı vakalarda ilk modelin ne sıklıkla haklı çıktığını gösterir. Doğal olarak daha düşüktür ve yayımlanan verinin doğruluğu değildir.")}</p>
        {data.hard_cases.n === 0 ? <div className="notice">{t("None decided yet.", "Henüz karara bağlanan yok.")}</div> : (
          <p><b>{pct(locale, data.hard_cases.accuracy)}</b> · {t(`${data.hard_cases.n} decided`, `${data.hard_cases.n} karar`)} · <span className="muted">{interval(data.hard_cases)}</span></p>
        )}
      </div>

      <h2>{t("Threat flags", "Tehdit işaretleri")}</h2>
      <div className="panel stack">
        <div className="tiles">
          <div className="panel tile"><div className="label">{t("Active flags", "Aktif işaret")}</div><div className="value">{th.active.toLocaleString(intl(locale))}</div>
            <div className="muted" style={{ fontSize: 13 }}>{t("each threat type counted", "her tehdit türü ayrı sayılır")}</div></div>
          <div className="panel tile"><div className="label">{t("Taken back", "Geri çekilen")}</div><div className="value">{th.withdrawn.toLocaleString(intl(locale))}</div>
            <div className="muted" style={{ fontSize: 13 }}>{t(`${pct(locale, th.withdrawn_share)} of all flags`, `tüm işaretlere oranı ${pct(locale, th.withdrawn_share)}`)}</div></div>
          <div className="panel tile"><div className="label">{t("Expired (site gone)", "Süresi dolan (site kapandı)")}</div><div className="value">{th.expired.toLocaleString(intl(locale))}</div></div>
          <div className="panel tile"><div className="label">{t("Median time to take back", "Geri çekme süresi (ortanca)")}</div>
            <div className="value">{th.median_hours_to_withdraw == null ? "–" : th.median_hours_to_withdraw < 48
              ? t(`${th.median_hours_to_withdraw.toFixed(0)} h`, `${th.median_hours_to_withdraw.toFixed(0)} sa`)
              : t(`${(th.median_hours_to_withdraw / 24).toFixed(0)} d`, `${(th.median_hours_to_withdraw / 24).toFixed(0)} gün`)}</div></div>
        </div>
        <p className="muted" style={{ fontSize: 13 }}>{t("A flag is taken back after a mistake or when the site was cleaned. This count cannot tell the two apart. Anyone can dispute a flag from the domain's page.",
                                                         "Bir işaret bir hatadan sonra ya da site temizlendiğinde geri çekilir. Bu sayı ikisini ayırt edemez. Herkes bir işarete alan adının sayfasından itiraz edebilir.")}</p>
        {th.active_domains_by_source && <>
          <h3>{t("Who confirmed the flagged domains", "İşaretli alan adlarını kim doğruladı")}</h3>
          {flagSources.map(([slug, label]) => (
            <div className="bar" key={slug}>
              <span>{label}</span>
              <div className="track"><div className="fill" style={{ width: `${((bySource[slug] ?? 0) / sourceMax) * 100}%` }} /></div>
              <span className="num">{(bySource[slug] ?? 0).toLocaleString(intl(locale))}</span>
            </div>
          ))}
          <p className="muted" style={{ fontSize: 13 }}>{t("Domains, each once per source. One domain can carry several threat types, so these add up to less than the active flags above. Only these sources put flags in the threat lists (security profile, RPZ). No AI model is among them: a model saying \"phishing\" only opens a review for Ahmet.",
                                                           "Alan adı sayısı, her kaynakta bir kez. Bir alan adında birden çok tehdit türü olabilir, bu yüzden toplam yukarıdaki aktif işaret sayısından küçüktür. Tehdit listelerine (güvenlik profili, RPZ) yalnızca bu kaynakların işaretleri girer. Aralarında yapay zeka modeli yoktur: bir modelin \"oltalama\" demesi yalnızca Ahmet için inceleme açar.")}</p>
        </>}
      </div>

      {stats && <ScanLog stats={stats} locale={locale} t={t} />}

      <p className="muted" style={{ fontSize: 13 }}>{t("Updated", "Güncelleme:")} {formatWhen(locale, data.generated_at)} (GMT+3)</p>
    </div>
  );
}
