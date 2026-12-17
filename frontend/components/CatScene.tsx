import type React from "react";
import { useId } from "react";

/** Full-body scenes with Kostüm, the cat the mascot is drawn after: grey and white, a bit chubby, half a tail.
 *  Decorative only (hidden from assistive technology). Movement is pure CSS and stops when the visitor prefers
 *  reduced motion (globals.css, "cat scenes"). */

type Eyes = "open" | "happy" | "asleep";

/** The head, centred on (0, 0), facing the viewer. Place it with a transform. ``look`` moves the pupils sideways
 *  (negative: to the left). In dark mode open eyes glow (globals.css, "eye-glow"). */
function Head({ eyes = "open", look = 0 }: { eyes?: Eyes; look?: number }) {
  const clip = useId();
  const glow = useId();
  return (
    <g>
      <defs>
        <clipPath id={clip}><ellipse cx="0" cy="0" rx="36" ry="30" /></clipPath>
        <filter id={glow} x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="3" /></filter>
      </defs>
      <polygon className="fur" points="-31,-10 -29,-47 -5,-26" />
      <polygon className="ear-in" points="-26,-16 -25,-38 -11,-26" />
      <polygon className="fur" points="31,-10 29,-47 5,-26" />
      <polygon className="ear-in" points="26,-16 25,-38 11,-26" />
      <ellipse className="fur" cx="0" cy="0" rx="36" ry="30" />
      {/* Kostüm's white blaze: from the nose bridge down over the muzzle and chin */}
      <path className="white" clipPath={`url(#${clip})`}
            d="M0-12C-3-3-6 3-13 8-23 14-30 22-32 34H32C30 22 23 14 13 8 6 3 3-3 0-12Z" />
      <ellipse className="outline" cx="0" cy="0" rx="36" ry="30" />
      <circle className="cheek" cx="-22" cy="9" r="6" />
      <circle className="cheek" cx="22" cy="9" r="6" />
      {eyes === "open" ? (
        <>
          <circle className="eye-glow" cx="-14" cy="-4" r="11" filter={`url(#${glow})`} />
          <circle className="eye-glow" cx="14" cy="-4" r="11" filter={`url(#${glow})`} />
          <circle className="eye" cx="-14" cy="-4" r="8.5" />
          <circle className="eye" cx="14" cy="-4" r="8.5" />
          <ellipse className="iris" cx={-13 + look} cy="-4" rx="3.4" ry="6" />
          <ellipse className="iris" cx={15 + look} cy="-4" rx="3.4" ry="6" />
          <circle className="glint" cx={-15 + look} cy="-7" r="1.8" />
          <circle className="glint" cx={13 + look} cy="-7" r="1.8" />
        </>
      ) : (
        <path className="line" d={eyes === "happy" ? "M-21-2q7-8 14 0M7-2q7-8 14 0" : "M-21-4q7 6 14 0M7-4q7 6 14 0"} />
      )}
      <path className="nose" d="M-5 7h10l-5 6z" />
      <path className="line" d="M0 13q-4 6-9 3M0 13q4 6 9 3" />
      <path className="whisker" d="M-24 9-50 4M-24 14-50 18M24 9 50 4M24 14 50 18" />
    </g>
  );
}

/** Rotate around a point in the drawing's own coordinates (a hip, the root of the tail). */
function pivot(x: number, y: number): React.CSSProperties {
  return { transformBox: "view-box", transformOrigin: `${x}px ${y}px` };
}

/** A leg as a thick rounded stroke with an outline, ending in a white sock. */
function Leg({ x1, y1, x2, y2, far = false, up = false, className = "" }: {
  x1: number; y1: number; x2: number; y2: number; far?: boolean; up?: boolean; className?: string;
}) {
  const d = `M${x1} ${y1}L${x2} ${y2}`;
  return (
    <g className={`leg ${className}`} style={pivot(x1, y1)}>
      <path className="limb-o" d={d} />
      <path className={far ? "limb far" : "limb"} d={d} />
      {up ? <circle className="paw" cx={x2} cy={y2} r="11" />  /* a paw in the air: round toe beans */
        : <ellipse className="paw" cx={x2 + 3} cy={y2 + 3} rx="12" ry="6.5" />}
    </g>
  );
}

