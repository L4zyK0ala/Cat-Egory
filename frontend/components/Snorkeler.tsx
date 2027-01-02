// Mr Kostüm in a striped swimsuit, swimming after four fish behind the hooks of the home page. He floats at the surface:
// y = 0 is the water line, his nose points right. Decorative; the movement is CSS only and stops when the visitor
// prefers reduced motion (app/home.css, "the snorkeler").
const F = "#858C97", FAR = "#6E7580", W = "#FBFAF7", PINK = "#EFAFB0", K = "#2A1E1A", RED = "#C8352B", GOLD = "#D9A441", TEAL = "#4F7387", GREEN = "#5E7F4E", INK = "#33415C";
const join = { strokeLinejoin: "round", strokeLinecap: "round" } as const;
const O = { fill: "none", stroke: K, strokeWidth: 5, ...join };
const D = { fill: "none", stroke: K, strokeWidth: 3, ...join };

function Limb({ d, fill }: { d: string; fill: string }) {
  return <><path {...O} strokeWidth="22" d={d} /><path {...O} stroke={fill} strokeWidth="13" d={d} /></>;
}

/** A leg with its flipper, kicking from the hip at (0, 0). */
function Kick({ fill, late = false }: { fill: string; late?: boolean }) {
  return (
    <g className={late ? "kick late" : "kick"}>
      <path {...O} strokeWidth="4" fill={GOLD} d="M-36-9-82-20c-8 11-6 29 2 37l45-9z" />
      <path {...D} strokeWidth="2.5" d="M-46-3l-27-7M-46 3l-25 6" />
      <Limb fill={fill} d="M0 0-34 0" />
    </g>
  );
}

function Fish({ x, y, color, size = 1, late = false }: { x: number; y: number; color: string; size?: number; late?: boolean }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${size})`}><g className={late ? "dart late" : "dart"}>
      <path {...D} className="fin" fill={color} d="M-15 0-32-11c4 7 4 15 0 22z" />
      <path {...D} fill={color} d="M-18 0C-9-15 13-15 23 0 13 15-9 15-18 0z" />
      <path {...D} strokeWidth="2.5" d="M5-10c5 6 5 14 0 20M-8-1l7 2" />
      <circle cx="13" cy="-3" r="2.4" fill={K} />
    </g></g>
  );
}

export default function Snorkeler({ id }: { id: string }) {
  return (
    <g className="snorkeler" aria-hidden="true">
      <g className="float">
        <path {...O} strokeWidth="24" d="M44 24 22 12" /><path {...O} stroke={F} strokeWidth="14" d="M44 24 22 12" />
        <g transform="translate(48 40) rotate(-4)"><Kick fill={FAR} late /></g>
        <Limb fill={FAR} d="M128 48 160 66" />
        <defs>
          <clipPath id={`${id}-b`}><ellipse cx="92" cy="34" rx="62" ry="31" /></clipPath>
          <clipPath id={`${id}-h`}><ellipse rx="36" ry="30" /></clipPath>
        </defs>
        <g transform="rotate(5 92 34)">
          <ellipse cx="92" cy="34" rx="62" ry="31" fill={F} />
          <g clipPath={`url(#${id}-b)`}><path fill={W} d="M46 0h84v70H46z" />
            <path stroke={RED} strokeWidth="10" d="M52 0v70M72 0v70M92 0v70M112 0v70" /><path {...D} d="M46 0v70M130 0v70" /></g>
          <ellipse {...O} cx="92" cy="34" rx="62" ry="31" />
        </g>
        <g transform="translate(54 50) rotate(6)"><Kick fill={F} /></g>
        <g className="reach"><Limb fill={F} d="M134 54 184 60" /><circle cx="190" cy="61" r="11" fill={W} stroke={K} strokeWidth="4" /></g>
        <g transform="translate(158 20) rotate(4)">
          <path {...O} strokeWidth="14" d="M14 20c22 6 32-4 31-22V-58" /><path {...O} stroke={RED} strokeWidth="7" d="M14 20c22 6 32-4 31-22V-58" />
          <path stroke={GOLD} strokeWidth="7" d="M45-58v11" />
          <path fill={F} stroke={K} strokeWidth="5" strokeLinejoin="round" d="M-31-10-29-47-5-26zM31-10 29-47 5-26z" />
          <path fill={PINK} d="M-26-16-25-38-11-26zM26-16 25-38 11-26z" />
          <ellipse rx="36" ry="30" fill={F} />
          <path clipPath={`url(#${id}-h)`} fill={W} d="M0-12C-3-3-6 3-13 8-23 14-30 22-32 34H32C30 22 23 14 13 8 6 3 3-3 0-12Z" />
          <path clipPath={`url(#${id}-h)`} fill="none" stroke={K} strokeWidth="8" d="M-40-7h12M28-7h12" />
          <ellipse {...O} rx="36" ry="30" />
          <g fill="#B9C96B" stroke={K} strokeWidth="3.5"><circle cx="-12" cy="-5" r="8.5" /><circle cx="14" cy="-5" r="8.5" /></g>
          <g fill={K}><ellipse cx="-8" cy="-5" rx="3.4" ry="6" /><ellipse cx="18" cy="-5" rx="3.4" ry="6" /></g>
          <path {...D} stroke={K} strokeWidth="9" d="M-15-19h32c10 0 12 4 12 13 0 11-4 16-11 16-8 0-9-7-17-7s-9 7-17 7c-7 0-11-5-11-16 0-9 2-13 12-13z" />
          <path {...D} stroke={RED} strokeWidth="4" fill="#DDF0F2" fillOpacity=".35" d="M-15-19h32c10 0 12 4 12 13 0 11-4 16-11 16-8 0-9-7-17-7s-9 7-17 7c-7 0-11-5-11-16 0-9 2-13 12-13z" />
          <path d="M-20-9l7-6M21-11l3-2" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
          <path fill="#E8949A" stroke={K} strokeWidth="2.5" strokeLinejoin="round" d="M-4 9H6l-5 6z" />
          <path fill="none" stroke={K} strokeWidth="2.2" strokeLinecap="round" d="M-24 14-48 12M-23 19-46 25" />
          <path {...D} fill={INK} d="M-5 19c6-4 15-4 20 0-2 7-16 7-20 0z" />
        </g>
      </g>
      <g className="bubbles" fill={W} fillOpacity=".55" stroke={K} strokeWidth="2"><circle cx="214" cy="40" r="4" /><circle cx="226" cy="28" r="6" /><circle cx="222" cy="58" r="3" /></g>
      <Fish x={268} y={54} color={GOLD} /><Fish x={322} y={34} color={RED} size={0.8} late /><Fish x={338} y={72} color={GREEN} size={0.7} />
      <Fish x={386} y={50} color={TEAL} size={0.85} late />
    </g>
  );
}
