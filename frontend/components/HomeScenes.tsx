import Link from "@/components/SiteLink";
import type { ReactNode } from "react";
import { categoryName, intl, type Locale, type T } from "@/lib/i18n";
import CostumedCat, { type Outfit } from "./CostumedCat";
import Garment from "./Garment";
import Snorkeler from "./Snorkeler";

// The three pictures of the home page: the shelf of categories, the clothes rail and the hooks. The monthly infographic
// (InfographicCards.tsx) draws the same world at a fixed size.
type Count = { key: string; count: number };

const K = "#2A1E1A", PAPER = "#FBFAF7", RED = "#C8352B", GOLD = "#D9A441", TEAL = "#4F7387", GREEN = "#5E7F4E", INK = "#33415C";
const D = { fill: "none", stroke: K, strokeWidth: 3, strokeLinejoin: "round", strokeLinecap: "round" } as const;

/** Numbers that look random and are the same on every render. */
function dice(seed: number) {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

// ------------------------------------------------------------------------------------------------ the shelf

const SPINE: Record<string, string> = {
  "illegal-gambling": RED, "e-commerce": GOLD, business: TEAL, "adult-content": INK, education: GREEN, software: TEAL, news: RED,
  piracy: INK, gaming: "#B98A5E", government: GREEN, travel: GOLD, "health-information": RED, finance: TEAL,
};
// names too long for a shelf label: [English, Turkish]
const SHORT: Record<string, [string, string]> = {
  "adult-content": ["Adult", "Yetişkin"], piracy: ["Piracy", "Korsan"], "health-information": ["Health", "Sağlık"],
  "information-technology": ["IT", "Bilişim"], "artificial-intelligence": ["AI", "Yapay Zeka"], reference: ["Reference", "Başvuru"],
};
const HEIGHT = 92, WIDTH = 200;

/** How many pages stand for so many sites, and in which colour. */
export function Stack({ id, sites, color, seed = 7 }: { id: string; sites: number; color?: string; seed?: number }) {
  const roll = dice(seed);
  const pages = Array.from({ length: Math.min(4, Math.max(1, Math.round(Math.sqrt(sites) / 22))) }, () => [28 + roll() * 7, 58 + roll() * 30]);
  let x = 0;
  const width = pages.reduce((sum, p) => sum + p[0] + 4, -4);
  return (
    <svg className="stack-icon" viewBox={`-2 0 ${Math.max(width, 110) + 4} ${HEIGHT + 2}`} aria-hidden="true">
      <g transform={`translate(${(Math.max(width, 110) - width) / 2} 0)`}>{pages.map(([w, h], j) => {
        const left = x;
        x += w + 4;
        return <Page key={j} x={left} w={w} h={h} color={color ?? SPINE[id] ?? GREEN} />;
      })}</g>
    </svg>
  );
}

function Page({ x, w, h, color }: { x: number; w: number; h: number; color: string }) {
  return (
    <g transform={`translate(${x.toFixed(1)} ${(HEIGHT - h).toFixed(1)})`}>
      <g className="page">
        <rect {...D} fill={PAPER} width={w.toFixed(1)} height={h.toFixed(1)} rx="4" />
        <path {...D} fill={color} d={`M0 4a4 4 0 0 1 4-4h${(w - 8).toFixed(1)}a4 4 0 0 1 4 4v9H0z`} />
        <path d={`M7 24h${(w - 15).toFixed(1)}M7 36h${(w - 22).toFixed(1)}`} stroke="#CFC3B2" strokeWidth="4.5" strokeLinecap="round" />
      </g>
    </g>
  );
}

/** A stack of pages per category, more pages for more sites (by square root: the largest has ten times the smallest). */
export function Shelf({ rows, names, locale }: { rows: { category: string; domains: number }[]; names: Record<string, string>; locale: Locale }) {
  const roll = dice(7);
  return (
    <div className="case">
      <ul className="case-back">
        {rows.map((r, i) => {
          const color = SPINE[r.category] ?? [GOLD, TEAL, GREEN, RED, INK][i % 5];
          const pages = Array.from({ length: Math.min(5, Math.max(1, Math.round(Math.sqrt(r.domains) / 19))) }, () => [28 + roll() * 7, 58 + roll() * 30]);
          let x = WIDTH / 2 - (pages.reduce((sum, p) => sum + p[0] + 4, -4)) / 2;
          return (
            <li key={r.category}>
              <Link className="bay" href={`/categories/${r.category}`}>
                <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true">
                  {pages.map(([w, h], j) => {
                    const left = x;
                    x += w + 4;
                    return <Page key={j} x={left} w={w} h={h} color={color} />;
                  })}
                </svg>
                <span className="plate"><b>{SHORT[r.category]?.[locale === "tr" ? 1 : 0] ?? names[r.category] ?? categoryName(locale, r.category, r.category)}</b> {r.domains.toLocaleString(intl(locale))}</span>
              </Link>
            </li>);
        })}
      </ul>
      <svg className="librarian" viewBox="0 0 200 215" aria-hidden="true"><CostumedCat id="librarian" wear="office" x={100} y={206} /></svg>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the clothes rail

export function Rail({ items }: { items: { wear: Outfit; href: string; name: string; note: string }[] }) {
  return (
    <ul className="clothes-rail">
      {items.map((i) => (
        <li key={i.wear}><Link href={i.href}><Garment wear={i.wear} /><b>{i.name}</b><small>{i.note}</small></Link></li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------------------------------------------ hooks

const WATER = `M-1120 78q28-16 56 0${"t56 0".repeat(60)}`;
const HOOK = "M0 12v130a25 25 0 0 1-50 0v-13l13 13";

/** ``places``: where each name hangs, [x, y], in the order of ``brands`` (the most imitated first). */
function Sea({ brands, places, width, height, className, n, word, label }: { brands: Count[]; places: [number, number][]; width: number; height: number;
  className: string; n: (v: number) => string; word: (v: number) => string; label: string }): ReactNode {
  return (
    <svg className={`hooks ${className}`} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
      <path className="water" d={`${WATER}V${height + 10}H-1120z`} />
      <g transform={`translate(0 85) scale(${className === "wide" ? 0.7 : 0.64})`}><Snorkeler id={`swim-${className}`} /></g>
      <path className="water over" d={`${WATER}V${height + 10}H-1120z`} />
      <path {...D} className="wave" d={WATER} />
      {places.map(([x, y], i) => <path key={brands[i].key} className="string" d={`M${x} 0V${y}`} strokeWidth="3.5" />)}
      {places.map(([x, y], i) => {
        const b = brands[i];
        return (
          <g key={b.key} transform={`translate(${x} ${y})`}>
            <circle {...D} cy="3" r="8" fill={GOLD} />
            <path {...D} strokeWidth="11" d={HOOK} /><path {...D} stroke="#AEB6C2" strokeWidth="4.5" d={HOOK} />
            <g transform={`rotate(${[-3, 2, -2, 3, -2][i]})`}>
              <rect {...D} fill={PAPER} x="-76" y="28" width="152" height="82" rx="9" />
              <path {...D} fill={[GREEN, TEAL, INK, RED, GOLD][i]} d="M-76 37a9 9 0 0 1 9-9H67a9 9 0 0 1 9 9v8H-76z" />
              <text className="brand-name" y="74" textAnchor="middle" fontSize={Math.min(25, 136 / (b.key.length * 0.6))} fill={K}>{b.key}</text>
              <text y="98" textAnchor="middle" fontSize="17" fill="#5C4A42">{`${n(b.count)} ${word(b.count)}`}</text>
            </g>
          </g>);
      })}
    </svg>
  );
}

export function Hooks({ brands, locale, t }: { brands: Count[]; locale: Locale; t: T }) {
  const top = brands.slice(0, 5);
  if (top.length < 3) return null;
  const n = (v: number) => v.toLocaleString(intl(locale));
  const word = (v: number) => t(v === 1 ? "fake" : "fakes", "taklit");
  const label = t("Most imitated brands: ", "En çok taklit edilen markalar: ") + top.map((b) => `${b.key} ${n(b.count)}`).join(", ");
  const high = top[0].count, low = top[top.length - 1].count;
  const wide = top.map((b, i): [number, number] => [560 + (i - (top.length - 1) / 2) * 205, 72 + (high === low ? 0.5 : (b.count - low) / (high - low)) * 105]);
  // on a phone the two most imitated names hang lower, their strings between the three cards above; the swimmer needs the
  // water above the cards
  const phone = ([[181, 272], [359, 272], [92, 112], [270, 112], [448, 112]] as [number, number][]).slice(0, top.length);
  const few = top.length < 5;
  const shared = { n, word, label };
  return (<>
    <Sea className="wide" brands={top} places={wide} width={1120} height={350} {...shared} />
    <Sea className="narrow" brands={top} places={few ? wide.slice(0, 3).map(([, y], i) => [92 + i * 178, y + 40]) : phone} width={540} height={few ? 390 : 448} {...shared} />
  </>);
}