/** Half a tail: a short stub with a rounded end (Kostüm's is about half the usual length), from (x1, y1) at
 *  the body to (x2, y2). */
function Stub({ x1, y1, x2, y2, className = "" }: { x1: number; y1: number; x2: number; y2: number; className?: string }) {
  const d = `M${x1} ${y1}L${x2} ${y2}`;
  return (
    <g className={`stub ${className}`} style={pivot(x1, y1)}>
      <path className="tail-o" d={d} />
      <path className="tail" d={d} />
    </g>
  );
}

function Body({ cx, cy, rx, ry, belly }: { cx: number; cy: number; rx: number; ry: number; belly: string }) {
  const clip = useId();
  return (
    <>
      <defs><clipPath id={clip}><ellipse cx={cx} cy={cy} rx={rx} ry={ry} /></clipPath></defs>
      <ellipse className="fur" cx={cx} cy={cy} rx={rx} ry={ry} />
      <path className="white" clipPath={`url(#${clip})`} d={belly} />
      <ellipse className="outline" cx={cx} cy={cy} rx={rx} ry={ry} />
    </>
  );
}

function Mouse() {
  return (
    <svg className="kitty mouse" viewBox="0 0 90 60">
      <path className="mouse-tail" d="M18 40C4 40 2 28 8 22" />
      <g className="mouse-run">
        <path className="limb-thin" d="M30 46l-4 8M50 46l4 8" />
        <ellipse className="mouse-body" cx="40" cy="36" rx="24" ry="15" />
        <circle className="mouse-ear" cx="56" cy="20" r="9" />
        <path className="mouse-body" d="M56 26c10 2 20 6 24 12-6 3-16 4-24 2z" />
        <circle className="iris" cx="66" cy="31" r="2.6" />
        <circle className="nose" cx="80" cy="38" r="3" />
        <path className="whisker thin" d="M76 36l10-5M76 39l11 1" />
      </g>
    </svg>
  );
}

/** Kostüm at a gallop, facing right (flip the element to run left). */
function Runner() {
  return (
    <svg className="kitty runner-cat" viewBox="0 0 260 170">
      <Leg x1={92} y1={122} x2={98} y2={152} far className="leg-a" />
      <Leg x1={150} y1={122} x2={156} y2={152} far className="leg-b" />
      <Stub x1={58} y1={92} x2={36} y2={72} className="wag" />
      <Body cx={118} cy={102} rx={66} ry={42} belly="M60 114c30 22 96 24 126 0v60H60z" />
      {/* white chest under the chin */}
      <path className="white" d="M164 86c14 4 20 20 18 34-10 6-22 6-30 0 0-14 4-28 12-34z" />
      <Leg x1={74} y1={126} x2={68} y2={154} className="leg-b" />
      <Leg x1={164} y1={126} x2={170} y2={154} className="leg-a" />
      <g transform="translate(196 70) rotate(6)"><Head /></g>
    </svg>
  );
}

function Fly() {
  return (
    <g className="fly"><g transform="scale(1.5)">
      <g transform="rotate(-25)"><ellipse className="wing" cx="-3" cy="-6" rx="6" ry="3.6" /></g>
      <g transform="rotate(25)"><ellipse className="wing" cx="3" cy="-6" rx="6" ry="3.6" /></g>
      <ellipse className="fly-body" cx="0" cy="0" rx="6" ry="4.2" />
      <circle className="fly-eye" cx="5" cy="-1" r="1.8" />
    </g></g>
  );
}

