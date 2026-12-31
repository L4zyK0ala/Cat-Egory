import Hint from "@/components/Hint";
import ScanChart, { lastDays } from "@/components/ScanChart";
import { formatDay, intl, type Locale, type T } from "@/lib/i18n";
import type { Stats } from "@/lib/types";

function Tile({ label, value, hint, locale }: { label: string; value: string | number; hint: string; locale: Locale }) {
  return (
    <div className="panel tile">
      <div className="label">{label} <Hint text={hint} /></div>
      <div className="value">{typeof value === "number" ? value.toLocaleString(intl(locale)) : value}</div>
    </div>
  );
}

/** How the work goes: known, scanned and waiting domains, and the scans of the last 14 days (the accuracy page). */
export default function ScanLog({ stats, locale, t }: { stats: Stats; locale: Locale; t: T }) {
  const n = (v: number) => v.toLocaleString(intl(locale));
  const rate = stats.ai_valid_answer_rate_30d;
  const days = lastDays(stats.daily_scans, stats.generated_at, stats.daily_categorized);
  const scanned = days.some((d) => d.succeeded + d.blocked + d.failed > 0);
  return (
    <>
      <h2>{t("The Work in Numbers", "Rakamlarla iş")}</h2>
      <div className="tiles">
        <Tile locale={locale} label={t("Total domains", "Toplam alan adı")} value={stats.total_domains}
              hint={t("Every domain Cat-Egory knows: added by hand, found in public top-site lists, caught by the certificate watch or suggested by the community. Most are waiting for their first scan.",
                      "Cat-Egory'nin bildiği tüm alan adları: elle eklenenler, popüler site listelerinden gelenler, sertifika izlemenin yakaladıkları ve topluluğun önerdikleri. Çoğu ilk taramasını bekliyor.")} />
        <Tile locale={locale} label={t("Categorized", "Kategorilendirilmiş")} value={stats.categorized_domains}
              hint={t("Domains with a published category: from the AI (at least 80% sure, 90% in sensitive categories such as gambling or adult content, or two models agree), a reviewer, the community or a registry rule such as .gov.tr.",
                      "Kategorisi yayımlanmış alan adları: yapay zekâdan (en az %80 emin, kumar ya da yetişkin içerik gibi hassas kategorilerde %90, ya da iki model aynı fikirde), bir inceleyiciden, topluluktan veya .gov.tr gibi bir tahsis kuralından.")} />
        <Tile locale={locale} label={t("Verified", "Doğrulanmış")} value={stats.verified_domains}
              hint={t("Categorized domains whose category a person confirmed: a reviewer, or an accepted community report.",
                      "Kategorisini bir kişinin onayladığı alan adları: bir inceleyici ya da kabul edilmiş bir topluluk bildirimi.")} />
        <Tile locale={locale} label={t("Threat candidates", "Tehdit adayları")} value={stats.pending_threat_candidates ?? 0}
              hint={t("Possible look-alikes of brands and popular sites, or pages the AI thinks are dangerous, waiting for a reviewer. Nothing is flagged until a person confirms it.",
                      "Markaları ve popüler siteleri taklit ediyor olabilecek ya da yapay zekânın tehlikeli bulduğu, inceleyici bekleyen sayfalar. Bir kişi onaylamadan hiçbiri işaretlenmez.")} />
        <Tile locale={locale} label={t("Scanned today", "Bugün taranan")} value={stats.domains_scanned_today}
              hint={t("Domains whose page was loaded and stored successfully today (Türkiye time; resets at midnight). Failed and refused scans are not counted.",
                      "Sayfası bugün başarıyla yüklenip kaydedilen alan adları (Türkiye saati, gece yarısı sıfırlanır). Başarısız ve reddedilen taramalar sayılmaz.")} />
        <Tile locale={locale} label={t("Pending reviews", "Bekleyen incelemeler")} value={stats.pending_reviews}
              hint={t("Category questions waiting for a reviewer: the AI was unsure or two models disagreed. Until then nothing new is published for these domains.",
                      "İnceleyici bekleyen kategori soruları: yapay zekâ emin değildi ya da iki model farklı düşündü. O zamana kadar bu alan adları için yeni bir şey yayımlanmaz.")} />
        <Tile locale={locale} label={t("Screenshots", "Ekran görüntüleri")} value={stats.total_screenshots}
              hint={t("Page screenshots kept so reviewers can see what the AI saw. Private: never published.",
                      "İnceleyicilerin yapay zekânın gördüğünü görebilmesi için saklanan ekran görüntüleri. Gizlidir, hiç yayımlanmaz.")} />
        <Tile locale={locale} label={t("AI valid answers (30d)", "Geçerli YZ cevabı (30 gün)")} value={rate == null ? "–" : locale === "tr" ? `%${(rate * 100).toFixed(1).replace(".", ",")}` : `${(rate * 100).toFixed(1)}%`}
              hint={t("Share of AI answers in the last 30 days that were complete and used real category names. This is not accuracy: whether a category is right is checked by reviewers.",
                      "Son 30 günde eksiksiz olan ve gerçek kategori adlarını kullanan yapay zekâ cevaplarının oranı. Bu doğruluk değildir: kategorinin doğru olup olmadığını inceleyiciler denetler.")} />
        <Tile locale={locale} label={t("AI predictions (30d)", "YZ tahmini (30 gün)")} value={stats.ai_predictions_30d}
              hint={t("AI answers in the last 30 days, second opinions included. One domain can have several (rescans, second model).",
                      "Son 30 gündeki yapay zekâ cevapları, ikinci görüşler dahil. Bir alan adının birden fazla cevabı olabilir (yeniden tarama, ikinci model).")} />
      </div>
      <h2>{t("Daily Scanning (Last 14 Days)", "Günlük tarama (son 14 gün)")} <Hint text={t("Finished scans per day, Türkiye time. Succeeded: the page was read. Blocked: robots.txt or our safety rules refused it. Failed: the site did not answer, or our scanner had a problem (retried within hours). Categorized (in the table): sites that got their first category that day.", "Türkiye saatine göre günlük biten taramalar. Başarılı: sayfa okundu. Engellendi: robots.txt ya da güvenlik kurallarımız izin vermedi. Başarısız: site yanıt vermedi veya tarayıcımızda bir sorun oldu (birkaç saat içinde yeniden denenir). Kategorilendirilen (tabloda): o gün ilk kez kategori alan siteler.")} /></h2>
      <div className="panel scan-panel">
        {!scanned ? <p className="muted">{t("No finished scans yet.", "Henüz biten tarama yok.")}</p> : (
          <>
            <ScanChart days={days} locale={locale} t={t} />
            <details>
              <summary>{t("Show the table", "Tabloyu göster")}</summary>
              <table>
                <thead><tr><th>{t("Day", "Gün")}</th><th className="num">{t("Succeeded", "Başarılı")}</th><th className="num">{t("Blocked", "Engellendi")}</th><th className="num">{t("Failed", "Başarısız")}</th><th className="num">{t("Categorized", "Kategorilendirilen")}</th></tr></thead>
                <tbody>
                  {[...days].reverse().map((d) => (
                    <tr key={d.day}><td>{formatDay(locale, d.day)}</td><td className="num">{n(d.succeeded)}</td>
                      <td className="num">{n(d.blocked)}</td><td className="num">{n(d.failed)}</td>
                      <td className="num">{n(d.categorized)}</td></tr>
                  ))}
                </tbody>
              </table>
            </details>
          </>
        )}
      </div>
    </>
  );
}
