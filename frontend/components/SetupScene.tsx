import type { ReactNode } from "react";
import CostumedCat, { type Outfit } from "./CostumedCat";
import type { T } from "@/lib/i18n";

// Where the list stands in each kind of network: devices on the left, the gate that holds the list, the internet. The cat
// at the gate lets the good site through and stops the other.
const K = "#2A1E1A", W = "#FBFAF7", RED = "#C8352B", GLASS = "#9FB4B0", GREY = "#CFC3B2", WOOD = "#A9774C";
const join = { strokeLinejoin: "round", strokeLinecap: "round" } as const;
const O = { fill: "none", stroke: K, strokeWidth: 4, ...join };
const D = { fill: "none", stroke: K, strokeWidth: 2.5, ...join };

const Pc = ({ x, y, screen = GLASS }: { x: number; y: number; screen?: string }) => (
  <g transform={`translate(${x} ${y})`}><rect {...O} fill={W} width="74" height="50" rx="5" /><rect {...D} fill={screen} x="8" y="8" width="58" height="34" rx="2" />
    <path {...O} fill={GREY} d="M30 50h14v10h12v6H18v-6h12z" /></g>);
const House = ({ x, roof }: { x: number; roof: string }) => (
  <g transform={`translate(${x} 204)`}><path {...O} fill={W} d="M8 34h58v46H8z" /><path {...O} fill={roof} d="M0 38 37 4l37 34z" />
    <path {...D} fill={GLASS} d="M16 46h16v14H16z" /><path {...D} fill={WOOD} d="M42 50h14v30H42z" /></g>);
const Server = ({ y }: { y: number }) => (
  <g transform={`translate(628 ${y})`}><rect {...O} fill={GREY} width="84" height="88" rx="7" />
    {[0, 1, 2].map((i) => <g key={i}><path {...D} d={`M10 ${22 + i * 24}h42`} /><circle cx="70" cy={22 + i * 24} r="4.5" fill={i === 1 ? RED : "#6BC491"} stroke={K} strokeWidth="2" /></g>)}</g>);