/** Running after a mouse along the bottom of the box (used on the feeds page). */
export function CatChase() {
  return (
    <div className="cat-scene chase" aria-hidden="true">
      <div className="chase-runner">
        <Runner />
        <Mouse />
      </div>
    </div>
  );
}

/** An easter egg for the site's own domain page (/domain/cat-egory.org, and the API's, api.cat-egory.org): Kostüm
 *  and his friends play round the edges of the window. Along the bottom he chases the mouse to the right, then the
 *  red dot of a laser pointer leads him back to the left; now and then he peeks in from the right edge; the fly from
 *  the radar page loops over the top. A fixed layer under the header that never takes a click; not shown when the visitor prefers reduced motion,
 *  nor in print (globals.css, "playground"). */
export function CatPlayground() {
  return (
    <div className="cat-scene turf" aria-hidden="true">
      <div className="turf-run turf-chase">
        <Runner />
        <Mouse />
      </div>
      <div className="turf-run turf-laser">
        <span className="laser-dot" />
        <div className="turf-flip"><Runner /></div>
      </div>
      <div className="turf-peek">
        <svg className="kitty" viewBox="0 0 120 130">
          {/* the shoulder runs on behind the edge of the window; a front paw rests on it */}
          <ellipse className="fur" cx="104" cy="100" rx="36" ry="28" />
          <g className="peek-head" transform="translate(64 58) rotate(-22)"><Head look={-3} /></g>
          <ellipse className="paw" cx="80" cy="118" rx="13" ry="8" transform="rotate(-8 80 118)" />
        </svg>
      </div>
      <svg className="kitty turf-fly" viewBox="-20 -20 40 40"><g className="turf-fly-path"><Fly /></g></svg>
    </div>
  );
}

/** Lying on its back, rolling from side to side to be petted (used on the about page). */
export function CatRoll() {
  return (
    <div className="cat-scene roll" aria-hidden="true">
      <svg className="kitty" viewBox="0 0 280 170">
        <text className="heart h1" x="120" y="34">♥</text>
        <text className="heart h2" x="170" y="26">♥</text>
        <g className="roller">
          <Stub x1={208} y1={118} x2={234} y2={128} className="wag" />
          <Leg x1={108} y1={94} x2={96} y2={60} up className="paw-wiggle" />
          <Leg x1={128} y1={88} x2={134} y2={56} up className="paw-wiggle late" />
          <Leg x1={176} y1={90} x2={184} y2={58} up className="paw-wiggle" />
          <Leg x1={194} y1={98} x2={212} y2={70} up className="paw-wiggle late" />
          {/* belly up: the white belly is on top */}
          <Body cx={150} cy={118} rx={70} ry={36} belly="M94 106a56 21 0 1 0 112 0a56 21 0 1 0-112 0z" />
          <g transform="translate(70 116) rotate(-28)"><Head eyes="happy" /></g>
        </g>
      </svg>
    </div>
  );
}

/** Curled up asleep, breathing slowly (used on the categories page). */
export function CatNap() {
  return (
    <div className="cat-scene nap" aria-hidden="true">
      <svg className="kitty" viewBox="0 0 280 170">
        <text className="zzz z1" x="214" y="52">z</text>
        <text className="zzz z2" x="230" y="34">z</text>
        <text className="zzz z3" x="248" y="18">Z</text>
        <g className="breathe">
          <Stub x1={52} y1={132} x2={28} y2={146} />
          <Body cx={124} cy={118} rx={80} ry={42} belly="M52 140c40 20 120 20 150 0v30H52z" />
          <ellipse className="paw" cx="168" cy="152" rx="14" ry="8" />
          <ellipse className="paw" cx="194" cy="154" rx="14" ry="8" />
          <g transform="translate(186 118) rotate(10)"><Head eyes="asleep" /></g>
        </g>
      </svg>
    </div>
  );
}

