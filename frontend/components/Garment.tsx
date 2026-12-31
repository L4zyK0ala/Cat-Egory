import type { ReactNode } from "react";
import type { Outfit } from "./CostumedCat";

// The clothes of CostumedCat on their hangers: which one a visitor picks says where they will use the lists.
const K = "#2A1E1A", W = "#FBFAF7", RED = "#C8352B";
const join = { strokeLinejoin: "round", strokeLinecap: "round" } as const;
const O = { fill: "none", stroke: K, strokeWidth: 5, ...join };
const D = { fill: "none", stroke: K, strokeWidth: 3, ...join };

const clothes: Record<Outfit, ReactNode> = {
  home: <><path {...O} fill="#B4574B" d="M34 44 18 58 10 108l16 4 6-24v52h56V88l6 24 16-4-8-50-16-14-12-4H46z" />
    <path {...D} d="M48 41l12 42 12-42M60 83v57" /><path {...O} fill="#7E3730" d="M32 92h56v10H32z" /><path {...D} fill="#C9756A" d="M38 112h14v14H38z" /></>,
  admin: <><path {...O} fill="#4F7387" d="M34 44 18 58 10 112l16 4 6-26v44h56V90l6 26 16-4-8-54-16-14-12-4H46z" />
    <path {...O} fill="#3D5B6C" d="M44 40c4 16 28 16 32 0 4 10-2 24-16 24S40 50 44 40z" /><path {...D} fill="#3D5B6C" d="M42 104h36l6 20H36z" />
    <path fill="none" stroke={W} strokeWidth="3" strokeLinecap="round" d="M54 72v14M66 72v12" /></>,
  soc: <><path {...O} strokeWidth="11" d="M34 84c-4-58 56-58 52 0" /><path d="M34 84c-4-58 56-58 52 0" fill="none" stroke={RED} strokeWidth="5" />
    <rect {...O} fill="#3A3F4B" x="24" y="76" width="20" height="34" rx="9" /><rect {...O} fill="#3A3F4B" x="76" y="76" width="20" height="34" rx="9" />
    <path {...O} d="M34 110c2 16 12 20 22 20" /><circle {...O} fill={RED} cx="60" cy="130" r="5" /></>,
  office: <><path {...O} fill={W} d="M46 40h28v60H46z" /><path {...O} fill={RED} d="M56 48h8l5 38-9 11-9-11z" />
    <path {...O} fill="#33415C" d="M44 40 34 44 18 58 10 114l16 4 6-26v44h27V98zM76 40l10 4 16 14 8 56-16 4-6-26v44H61V98z" />
    <path {...D} fill={W} d="M72 98h10l-2 7h-6z" /></>,
  isp: <><path {...O} fill="#E67A2E" d="M40 42 32 50v88h26V66zM80 42l8 8v88H62V66z" />
    <path {...D} fill="#F6EFCF" d="M32 92h26v10H32zM62 92h26v10H62zM32 114h26v10H32zM62 114h26v10H62z" /></>,
  dev: <><path {...O} fill="#5E7F4E" d="M34 46 18 58 10 112l16 4 6-26v44h56V90l6 26 16-4-8-54-16-12-10-3V34H44v9z" />
    <path {...D} d="M44 44h32M32 126h56" />
    <path d="M50 78l-8 9 8 9M70 78l8 9-8 9M63 74l-6 26" fill="none" stroke={W} strokeWidth="4" {...join} /></>,
};

/** Decorative: the link around it carries the name. ``empty``: the hanger alone, the cat is wearing it. */
export default function Garment({ wear, empty = false }: { wear: Outfit; empty?: boolean }) {
  return (
    <svg viewBox="0 0 120 148" aria-hidden="true">
      <path className="hook" fill="none" stroke={K} strokeWidth="4" strokeLinecap="round" d="M60 34V24c0-4 7-5 7-11a7 7 0 0 0-14-1" />
      <path {...O} fill="#C9A27A" d="M60 32 26 50h68z" />
      {!empty && clothes[wear]}
    </svg>
  );
}
