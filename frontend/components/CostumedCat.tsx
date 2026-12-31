import type { ReactNode } from "react";

// Mr Kostüm dressed for a job: a flat drawing for pictures that leave the site (the monthly infographic). The living
// cats of the pages are in Mascot.tsx and CatScene.tsx and share nothing with this one.
export type Outfit = "home" | "admin" | "soc" | "office" | "isp" | "dev";

const F = "#858C97", W = "#FBFAF7", PINK = "#EFAFB0", K = "#2A1E1A", RED = "#C8352B", GOLD = "#D9A441";
const join = { strokeLinejoin: "round", strokeLinecap: "round" } as const;
const O = { fill: "none", stroke: K, strokeWidth: 5, ...join };  // outline
const D = { fill: "none", stroke: K, strokeWidth: 3, ...join };  // detail

const body: Record<Outfit, ReactNode> = {
  home: <><path fill="#B4574B" d="M40 95h120v110H40z" /><path fill={W} d="M80 96h40l-20 52z" />
    <path {...D} d="M79 100l21 48 21-48M100 148v52" /><path {...D} fill="#7E3730" d="M40 156h120v11H40z" /></>,
  admin: <><path fill="#4F7387" d="M40 95h120v110H40z" /><path {...D} fill="#3D5B6C" d="M72 176h56l8 30H64z" />
    <path {...D} d="M84 108c2 22 6 34 16 42M116 108c-2 22-6 34-16 42" />
    <rect {...D} fill={W} x="90" y="146" width="20" height="25" rx="3" /><circle cx="100" cy="155" r="4" fill={F} />
    <path {...D} strokeWidth="2" d="M95 165h10" /></>,
  soc: <><path fill="#3A3F4B" d="M40 95h120v110H40z" /><path fill="none" stroke={RED} strokeWidth="6" d="M40 160h120" />
    <path {...D} d="M100 110v90" /></>,
  office: <><path fill="#33415C" d="M40 95h120v110H40z" /><path {...D} fill={W} d="M76 96h48l-24 72z" />
    <path {...D} fill={RED} d="M94 108h12l6 34-12 16-12-16z" /><path {...D} d="M100 168v36" />
    <circle cx="106" cy="182" r="2.6" fill={W} /><path {...D} fill={W} d="M126 140h13l-3 8h-8z" /></>,
  isp: <><path fill="#E67A2E" d="M40 95h38l18 40v70H40zM160 95h-38l-18 40v70h56z" />
    <path fill="#F6EFCF" d="M40 152h56v10H40zM104 152h56v10h-56zM40 174h56v10H40zM104 174h56v10h-56z" />
    <path {...D} d="M78 98l18 37v66M122 98l-18 37v66" /></>,
  dev: <><path fill="#5E7F4E" d="M40 95h120v110H40z" /><path fill="none" stroke="#476339" strokeWidth="7" d="M66 108c20 14 48 14 68 0" /></>,
};
const sleeve: Record<Outfit, string> = { home: "#B4574B", admin: "#4F7387", soc: "#3A3F4B", office: "#33415C", isp: F, dev: "#5E7F4E" };

const holds: Record<Outfit, ReactNode> = {
  home: <g transform="translate(166 100)"><path {...D} d="M18 8c12-2 12 16 0 14" />
    <path {...O} fill={W} d="M-6 0h25v22a7 7 0 0 1-7 7H1a7 7 0 0 1-7-7z" /><path {...D} d="M2-8c-4-6 4-8 0-14M12-8c-4-6 4-8 0-14" /></g>,
  admin: <g transform="translate(172 128)" fill="none"><circle r="21" stroke={K} strokeWidth="13" />
    <circle r="21" stroke={GOLD} strokeWidth="7" /><path {...D} d="M-24-8l8 4M-6-25l2 8M18-17l-6 6" /></g>,
  soc: null,
  office: <g transform="translate(150 158)"><path {...O} d="M12 0v-8h18v8" /><rect {...O} fill="#8A5A3B" x="-6" y="0" width="54" height="38" rx="5" />
    <path {...D} d="M-6 17h54" /><rect {...D} fill={GOLD} x="16" y="12" width="10" height="10" rx="2" /></g>,
  isp: <g transform="translate(168 96) rotate(24)"><path {...O} fill="#9AA2AD" d="M-6 34V4c-12-6-10-22 0-26v14h12v-14c10 4 12 20 0 26v30z" /></g>,
  dev: <g transform="translate(62 160)"><path {...O} fill="#CFC3B2" d="M0 0h76v40H0z" /><path {...O} fill="#B9AB97" d="M-8 40h92v7H-8z" />
    <g transform="translate(38 21) scale(.3)"><ellipse rx="36" ry="28" cy="4" fill={K} /><path fill={K} d="M-31-6-29-43-5-22zM31-6l-2-37L5-22z" /></g></g>,
};

