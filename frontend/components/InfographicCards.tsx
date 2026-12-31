import type { ReactNode, Ref } from "react";
import { categoryName, intl, makeT, type Locale, type T } from "@/lib/i18n";
import CostumedCat from "./CostumedCat";

// The six pictures of the monthly infographic: 1080x1350 for LinkedIn and other feeds, one idea on each. They have
// colours of their own, not the page's theme. A card whose number is missing that month is left out (``ok``).
type Count = { key: string; count: number };
export type Data = {
  month: string; complete: boolean;
  totals: { published: number; new_published: number; verified: number; listed: number; tr_listed: number };
  categories: Count[]; tr_categories: Count[];
  threats: { own_domains: number; brands: Count[]; clones: number; clone_groups: number; largest_clone: number };
  ai: { sample_n: number; sample_kept: number; all_sample_n: number; all_sample_kept: number };
};
export type Cat = { id: string; name: string };
export type Ctx = { lang: Locale; t: T; n: (v: number) => string; pct: (part: number, whole: number) => string;
                    cat: (id: string) => string; month: string; site: string };

const W = 1080, H = 1350, PAD = 64, WIDE = W - 2 * PAD;
const K = "#2A1E1A", RED = "#C8352B", CREAM = "#FBF6EE", NAVY = "#222C46", GOLD = "#D9A441", TEAL = "#4F7387",
      GREEN = "#5E7F4E", MUTED = "#5C4A42", BEIGE = "#EBDCC5", PAPER = "#FBFAF7", INK = "#33415C";
// Fonts a browser has without loading anything: an SVG drawn into a canvas cannot use the page's web fonts. Georgia is
// left out on purpose, its old-style figures jump up and down in a large number.
const SERIF = "'Palatino Linotype', Palatino, P052, 'Book Antiqua', serif";
const SANS = "'Segoe UI', 'Liberation Sans', Arial, sans-serif";
const join = { strokeLinejoin: "round", strokeLinecap: "round" } as const;
const O = { fill: "none", stroke: K, strokeWidth: 5, ...join };
const D = { fill: "none", stroke: K, strokeWidth: 3, ...join };

export function monthName(month: string, lang: Locale) {
  const [y, m] = month.split("-").map(Number);
  const s = new Date(y, m - 1, 1).toLocaleDateString(intl(lang), { month: "long", year: "numeric" });
  return s.charAt(0).toLocaleUpperCase(intl(lang)) + s.slice(1);
}

export function makeCtx(lang: Locale, month: string, site: string, cats: Cat[]): Ctx {
  const t = makeT(lang);
  const names = Object.fromEntries(cats.map((x) => [x.id, x.name]));
  return {
    lang, t, month, site,
    n: (v) => v.toLocaleString(intl(lang)),
    pct: (part, whole) => {
      const v = percent(part, whole);
      return lang === "tr" ? `%${v}` : `${v}%`;
    },
    cat: (id) => (id === "other" ? t("Other", "Diğer") : categoryName(lang, id, names[id])),
  };
}

const percent = (part: number, whole: number) => (whole ? Math.round((part / whole) * 100) : 0);

/** "18'i", "3'ü", "40'ı": the Turkish ending a number takes in "her 100 siteden …". */
export function ofThem(v: number): string {
  const ones = ["", "i", "si", "ü", "ü", "i", "sı", "si", "i", "u"], tens = ["", "u", "si", "u", "ı", "si", "ı", "i", "i", "ı"];
  const end = v % 10 ? ones[v % 10] : v % 100 ? tens[(v % 100) / 10] : v ? "ü" : "ı";
  return `${v}’${end}`;
}