const devices: Record<Outfit, ReactNode> = {
  home: <><g transform="translate(46 128)"><rect {...O} fill={K} width="122" height="76" rx="6" /><rect fill={GLASS} x="8" y="8" width="106" height="60" rx="2" />
    <path {...O} fill={WOOD} d="M-18 94h158v24H-18z" /><path {...D} d="M61 76v18" /></g>
    <g transform="translate(196 178)"><rect {...O} fill={W} width="40" height="68" rx="7" /><rect fill="#E8B9A6" x="6" y="9" width="28" height="44" rx="2" /><circle cx="20" cy="60" r="3" fill={K} /></g></>,
  admin: <><Pc x={40} y={120} /><Pc x={136} y={120} screen="#E8B9A6" /><Pc x={88} y={196} /></>,
  soc: <g transform="translate(44 92)"><g transform="rotate(-5 60 70)"><path {...O} fill={W} d="M0 14h96v128H0z" /></g><path {...O} fill={W} d="M22 8h104v138H22z" />
    <g strokeWidth="6" strokeLinecap="round"><path stroke={GREY} d="M36 30h74M36 48h56M36 84h66M36 120h50" /><path stroke={RED} d="M36 66h74M36 102h38" /></g></g>,
  office: <g transform="translate(52 52)"><path {...O} fill={W} d="M0 30h110v202H0z" /><path {...O} fill={GREY} d="M110 86h62v146h-62z" /><path {...O} fill="#33415C" d="M-6 18h122v14H-6z" />
    {[0, 1, 2, 3].flatMap((r) => [0, 1, 2].map((c) => <rect key={`a${r}${c}`} {...D} fill={GLASS} x={14 + c * 30} y={46 + r * 36} width="20" height="22" />))}
    {[0, 1, 2].flatMap((r) => [0, 1].map((c) => <rect key={`b${r}${c}`} {...D} fill={GLASS} x={120 + c * 24} y={102 + r * 36} width="16" height="20" />))}
    <path {...D} fill={WOOD} d="M42 196h26v36H42z" /></g>,
  isp: <><House x={24} roof={RED} /><House x={104} roof="#5E7F4E" /><House x={184} roof="#D9A441" /></>,
  dev: <g transform="translate(40 100)"><rect {...O} fill={K} width="186" height="138" rx="8" /><circle cx="16" cy="14" r="4" fill={RED} /><circle cx="30" cy="14" r="4" fill="#D9A441" />
    <g strokeWidth="6" strokeLinecap="round"><path stroke="#6BC491" d="M18 42h40M18 110h22" /><path stroke="#F4E8D6" d="M70 42h84M34 64h60M34 86h92" /><path stroke="#E2574B" d="M106 64h36" /></g></g>,
};
const gate: Record<Outfit, ReactNode> = {
  home: <g transform="translate(622 238)"><path {...O} strokeWidth="7" d="M14 0 6-54M82 0l8-54" /><rect {...O} fill={W} width="96" height="46" rx="10" />
    {["#6BC491", "#6BC491", RED].map((c, i) => <circle key={i} {...D} fill={c} cx={24 + i * 22} cy="23" r="5" />)}</g>,
  admin: <Server y={196} />, office: <><Server y={116} /><Server y={196} /></>,
  soc: <g transform="translate(596 122)"><rect {...O} fill={K} width="150" height="100" rx="7" /><path fill="none" stroke="#6BC491" strokeWidth="4" strokeLinejoin="round" d="M12 66l20-12 18 16 22-40 18 26 20-10 26 8" />
    <circle cx="72" cy="30" r="10" fill="none" stroke="#E2574B" strokeWidth="4" /><path {...O} fill={GREY} d="M62 100h26v34h26v14H36v-14h26z" /></g>,
  isp: <g transform="translate(664 24)"><path {...O} d="M0 0-34 260M0 0l34 260M-8 62H8M-14 108h28M-20 154h40M-26 200h52M-8 62l22 46M8 62l-22 46M-14 108l34 46M14 108l-34 46M-20 154l46 46M20 154l-46 46M-26 200l60 60M26 200l-60 60" />
    <circle {...O} fill={RED} r="9" /><path {...D} stroke={RED} strokeWidth="4" d="M-20-14a24 24 0 0 0 0 28M20-14a24 24 0 0 1 0 28M-32-20a38 38 0 0 0 0 40M32-20a38 38 0 0 1 0 40" /></g>,
  dev: <g transform="translate(628 196)"><rect {...O} fill="#33415C" width="84" height="88" rx="7" /><path {...O} stroke={W} strokeWidth="5" d="M34 26c-9 0-7 16-14 18 7 2 5 18 14 18M50 26c9 0 7 16 14 18-7 2-5 18-14 18" /></g>,
};

const Page = ({ x, y, size = 1 }: { x: number; y: number; size?: number }) => (
  <g transform={`translate(${x} ${y}) scale(${size})`}><rect {...O} fill={W} width="176" height="96" rx="8" /><path {...O} d="M0 24h176" /><circle cx="14" cy="12" r="3" fill={K} /><circle cx="26" cy="12" r="3" fill={K} />
    <rect {...D} fill={GLASS} x="14" y="38" width="50" height="42" /><path stroke={GREY} strokeWidth="7" strokeLinecap="round" d="M80 44h78M80 62h62M80 80h70" /></g>);
const Fake = ({ x, y, size = 1 }: { x: number; y: number; size?: number }) => (
  <g transform={`translate(${x} ${y}) scale(${size})`}><rect {...O} fill="#F6D9D3" width="176" height="96" rx="8" /><path {...O} d="M0 24h176" /><circle cx="14" cy="12" r="3" fill={K} /><circle cx="26" cy="12" r="3" fill={K} />
    <path {...O} strokeWidth="5" d="M58 27v36a17 17 0 0 1-34 0v-9l9 9" /><rect {...D} fill={W} x="94" y="42" width="66" height="13" rx="3" /><rect {...D} fill={W} x="94" y="64" width="66" height="13" rx="3" /></g>);
const Stop = ({ x, y }: { x: number; y: number }) => (
  <g transform={`translate(${x} ${y})`}><circle r="17" fill={RED} stroke={K} strokeWidth="4" /><path stroke="#fff" strokeWidth="5" strokeLinecap="round" d="M-6-6 6 6M6-6-6 6" /></g>);
