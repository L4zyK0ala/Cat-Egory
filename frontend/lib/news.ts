// "What's new" on the home page: at most three entries a visitor can use, newest first. Add one when a release brings
// something new for users (CONTRIBUTING.md, releases). Every line has to match what is live.
export type News = { date: string; en: [string, string]; tr: [string, string]; href: string; link: [string, string] };

export const NEWS: News[] = [
  { date: "2026-12-31", href: "/feeds/adtech", link: ["See the list", "Listeyi gör"],
    en: ["Türkiye ad and tracker lists", "Names that Turkish sites load. None of the sites we test may break without them."],
    tr: ["Türkiye reklam ve izleyici listeleri", "Türk sitelerinin yüklediği adlar. Engellenince denediğimiz hiçbir site bozulmamalı."] },
  { date: "2026-12-31", href: "/radar#mobile", link: ["Open the radar", "Radara git"],
    en: ["Attacks on phones", "The radar now covers attack code planted in ordinary websites."],
    tr: ["Telefonlara yönelik saldırılar", "Radar artık sıradan sitelere yerleştirilen saldırı kodlarını da gösteriyor."] },
  { date: "2026-12-09", href: "/integrations#browser", link: ["Get the extension", "Eklentiyi al"],
    en: ["Guard 0.3.2", "The extension speaks English too, and “back to safety” returns to the last safe page."],
    tr: ["Guard 0.3.2", "Eklenti İngilizce de konuşuyor. “Geri dön” düğmesi son güvenli sayfaya götürüyor."] },
];