/** The same picture for the same month: numbers that look random and are not. */
function dice(seed: number) {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

/** A font size at which ``text`` fits ``max`` units (SVG text neither wraps nor shrinks). */
const fit = (text: string, size: number, max: number = WIDE, ratio = 0.53) => Math.min(size, Math.floor(max / (text.length * ratio)));

function Tx({ x = PAD, y, size, fill = K, sans = false, weight, anchor, children }: { x?: number; y: number; size: number; fill?: string;
  sans?: boolean; weight?: number; anchor?: "middle" | "end"; children: ReactNode }) {
  return <text x={x} y={y} fontSize={size} fill={fill} fontFamily={sans ? SANS : SERIF} fontWeight={weight ?? (sans ? 400 : 700)}
               textAnchor={anchor}>{children}</text>;
}

const Line = ({ y, text, fill, size = 78 }: { y: number; text: string; fill?: string; size?: number }) =>
  <Tx y={y} size={fit(text, size)} fill={fill}>{text}</Tx>;

function Icon({ x, y, size }: { x: number; y: number; size: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${size / 64})`}>
      <path d="M12 26 8 6l16 11M52 26l4-20-16 11" fill="#858C97" stroke={K} strokeWidth="3.5" strokeLinejoin="round" />
      <ellipse cx="32" cy="36" rx="23" ry="20" fill="#858C97" />
      <path d="M32 30c-1 4-2 7-6 9-5 3-8 5-9 12 9 6 21 6 30 0-1-7-4-9-9-12-4-2-5-5-6-9z" fill={PAPER} />
      <ellipse cx="32" cy="36" rx="23" ry="20" fill="none" stroke={K} strokeWidth="3.5" />
      <g fill="#B9C96B" stroke={K} strokeWidth="2.5"><circle cx="23" cy="33" r="6" /><circle cx="41" cy="33" r="6" /></g>
      <circle cx="23.8" cy="33.6" r="3" fill={K} /><circle cx="41.8" cy="33.6" r="3" fill={K} />
      <path d="M29.5 41h5l-2.5 3z" fill="#E8949A" />
    </g>
  );
}

type Body = (p: { d: Data; c: Ctx; id: string }) => ReactNode;

// ------------------------------------------------------------------------------------------------ 1: the shelf

function Shelf({ d, c, id }: { d: Data; c: Ctx; id: string }) {
  const { t, n } = c;
  const soft = "#F8D9CF";
  const labels = t("shops,news,education,software,health,games", "e-ticaret,haber,eğitim,yazılım,sağlık,oyun").split(",");
  const colors = [GOLD, TEAL, GREEN, RED, INK, "#B98A5E"];
  const roll = dice(7);
  return (<>
    <Tx y={236} size={34} fill={soft} sans weight={700}>{t("MONTHLY INTERNET REPORT", "AYLIK İNTERNET RAPORU")}</Tx>
    <Tx x={PAD - 4} y={356} size={124} fill={CREAM}>{n(d.totals.published)}</Tx>
    <Line y={448} size={72} fill={CREAM} text={t("websites on our shelves.", "site raflarımızda.")} />
    <Tx y={520} size={33} fill={soft} sans>{t(`${n(d.totals.new_published)} of them got their first published category this month.`,
      `${n(d.totals.new_published)} tanesinin kategorisi bu ay ilk kez yayımlandı.`)}</Tx>
    <path {...O} fill="#A9774C" d="M52 610h976v590H52z" /><path fill="#7D5535" d="M74 632h932v546H74z" />
    {[0, 1, 2].map((r) => <path key={r} {...O} fill="#C39263" d={`M62 ${780 + r * 182}h956v32H62z`} />)}
    {labels.map((label, i) => {
      const y = 640 + Math.floor(i / 2) * 182, right = i % 2 === 1, x0 = right ? 550 : 90;
      const pages: ReactNode[] = [];
      for (let x = x0; x < x0 + 400;) {
        const w = 62 + roll() * 24, h = 84 + roll() * 44;
        pages.push(
          <g key={x} transform={`translate(${x} ${y + 140 - h})`}>
            <rect {...D} fill={PAPER} width={w} height={h} rx="5" />
            <path {...D} fill={colors[i]} d={`M0 5a5 5 0 0 1 5-5h${w - 10}a5 5 0 0 1 5 5v13H0z`} />
            <path d={`M10 34h${w - 22}M10 50h${w - 34}`} stroke="#CFC3B2" strokeWidth="6" strokeLinecap="round" />
          </g>);
        x += w + 8;
      }
      return <g key={label}>{pages}
        <rect {...D} fill={PAPER} x={x0 + (right ? 6 : 130)} y={y + 148} width="150" height="30" rx="5" />
        <Tx x={x0 + (right ? 81 : 205)} y={y + 171} size={22} sans weight={600} anchor="middle">{label}</Tx></g>;
    })}
    <CostumedCat id={`${id}-cat`} wear="office" x={866} y={1214} size={1.95} />
  </>);
}

// ------------------------------------------------------------------------------------------------ 2: of 100 websites

const betting = (d: Data) => d.categories.find((x) => x.key === "illegal-gambling")?.count ?? 0;

function Hundred({ d, c }: { d: Data; c: Ctx }) {
  const { t, n } = c;
  const share = percent(betting(d), d.totals.listed);
  const roll = dice(4242);
  const marked = new Set(Array.from({ length: 100 }, (_, i) => [roll(), i]).sort((a, b) => a[0] - b[0]).slice(0, share).map((x) => x[1]));
  return (<>
    <Line y={236} text={t("Of every 100 websites,", "Her 100 siteden")} />
    <text x={PAD - 4} y={372} fontFamily={SERIF} fontWeight="700" fill={RED} fontSize="150">{t(String(share), ofThem(share))}
      <tspan dx="26" fontSize="78" fill={K}>{t(share === 1 ? "is illegal gambling." : "are illegal gambling.", "yasa dışı bahis.")}</tspan></text>
    <Tx y={434} size={30} fill={MUTED} sans>{t(`${n(betting(d))} betting sites have a published category.`,
      `Kategorisi yayında olan ${n(betting(d))} bahis sitesi var.`)}</Tx>
    {Array.from({ length: 100 }, (_, i) => {
      const on = marked.has(i);
      return (
        <g key={i} transform={`translate(${PAD + (i % 10) * 95.6} ${486 + Math.floor(i / 10) * 71})`}>
          <rect {...D} fill={on ? RED : PAPER} width="82" height="57" rx="6" /><path {...D} d="M0 14h82" />
          {on ? <g transform="translate(41 36)"><circle r="14" fill={CREAM} stroke={K} strokeWidth="3" />
                  <circle r="6" fill={GOLD} stroke={K} strokeWidth="2" /><path stroke={K} strokeWidth="3" d="M0-14v5M0 14V9M-14 0h5M14 0H9" /></g>
            : <path d="M12 28h46M12 42h30" stroke="#DCCDB8" strokeWidth="5" strokeLinecap="round" />}
        </g>);
    })}
  </>);
}

// ------------------------------------------------------------------------------------------------ 3: hooks

function Hooks({ d, c }: { d: Data; c: Ctx }) {
  const { t, n } = c;
  const brands = d.threats.brands.slice(0, 5);
  const top = brands[0].count, low = brands[brands.length - 1].count;
  const step = 975 / 5, left = W / 2 - ((brands.length - 1) * step) / 2;
  const wave = Array.from({ length: 11 }, () => " 90 0").join("");
  return (<>
    <path fill="#BFD0CD" d={`M0 560q45-22 90 0t90 0${wave}V${H}H0z`} />
    <path {...D} strokeWidth="4" d={`M0 560q45-22 90 0t90 0${wave}`} />
    {brands.map((b, i) => {
      const x = left + i * step, y = 640 + (top === low ? 0.5 : (b.count - low) / (top - low)) * 316;
      const word = t(b.count === 1 ? "fake" : "fakes", "taklit");
      const hook = "M0 14v150a30 30 0 0 1-60 0v-16l16 16";
      return (
        <g key={b.key}>
          <path d={`M${x} 440V${y}`} stroke={K} strokeWidth="4" />
          <g transform={`translate(${x} ${y})`}>
            <circle {...D} cy="4" r="9" fill={GOLD} />
            <path {...O} strokeWidth="13" d={hook} /><path {...O} stroke="#AEB6C2" d={hook} />
            <g transform={`rotate(${[-3, 2, -2, 3, -2][i]})`}>
              <rect {...O} fill={PAPER} x="-84" y="34" width="168" height="94" rx="10" />
              <path {...O} fill={[GREEN, TEAL, RED, INK, GOLD][i]} d="M-84 44a10 10 0 0 1 10-10H74a10 10 0 0 1 10 10v10H-84z" />
              <Tx x={0} y={86} size={fit(b.key, 29, 152, 0.6)} anchor="middle">{b.key}</Tx>
              <Tx x={0} y={115} size={25} fill={MUTED} sans anchor="middle">{`${n(b.count)} ${word}`}</Tx>
            </g>
          </g>
        </g>);
    })}
    <Tx x={PAD - 4} y={262} size={150} fill={RED}>{n(d.threats.own_domains)}</Tx>
    <Line y={346} size={70} text={t("new threat sites.", "yeni tehdit sitesi.")} />
    <Tx y={408} size={32} fill={MUTED} sans>{t("The names on the bait, most used first:", "Oltaya en çok bu markaların adını taktılar:")}</Tx>
  </>);
}

// ------------------------------------------------------------------------------------------------ 4: one page, many names

const MOST_DRAWN = 40;

function Clones({ d, c, id }: { d: Data; c: Ctx; id: string }) {
  const { t, n } = c;
  const total = d.threats.largest_clone, drawn = Math.min(total, MOST_DRAWN);
  const area = 690;  // from y 470 to the footnote
  const best = Array.from({ length: 10 }, (_, i) => i + 1)
    .map((cols) => ({ cols, cell: Math.min(WIDE / cols, area / Math.ceil(drawn / cols) / 0.86, 300) }))
    .sort((a, b) => b.cell - a.cell || a.cols - b.cols)[0];
  const s = best.cell / 100, rows = Math.ceil(drawn / best.cols);
  const left = PAD + (WIDE - best.cols * best.cell) / 2;
  const roll = dice(99);
  return (<>
    <text x={PAD - 4} y={262} fontFamily={SERIF} fontWeight="700" fontSize="150" fill="#F07A6F">{n(total)}
      <tspan dx="24" fontSize="70" fill={CREAM}>{t("threat sites,", "tehdit sitesi,")}</tspan></text>
    <Line y={346} size={70} fill={CREAM} text={t("one page.", "tek sayfa.")} />
    <Tx y={406} size={31} fill="#CBD2E4" sans>{t("Different names, word for word the same text.", "Adresleri farklı, yazdıkları kelimesi kelimesine aynı.")}</Tx>
    <path stroke="#6F7FA6" strokeWidth="3" strokeDasharray="4 12" strokeLinecap="round" fill="none" d={
      Array.from({ length: rows }, (_, r) => {
        const y = 470 + (r + 0.43) * best.cell * 0.86, inRow = Math.min(best.cols, drawn - r * best.cols);
        return `M${left + best.cell / 2} ${y}H${left + (inRow - 0.5) * best.cell}${r + 1 < rows ? `M${left + best.cell / 2} ${y}V${y + best.cell * 0.86}` : ""}`;
      }).join("")} />
    {Array.from({ length: drawn }, (_, i) => {
      const w = 24 + roll() * 34, color = [GOLD, "#9FB4B0", "#E8949A", "#B9C96B", "#CBD2E4"][Math.floor(roll() * 5)];
      return (
        <g key={i} transform={`translate(${left + (i % best.cols) * best.cell} ${470 + Math.floor(i / best.cols) * best.cell * 0.86}) scale(${s})`}>
          <rect {...D} strokeWidth="2.4" fill={PAPER} x="6" y="4" width="88" height="70" rx="6" />
          <path {...D} strokeWidth="2.4" fill={RED} d="M6 10a6 6 0 0 1 6-6h76a6 6 0 0 1 6 6v12H6z" />
          <rect x="12" y="8.5" width="66" height="9" rx="4.5" fill={PAPER} /><rect x="14.5" y="11" width={w} height="4" rx="2" fill={color} />
          <circle cx="86" cy="13" r="2.4" fill={PAPER} />
          <circle cx="50" cy="32" r="5" fill="#9AA2AD" />
          <rect x="24" y="41" width="52" height="7" rx="2" fill="#E3D8C6" /><rect x="24" y="51" width="52" height="7" rx="2" fill="#E3D8C6" />
          <rect x="34" y="62" width="32" height="7" rx="3.5" fill={RED} />
        </g>);
    })}
    <CostumedCat id={`${id}-cat`} wear="soc" x={922} y={1206} size={1.35} flip />
  </>);
}

// ------------------------------------------------------------------------------------------------ 5: the .tr street

const street = (d: Data) => d.tr_categories.filter((x) => x.key !== "other").slice(0, 5);

function Street({ d, c, id }: { d: Data; c: Ctx; id: string }) {
  const { t } = c;
  const cats = street(d);
  const ten = Math.round((cats[0].count / d.totals.tr_listed) * 10);
  const first = c.cat(cats[0].key).toLocaleLowerCase(intl(c.lang));
  const widths = [196, 178, 160, 146, 134], colors = [RED, TEAL, "#8A7363", GREEN, GOLD];
  const roll = dice(31);
  return (<>
    <circle cx="900" cy="400" r="62" fill="#F3C65C" stroke={K} strokeWidth="5" />
    <Line y={236} text={t("On Türkiye’s .tr street,", "Türkiye’nin .tr")} />
    <Line y={322} text={t(`${ten} in every 10 sites`, "sokağında 10 siteden")} />
    <Tx y={408} size={fit(`${ten} ${first}...`, 78, 740)} fill={RED}>{t(`${ten === 1 ? "is" : "are"} ${first}.`, `${ofThem(ten)} ${first}.`)}</Tx>
    {cats.map((cat, i) => {
      const w = widths[i], x = 40 + widths.slice(0, i).reduce((a, b) => a + b + 16, 0);
      const h = (cat.count / cats[0].count) * 560 + 34, y = 1120 - h, awning = (w - 28) / 4;
      const panes: ReactNode[] = [];
      for (let py = y + 34; py < 1024; py += 52) for (let px = x + 20; px < x + w - 34; px += 42)
        panes.push(<rect key={`${px}-${py}`} {...D} strokeWidth="2.5" fill={roll() > 0.35 ? "#F6EFCF" : "#9FB4B0"} x={px} y={py} width="24" height="30" rx="2" />);
      const name = c.cat(cat.key);
      return (
        <g key={cat.key}>
          <rect {...O} fill={colors[i]} x={x} y={y} width={w} height={h} />{panes}
          {h > 110 && <><path {...D} fill={PAPER} d={`M${x + w / 2 - 22} 1120v-52h44v52z`} />
            {[0, 1, 2, 3].map((q) => <path key={q} {...D} fill={q % 2 ? RED : PAPER}
              d={`M${x + 14 + q * awning} 1040h${awning}v20q-${awning / 2} 14-${awning} 0z`} />)}</>}
          <Tx x={x + w / 2} y={y - 46} size={44} anchor="middle">{c.pct(cat.count, d.totals.tr_listed)}</Tx>
          <Tx x={x + w / 2} y={y - 16} size={fit(name, 24, w + 6, 0.56)} fill={MUTED} sans weight={600} anchor="middle">{name}</Tx>
        </g>);
    })}
    <path fill="#B9AB97" d="M0 1120h1080v70H0z" /><path stroke={K} strokeWidth="5" d="M0 1120h1080" />
    <path stroke={PAPER} strokeWidth="6" strokeDasharray="46 34" d="M10 1156h1070" />
    <CostumedCat id={`${id}-cat`} wear="home" x={962} y={1180} size={1.12} />
  </>);
}

// ------------------------------------------------------------------------------------------------ 6: who decides, what for

function HowItWorks({ d, c, id }: { d: Data; c: Ctx; id: string }) {
  const { t, pct } = c;
  const { verified, published } = d.totals;
  const share = verified / Math.max(1, published), cut = WIDE * Math.min(0.9, Math.max(0.1, share));  // room for the figure
  const uses: [string, string][] = [
    [t("In the browser", "Tarayıcıda"), t("extension for Chrome, Firefox, Edge", "Chrome, Firefox, Edge eklentisi")],
    [t("At home", "Evde"), "Pi-hole, AdGuard Home, OpenWrt"],
    [t("At work", "İş yerinde"), t("firewalls and DNS servers", "güvenlik duvarı ve DNS sunucusu")]];
  return (<>
    <Line y={236} text={t("AI suggests,", "Yapay zekâ önerir,")} />
    <Line y={322} fill={RED} text={t("people have the last word.", "son söz insanın.")} />
    <g transform={`translate(${PAD} 400)`}>
      <rect {...O} fill={BEIGE} width={WIDE} height="112" rx="14" />
      <path {...O} fill={RED} d={`M14 0H${cut}V112H14a14 14 0 0 1-14-14V14A14 14 0 0 1 14 0z`} />
      <Tx x={cut / 2} y={73} size={50} fill={CREAM} anchor="middle">{pct(verified, published)}</Tx>
      <Tx x={(cut + WIDE) / 2} y={73} size={50} anchor="middle">{pct(100 - percent(verified, published), 100)}</Tx>
    </g>
    <Tx y={556} size={28} fill={MUTED} sans weight={600}>{t("checked by a person", "insan denetledi")}</Tx>
    <Tx x={W - PAD} y={556} size={28} fill={MUTED} sans weight={600} anchor="end">{t("published by AI and our rules", "yapay zekâ ve kurallarımız yayımladı")}</Tx>
    <g transform="translate(0 622)">
      <rect {...O} fill={GREEN} x={PAD} y="0" width={WIDE} height="520" rx="22" />
      <Tx x={112} y={92} size={60} fill={CREAM}>{t("The lists are free.", "Listeler ücretsiz.")}</Tx>
      {uses.map(([where, what], i) => (
        <g key={where} transform={`translate(112 ${142 + i * 112})`}>
          <circle {...D} cx="26" cy="34" r="26" fill={CREAM} />
          <path d="M14 35l9 9 16-19" fill="none" stroke={GREEN} strokeWidth="7" {...join} />
          <Tx x={74} y={30} size={38} fill={CREAM}>{where}</Tx><Tx x={74} y={66} size={27} fill="#E6EBD9" sans>{what}</Tx>
        </g>))}
    </g>
    <CostumedCat id={`${id}-cat`} wear="admin" x={850} y={1152} size={1.95} />
  </>);
}

// ------------------------------------------------------------------------------------------------ the set

type Slide = { id: string; en: string; tr: string; Body: Body; bg: string; light?: boolean; ok: (d: Data) => boolean;
               note: (d: Data, c: Ctx) => string[] };

const ALL: Slide[] = [
  { id: "shelf", en: "The month", tr: "Bu ay", Body: Shelf, bg: RED, light: true, ok: (d) => d.totals.published > 0, note: () => [] },
  { id: "betting", en: "Illegal gambling", tr: "Yasa dışı bahis", Body: Hundred, bg: CREAM, ok: (d) => betting(d) > 0,
    note: (d, c) => [c.t(`Of the ${c.n(d.totals.listed)} websites with a published category (confirmed threats left out).`,
                         `Kategorisi yayında olan ${c.n(d.totals.listed)} site içinde (onaylı tehditler hariç).`),
                     c.t("We search for the copies of betting sites on purpose: this is not their share of the whole internet.",
                         "Bahis sitelerinin kopyalarını özellikle arıyoruz; oran bütün internetin oranı değildir.")] },
  { id: "threats", en: "Threats", tr: "Tehditler", Body: Hooks, bg: "#F1E3CC", ok: (d) => d.threats.own_domains > 0 && d.threats.brands.length > 0,
    note: (_, c) => [c.t("Confirmed by a person, our page detector or Octryx.", "Bir insanın, sayfa dedektörümüzün ya da Octryx’in onayladığı siteler."),
                     c.t("The brands did nothing wrong: their names are misused.", "Markaların suçu yok: adları kötüye kullanılıyor.")] },
  { id: "clones", en: "Copies", tr: "Kopyalar", Body: Clones, bg: NAVY, light: true, ok: (d) => d.threats.largest_clone >= 5,
    note: (d, c) => [c.t(`${c.n(d.threats.clones)} of this month’s threat sites shared a page with another, in ${c.n(d.threats.clone_groups)} groups.`,
                         `Bu ayın tehdit sitelerinden ${c.n(d.threats.clones)} tanesi, ${c.n(d.threats.clone_groups)} grupta aynı sayfayı paylaşıyordu.`),
                     c.t("Only an identical text counts; standing on the same server does not.",
                         "Yalnız metni birebir aynı olanlar sayılır; aynı sunucuda durmak yetmez.")
                       + (d.threats.largest_clone > MOST_DRAWN ? c.t(` ${MOST_DRAWN} are drawn.`, ` Çizimde ${MOST_DRAWN} tanesi var.`) : "")] },
  { id: "tr", en: ".tr websites", tr: ".tr siteleri", Body: Street, bg: "#DDE6E1", ok: (d) => street(d).length >= 3,
    note: (d, c) => {
      const rest = c.pct(d.totals.tr_listed - street(d).reduce((a, x) => a + x.count, 0), d.totals.tr_listed);
      return [c.t(`${c.n(d.totals.tr_listed)} .tr websites with a published category (confirmed threats left out); ${rest} are in other ones.`,
                  `Kategorisi yayında olan ${c.n(d.totals.tr_listed)} .tr sitesi (onaylı tehditler hariç). Kalan ${rest} diğer kategorilerde.`)];
    } },
  { id: "how", en: "Who decides", tr: "Kim karar veriyor", Body: HowItWorks, bg: CREAM, ok: (d) => d.totals.verified > 0,
    note: (d, c) => [c.t(`People checked ${c.n(d.totals.verified)} of the categories. Open data: categories CC BY 4.0, threats CC0.`,
                         `Kategorilerin ${c.n(d.totals.verified)} tanesini insan denetledi. Açık veri: kategoriler CC BY 4.0, tehditler CC0.`)] },
];

export const slidesFor = (d: Data) => ALL.filter((s) => s.ok(d));

/** One card as a standalone SVG (also rendered outside the app to check the layout). */
export function Card({ ref, d, c, slide, page, pages }: { ref?: Ref<SVGSVGElement>; d: Data; c: Ctx; slide: Slide; page: number; pages: number }) {
  const { Body, bg, light, id } = slide;
  const ink = light ? CREAM : K, soft = light ? "#E9D9C6" : MUTED;
  const note = slide.note(d, c);
  const small = Math.min(23, ...note.map((l) => fit(l, 23, WIDE, 0.455)));
  return (
    <svg ref={ref} xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={c.t(slide.en, slide.tr)}>
      <rect width={W} height={H} fill={bg} />
      <Body d={d} c={c} id={`ig-${id}`} />
      <Icon x={PAD} y={52} size={60} />
      <Tx x={138} y={96} size={34} fill={ink}>Cat-Egory</Tx>
      <Tx x={W - PAD} y={95} size={28} fill={soft} sans anchor="end">{monthName(d.month, c.lang) + (d.complete ? "" : c.t(" (so far)", " (sürüyor)"))}</Tx>
      {note.map((l, i) => <Tx key={i} y={1268 - (note.length - 1 - i) * 31} size={small} fill={soft} sans>{l}</Tx>)}
      <Tx y={1316} size={27} fill={ink} sans weight={700}>{c.site}</Tx>
      {Array.from({ length: pages }, (_, i) => <circle key={i} cx={W - PAD - (pages - 1 - i) * 24} cy="1307" r={i + 1 === page ? 7 : 5} fill={ink}
                                                      opacity={i + 1 === page ? 1 : 0.35} />)}
    </svg>
  );
}

export const SIZE = { width: W, height: H };

export function postText(d: Data, c: Ctx): string {
  const { t, n, pct } = c;
  const top = street(d)[0], brand = d.threats.brands[0], bets = betting(d), th = d.threats;
  const monthly = d.ai.sample_n >= 20;
  const checked = monthly ? d.ai.sample_n : d.ai.all_sample_n, kept = monthly ? d.ai.sample_kept : d.ai.all_sample_kept;
  return [
    t(`The internet in ${monthName(d.month, c.lang)}, as Cat-Egory saw it 🐾`, `Cat-Egory'nin gözünden internet: ${monthName(d.month, c.lang)} 🐾`),
    "",
    t(`First, how it is made: AI suggests most categories. People checked ${pct(d.totals.verified, d.totals.published)} of the published ones; AI and our rules published the rest.`,
      `Önce nasıl yapıldığı: Kategorilerin çoğunu yapay zekâ önerir. Yayındakilerin insan denetiminden geçen payı ${pct(d.totals.verified, d.totals.published)}; kalanını yapay zekâ ve kurallarımız yayımladı.`)
      + (checked ? t(` Of ${n(checked)} published answers picked at random and checked by a person, ${pct(kept, checked)} stayed as they were.`,
                     ` Rastgele seçip insana denetlettiğimiz ${n(checked)} yayımlanmış cevapta değişmeden kalanların payı ${pct(kept, checked)}.`) : "")
      + t(" AI cannot put a site on the threat list: that takes a person or proof on the page.",
          " Tehdit listesine ise yapay zekâ site ekleyemez: bunun için bir insan ya da sayfada kanıt gerekir."),
    "",
    t(`• ${n(d.totals.published)} websites have a published category, ${n(d.totals.new_published)} of them for the first time this month.`,
      `• ${n(d.totals.published)} sitenin kategorisi yayında, ${n(d.totals.new_published)} tanesi bu ay ilk kez yayımlandı.`),
    ...(bets ? [t(`• ${percent(bets, d.totals.listed)} of every 100 are illegal gambling. We search for their copies on purpose, so this is not the share of the whole internet.`,
                  `• Her 100 siteden ${ofThem(percent(bets, d.totals.listed))} yasa dışı bahis. Kopyalarını özellikle arıyoruz; bu, bütün internetin oranı değil.`)] : []),
    ...(th.own_domains ? [t(`• ${n(th.own_domains)} new threat sites were confirmed${brand ? `; the most imitated brand was ${brand.key}` : ""}.`,
                            `• ${n(th.own_domains)} yeni tehdit sitesi onaylandı${brand ? `; en çok taklit edilen marka ${brand.key}` : ""}.`)] : []),
    ...(th.largest_clone >= 5 ? [t(`• ${n(th.largest_clone)} of them showed word for word the same page under different names.`,
                                   `• Bunların ${n(th.largest_clone)} tanesi farklı adreslerde kelimesi kelimesine aynı sayfayı gösteriyordu.`)] : []),
    ...(top ? [t(`• The largest category on .tr: ${c.cat(top.key)} (${pct(top.count, d.totals.tr_listed)}).`,
                 `• .tr sitelerinde en büyük kategori: ${c.cat(top.key)} (${pct(top.count, d.totals.tr_listed)}).`)] : []),
    "",
    t(`The data and the block lists are open and free: ${c.site}`, `Veriler ve engelleme listeleri açık ve ücretsiz: ${c.site}`),
    "",
    t("#cybersecurity #phishing #opendata #DNS #Türkiye", "#siberguvenlik #oltalama #phishing #açıkveri #DNS"),
  ].join("\n");
}