const Dots = ({ good, bad }: { good: string; bad: string }) => <><circle className="dot good" r="7" stroke={K} strokeWidth="2.5" style={{ offsetPath: `path("${good}")` }} />
  <circle className="dot bad" r="7" stroke={K} strokeWidth="2.5" style={{ offsetPath: `path("${bad}")` }} /></>;
const WIDE = "M250 246H716C770 246 780 104 846 104";

// On a phone the internet stands above the network instead of beside it, just over the tallest thing in the picture.
const SKY: Record<Outfit, number> = { home: -12, admin: -12, soc: -12, dev: -12, office: -58, isp: -82 };

export default function SetupScene({ who, t }: { who: Outfit; t: T }) {
  const words: Record<Outfit, [string, string]> = {
    home: [t("devices at home", "evdeki cihazlar"), t("router or DNS", "router ya da DNS")], admin: [t("office network", "ofis ağı"), t("firewall", "güvenlik duvarı")],
    soc: [t("logs", "kayıtlar"), t("a match", "eşleşen adres")], office: [t("every branch", "bütün şubeler"), t("two DNS servers", "iki DNS sunucusu")],
    isp: [t("subscribers who ask for it", "isteyen aboneler"), t("resolver", "çözümleyici")], dev: [t("your program", "sizin uygulamanız"), "API"],
  };
  const [left, middle] = words[who];
  const label = t(`${left} reach the internet through ${middle}. Good sites pass, bad ones stop.`, `${left}, ${middle} üzerinden internete çıkar. İyi siteler geçer, kötü siteler durur.`);
  const sky = SKY[who];
  const phone = `M220 246H490C518 246 522 236 522 210V${sky + 50}C522 ${sky + 38} 518 ${sky + 34} 500 ${sky + 34}`;
  return (<>
    <svg className="setup-scene wide" viewBox="0 0 1064 344" role="img" aria-label={label}>
      <path className="floor" d="M-900 284h2864v60H-900z" /><path stroke={K} strokeWidth="3" d="M-900 284h2864" />
      <path className="cable" d={WIDE} /><path className="cable" strokeDasharray="1 14" d="M716 246C770 246 790 226 846 226" />
      <Dots good={WIDE} bad="M250 246H664" />
      {devices[who]}{who === "isp" && <path {...D} d="M60 208C120 60 400 6 660 22M140 208C190 90 420 20 660 22M222 208C250 120 440 34 660 22" />}{gate[who]}
      <CostumedCat id={`setup-${who}`} wear={who} x={476} y={289} size={1.2} />
      <Page x={850} y={52} /><Fake x={850} y={176} /><Stop x={784} y={236} />
      <text x="136" y="320" textAnchor="middle">{left}</text><text x="670" y="320" textAnchor="middle">{middle}</text><text x="938" y="320" textAnchor="middle">internet</text>
    </svg>
    <svg className="setup-scene narrow" viewBox={`0 ${sky - 40} 540 ${384 - sky}`} role="img" aria-label={label}>
      <path className="floor" d="M-20 284h580v60H-20z" /><path stroke={K} strokeWidth="3" d="M-20 284h580" />
      <path className="cable" d={phone} />
      <path className="cable" strokeDasharray="1 14" d={`M450 200V${sky + 110}C450 ${sky + 86} 190 ${sky + 110} 190 ${sky + 74}`} />
      <Dots good={phone} bad="M220 246H400" />
      <g transform="translate(-22 0)">{devices[who]}</g>
      {who === "isp" && <path {...D} d="M38 208C60 90 220 16 446 22M118 208C150 110 260 30 446 22M200 208C220 130 320 50 446 22" />}
      <g transform="translate(-218 0)">{gate[who]}</g>
      <CostumedCat id={`setup-${who}-phone`} wear={who} x={302} y={289} size={1.1} />
      <Fake x={128} y={sky} size={0.7} /><Page x={374} y={sky} size={0.7} /><Stop x={who === "isp" ? 290 : 393} y={sky + 98} />
      <text x="312" y={sky - 14} textAnchor="middle">internet</text>
      <text x="130" y="320" textAnchor="middle">{left}</text><text x="440" y="320" textAnchor="middle">{middle}</text>
    </svg>
  </>);
}