const head: Record<Outfit, ReactNode> = {
  home: <><path {...O} fill="#3E5C76" d="M-25-23C-22-50 6-60 30-52 46-46 52-28 47-14 40-22 34-28 25-23 10-32-10-32-25-23z" />
    <path {...D} fill={W} d="M-28-22c16-11 38-11 55 0l-2 8c-16-9-35-9-51 0z" /><circle {...O} fill={W} cx="47" cy="-10" r="7" /></>,
  admin: <><rect {...D} x="-26" y="-14" width="23" height="19" rx="6" fill="#fff" fillOpacity=".28" />
    <rect {...D} x="3" y="-14" width="23" height="19" rx="6" fill="#fff" fillOpacity=".28" /><path {...D} d="M-3-6h6" /></>,
  soc: <><path d="M-36-4C-38-46 38-46 36-4" fill="none" stroke={K} strokeWidth="11" />
    <path d="M-36-4C-38-46 38-46 36-4" fill="none" stroke={RED} strokeWidth="5" />
    <rect {...O} fill="#3A3F4B" x="-45" y="-12" width="15" height="25" rx="7" /><rect {...O} fill="#3A3F4B" x="30" y="-12" width="15" height="25" rx="7" />
    <path {...O} d="M-38 13c2 14 12 16 20 15" /><circle cx="-15" cy="27" r="4.5" fill={RED} stroke={K} strokeWidth="2.5" /></>,
  office: null,
  isp: <><path {...O} fill="#E9B23C" d="M-31-19C-30-56 30-56 31-19z" /><path {...O} fill="#E9B23C" d="M-7-48C-6-53 6-53 7-48L8-20H-8z" />
    <path {...O} fill="#F3C65C" d="M-42-20C-20-28 20-28 42-20l-1 6C20-20-20-20-41-14z" /></>,
  dev: <><circle {...D} cx="-14" cy="-4" r="13" fill="#fff" fillOpacity=".28" /><circle {...D} cx="14" cy="-4" r="13" fill="#fff" fillOpacity=".28" />
    <path {...D} d="M-1-5h2" /></>,
};

function Arm({ x, y, fill }: { x: number; y: number; fill: string }) {
  return <><path d={`M136 138L${x} ${y}`} stroke={K} strokeWidth="25" strokeLinecap="round" />
    <path d={`M136 138L${x} ${y}`} stroke={fill} strokeWidth="16" strokeLinecap="round" />
    <circle cx={x} cy={y} r="11" fill={W} stroke={K} strokeWidth="4" /></>;
}

/** The cat inside another SVG: its feet stand at (x, y); ``size`` 1 is about 210 units tall. ``id`` must be unique in
 *  the page (clip paths). */
export default function CostumedCat({ id, wear, x, y, size = 1, flip = false }: {
  id: string; wear: Outfit; x: number; y: number; size?: number; flip?: boolean;
}) {
  return (
    <g transform={`translate(${x} ${y}) scale(${flip ? -size : size} ${size}) translate(-100 -206)`}>
      <defs>
        <clipPath id={`${id}-b`}><ellipse cx="100" cy="150" rx="56" ry="50" /></clipPath>
        <clipPath id={`${id}-h`}><ellipse rx="36" ry="30" /></clipPath>
      </defs>
      <path d="M60 176L32 162" stroke={K} strokeWidth="26" strokeLinecap="round" />
      <path d="M60 176L32 162" stroke={F} strokeWidth="16" strokeLinecap="round" />
      <ellipse cx="100" cy="150" rx="56" ry="50" fill={F} />
      <g clipPath={`url(#${id}-b)`}>{body[wear]}</g>
      <ellipse cx="100" cy="150" rx="56" ry="50" fill="none" stroke={K} strokeWidth="5" />
      <ellipse cx="80" cy="198" rx="13" ry="8" fill={W} stroke={K} strokeWidth="4" />
      <ellipse cx="120" cy="198" rx="13" ry="8" fill={W} stroke={K} strokeWidth="4" />
      {wear === "office" ? <><Arm x={163} y={152} fill={sleeve.office} />{holds.office}</>
        : wear === "dev" || wear === "soc" ? holds[wear]
        : <>{holds[wear]}<Arm x={164} y={wear === "admin" ? 108 : 118} fill={sleeve[wear]} /></>}
      <g transform="translate(100 74)">
        <path fill={F} stroke={K} strokeWidth="5" strokeLinejoin="round" d="M-31-10-29-47-5-26zM31-10 29-47 5-26z" />
        <path fill={PINK} d="M-26-16-25-38-11-26zM26-16 25-38 11-26z" />
        <ellipse rx="36" ry="30" fill={F} />
        <path clipPath={`url(#${id}-h)`} fill={W} d="M0-12C-3-3-6 3-13 8-23 14-30 22-32 34H32C30 22 23 14 13 8 6 3 3-3 0-12Z" />
        <ellipse rx="36" ry="30" fill="none" stroke={K} strokeWidth="5" />
        <g fill={PINK} opacity=".55"><circle cx="-22" cy="9" r="6" /><circle cx="22" cy="9" r="6" /></g>
        <g fill="#B9C96B" stroke={K} strokeWidth="3.5"><circle cx="-14" cy="-4" r="8.5" /><circle cx="14" cy="-4" r="8.5" /></g>
        <g fill={K}><ellipse cx="-11" cy="-4" rx="3.4" ry="6" /><ellipse cx="17" cy="-4" rx="3.4" ry="6" /></g>
        <g fill="#fff"><circle cx="-13" cy="-7" r="1.8" /><circle cx="15" cy="-7" r="1.8" /></g>
        <path fill="#E8949A" stroke={K} strokeWidth="2.5" strokeLinejoin="round" d="M-5 7h10l-5 6z" />
        <g fill="none" stroke={K} strokeLinecap="round"><path strokeWidth="3.5" d="M0 13q-4 6-9 3M0 13q4 6 9 3" />
          <path strokeWidth="2.2" d="M-24 9-50 4M-24 14-50 18M24 9 50 4M24 14 50 18" /></g>
        {head[wear]}
      </g>
    </g>
  );
}