/** Sitting up, waiting politely, the half tail flicking (used on the submit page). */
export function CatSit() {
  return (
    <div className="cat-scene sit" aria-hidden="true">
      <svg className="kitty" viewBox="0 0 200 210">
        <Stub x1={60} y1={176} x2={32} y2={162} className="flick" />
        <Body cx={100} cy={150} rx={56} ry={50} belly="M70 110c10-10 50-10 60 0 10 30 6 70-30 92-36-22-40-62-30-92z" />
        <ellipse className="paw" cx="80" cy="198" rx="13" ry="8" />
        <ellipse className="paw" cx="120" cy="198" rx="13" ry="8" />
        <g className="tilt" transform="translate(100 74)"><g className="tilt-inner"><Head /></g></g>
      </svg>
    </div>
  );
}

/** Sitting by a clipboard, ticking the rows off with a pencil: two right, one wrong (used on the accuracy page).
 *  The marks are drawn one after another; without motion they are simply there. */
export function CatCheck() {
  return (
    <div className="cat-scene check" aria-hidden="true">
      <svg className="kitty" viewBox="0 0 250 210">
        <Stub x1={46} y1={178} x2={20} y2={164} className="flick" />
        <Body cx={86} cy={152} rx={54} ry={48} belly="M58 112c10-10 46-10 56 0 10 30 6 68-28 90-34-22-38-60-28-90z" />
        <ellipse className="paw" cx="68" cy="198" rx="13" ry="8" />
        <ellipse className="paw" cx="104" cy="198" rx="13" ry="8" />
        <g transform="rotate(-5 196 148)">
          <rect className="board" x="150" y="86" width="92" height="118" rx="8" />
          <rect className="paper" x="158" y="98" width="76" height="100" rx="3" />
          <rect className="clip" x="180" y="80" width="32" height="14" rx="4" />
          <path className="row-line" d="M166 118h28M166 146h28M166 174h28" />
          <path className="mark tick t1" d="M204 116l6 6 12-14" />
          <path className="mark tick t2" d="M204 144l6 6 12-14" />
          <path className="mark cross t3" d="M206 164l14 14M220 164l-14 14" />
        </g>
        <g className="writer">
          <Leg x1={112} y1={130} x2={170} y2={160} up />
          <path className="pencil" d="M176 152l22-30" />
          <path className="pencil-tip" d="M172 158l4-6" />
        </g>
        <g className="tilt" transform="translate(84 76)"><g className="tilt-inner"><g transform="rotate(8)"><Head look={2} /></g></g></g>
      </svg>
    </div>
  );
}


/** A fly buzzing round a little radar screen; Kostüm sits beside it, eyes on the fly, and swats at it every few
 *  seconds, always a moment too late (used on the radar page). Without motion the fly simply hovers. */
export function CatHunt() {
  return (
    <div className="cat-scene hunt" aria-hidden="true">
      <svg className="kitty" viewBox="0 0 260 210">
        <g className="radar">
          <circle className="radar-ring" cx="196" cy="74" r="30" />
          <circle className="radar-ring" cx="196" cy="74" r="56" />
          <path className="radar-cross" d="M196 18v112M140 74h112" />
          <g className="radar-sweep"><path d="M196 74L196 18A56 56 0 0 1 244 46Z" /></g>
        </g>
        <Stub x1={46} y1={178} x2={20} y2={164} className="flick" />
        <Body cx={86} cy={152} rx={54} ry={48} belly="M58 112c10-10 46-10 56 0 10 30 6 68-28 90-34-22-38-60-28-90z" />
        <ellipse className="paw" cx="68" cy="198" rx="13" ry="8" />
        <ellipse className="paw" cx="104" cy="198" rx="13" ry="8" />
        <Leg x1={112} y1={130} x2={160} y2={96} up className="swat" />
        <g className="watcher" transform="translate(84 76)"><g className="watch-inner"><g transform="rotate(6)"><Head look={2} /></g></g></g>
        <g className="fly-path"><Fly /></g>
      </svg>
    </div>
  );
}
