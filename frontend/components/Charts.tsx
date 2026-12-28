"use client";
import { useEffect, useId, useRef, useState } from "react";
import { intl } from "@/lib/i18n";
import { useLocale } from "./LocaleProvider";

// The admin panel's charts: plain SVG, no library, drawn at their real width in pixels, so the text keeps its size on a
// phone and on a wide screen alike. Two series colours (globals.css --series-a/-b), text always in text colours, and
// every chart either labels its values or stands beside a table of them.

export type Series = { name: string; tone: "a" | "b"; values: (number | null)[] };
type Tip = (i: number) => React.ReactNode;
const PAD = { l: 48, r: 18, t: 14, b: 28 };

/** The element's width, kept up to date; a guess until it is measured. */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const seen = new ResizeObserver(([e]) => setWidth(Math.max(240, Math.round(e.contentRect.width))));
    seen.observe(ref.current);
    return () => seen.disconnect();
  }, []);
  return [ref, width];
}

export function usePct() {
  const locale = useLocale();
  return (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? "–"
    : new Intl.NumberFormat(intl(locale), { style: "percent", maximumFractionDigits: digits }).format(v));
}

/** Round steps from 0 up to at least ``max``, about four of them. */
export function ticks(max: number): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, ([1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) ?? 10) * mag);
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

/** Which x positions get a label: as many as fit, always the last, never two on top of each other. */
function labelled(n: number, width: number): Set<number> {
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(width / 76))));
  const at = Array.from({ length: n }, (_, i) => i).filter((i) => i % every === 0);
  if (at[at.length - 1] !== n - 1) {
    if (n - 1 - at[at.length - 1] < every) at.pop();
    at.push(n - 1);
  }
  return new Set(at);
}

const anchor = (i: number, n: number) => (i === n - 1 && n > 1 ? "end" : "middle");

function Tooltip({ x, width, children }: { x: number; width: number; children: React.ReactNode }) {
  return <div className={`chart-tip ${x > width / 2 ? "left" : "right"}`} style={{ left: x }}>{children}</div>;
}

export function Legend({ series, partial }: { series: { name: string; tone: "a" | "b" }[]; partial?: string }) {
  return (
    <div className="chart-legend">
      {series.map((s) => <span key={s.name}><i className={`key key-${s.tone}`} aria-hidden="true" />{s.name}</span>)}
      {partial && <span><i className="key key-running" aria-hidden="true" />{partial}</span>}
    </div>
  );
}

/** Lines over time. ``share``: the values are shares (0–1) on a percent scale that starts at a round number under the
 *  lowest one; else counts from zero, the first series softly filled. ``partial``: the last point is still growing
 *  (today). A gap in the data is a gap in the line. */
export function LineChart({ labels, series, tip, label, marks = [], height = 240, share = false, partial = false }: {
  labels: string[]; series: Series[]; tip: Tip; label: string; marks?: { at: number; text: string }[]; height?: number;
  share?: boolean; partial?: boolean;
}) {
  const [box, width] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const fill = useId();
  const locale = useLocale();
  const pct = usePct();
  const n = labels.length;
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const low = share ? Math.min(0.75, Math.floor(Math.min(1, ...all) * 4) / 4) : 0;
  const step = low >= 0.75 ? 5 : low >= 0.5 ? 10 : 25;  // percent; whole numbers, so 0.1 + 0.2 stays 30
  const scale = share ? Array.from({ length: Math.round((100 - low * 100) / step) + 1 }, (_, i) => (low * 100 + i * step) / 100)
    : ticks(Math.max(0, ...all));
  const high = scale[scale.length - 1];
  const top = PAD.t + (marks.length ? 16 : 0), bottom = height - PAD.b, right = width - PAD.r;
  const x = (i: number) => (n === 1 ? (PAD.l + right) / 2 : PAD.l + (i * (right - PAD.l)) / (n - 1));
  const y = (v: number) => bottom - ((v - low) / (high - low || 1)) * (bottom - top);
  const shown = labelled(n, right - PAD.l);
  const near = (e: React.PointerEvent<SVGSVGElement>) => {
    const at = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setHover(Math.max(0, Math.min(n - 1, Math.round(((at - PAD.l) / (right - PAD.l || 1)) * (n - 1)))));
  };
  return (
    <div className="chart" ref={box} onPointerLeave={() => setHover(null)}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} onPointerMove={near} onPointerDown={near}>
        <defs><linearGradient id={fill} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--series-a)" stopOpacity=".24" /><stop offset="1" stopColor="var(--series-a)" stopOpacity="0" />
        </linearGradient></defs>
        {scale.map((v) => (
          <g key={v}><line className="grid" x1={PAD.l} x2={right} y1={y(v)} y2={y(v)} />
            <text className="axis" x={PAD.l - 10} y={y(v) + 4} textAnchor="end">{share ? pct(v) : v.toLocaleString(intl(locale))}</text></g>))}
        {labels.map((l, i) => shown.has(i) && <text key={i} className="axis" x={x(i)} y={height - 8} textAnchor={anchor(i, n)}>{l}</text>)}
        {marks.map((m, k) => {
          const end = x(m.at) > width - 90;
          const crowded = k > 0 && x(m.at) - x(marks[k - 1].at) < 80;  // its line is enough; the tip names the model
          return (
            <g key={m.at}><line className="mark-line" x1={x(m.at)} x2={x(m.at)} y1={PAD.t} y2={bottom} />
              {!crowded && <text className="axis" x={x(m.at) + (end ? -5 : 5)} y={PAD.t + 6} textAnchor={end ? "end" : "start"}>{m.text}</text>}</g>);
        })}
        {hover !== null && <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={top} y2={bottom} />}
        {series.map((s, si) => {
          const runs: [number, number][][] = [];
          s.values.forEach((v, i) => {
            if (v === null) return;
            if (i === 0 || s.values[i - 1] === null) runs.push([]);
            runs[runs.length - 1].push([x(i), y(v)]);
          });
          const growing = partial && s.values[n - 1] !== null && n > 1 && s.values[n - 2] !== null;
          return (
            <g key={s.name} className={`series-${s.tone}`}>
              {!share && si === 0 && runs.map((r, k) => r.length > 1 && (
                <path key={k} fill={`url(#${fill})`} d={`M${r[0][0]},${bottom}L${r.map((p) => p.join(",")).join("L")}L${r[r.length - 1][0]},${bottom}Z`} />))}
              {runs.map((r, k) => {
                const solid = growing && k === runs.length - 1 ? r.slice(0, -1) : r;
                return solid.length > 1 && <polyline key={k} className="line" points={solid.map((p) => p.join(",")).join(" ")} />;
              })}
              {growing && <line className="line running" x1={x(n - 2)} y1={y(s.values[n - 2] as number)} x2={x(n - 1)} y2={y(s.values[n - 1] as number)} />}
              {runs.map((r, k) => (r.length === 1 ? r : k === runs.length - 1 ? [r[r.length - 1]] : []).map(([a, b]) => (
                <circle key={`${k}-${a}`} className={growing ? "dot hollow" : "dot"} cx={a} cy={b} r={4.5} />)))}
              {hover !== null && s.values[hover] !== null && <circle className="dot" cx={x(hover)} cy={y(s.values[hover] as number)} r={5} />}
            </g>);
        })}
      </svg>
      {hover !== null && <Tooltip x={x(hover)} width={width}>{tip(hover)}</Tooltip>}
    </div>
  );
}

/** One series of counts as columns from zero. */
export function Columns({ labels, values, tip, label, height = 170 }: {
  labels: string[]; values: number[]; tip: Tip; label: string; height?: number;
}) {
  const [box, width] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const locale = useLocale();
  const n = labels.length, right = width - PAD.r, bottom = height - PAD.b;
  const scale = ticks(Math.max(0, ...values)), high = scale[scale.length - 1];
  const slot = (right - PAD.l) / n, bw = Math.min(26, Math.max(2, slot - 3));
  const cx = (i: number) => PAD.l + slot * i + slot / 2;
  const y = (v: number) => bottom - (v / high) * (bottom - PAD.t);
  const shown = labelled(n, right - PAD.l);
  return (
    <div className="chart" ref={box} onPointerLeave={() => setHover(null)}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
        {scale.map((v) => (
          <g key={v}><line className="grid" x1={PAD.l} x2={right} y1={y(v)} y2={y(v)} />
            <text className="axis" x={PAD.l - 10} y={y(v) + 4} textAnchor="end">{v.toLocaleString(intl(locale))}</text></g>))}
        {labels.map((l, i) => shown.has(i) && <text key={i} className="axis" x={cx(i)} y={height - 8} textAnchor="middle">{l}</text>)}
        {values.map((v, i) => {
          if (!v) return null;
          const h = bottom - y(v), r = Math.min(4, h, bw / 2), a = cx(i) - bw / 2, b = cx(i) + bw / 2;
          return <path key={i} className={`column${hover === i ? " on" : ""}`}
                       d={`M${a},${bottom}V${bottom - h + r}Q${a},${bottom - h} ${a + r},${bottom - h}H${b - r}Q${b},${bottom - h} ${b},${bottom - h + r}V${bottom}Z`} />;
        })}
        {labels.map((_, i) => <rect key={i} className="hit" x={PAD.l + slot * i} y={PAD.t} width={slot} height={bottom - PAD.t}
                                    onPointerEnter={() => setHover(i)} onPointerDown={() => setHover(i)} />)}
      </svg>
      {hover !== null && <Tooltip x={cx(hover)} width={width}>{tip(hover)}</Tooltip>}
    </div>
  );
}

/** A share as a ring with its number in the middle. ``goal``: a tick where it has to get to. */
export function Ring({ value, text, label, goal, tone = "a", size = 104 }: {
  value: number | null; text: string; label: string; goal?: number; tone?: "a" | "ok" | "n"; size?: number;
}) {
  const w = size > 80 ? 9 : 7, r = (size - w) / 2 - 2, c = 2 * Math.PI * r, mid = size / 2;
  const v = Math.max(0, Math.min(1, value ?? 0));
  const at = (goal ?? 0) * 2 * Math.PI - Math.PI / 2;
  return (
    <span className="ring" style={{ width: size, height: size }} role="img" aria-label={`${label}: ${text}`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle className="ring-track" cx={mid} cy={mid} r={r} strokeWidth={w} />
        {v > 0 && <circle className={`ring-fill ${tone}`} cx={mid} cy={mid} r={r} strokeWidth={w} strokeDasharray={`${v * c} ${c}`}
                          transform={`rotate(-90 ${mid} ${mid})`} />}
        {goal !== undefined && goal < 1 && <line className="ring-goal" x1={mid + Math.cos(at) * (r - w / 2 - 2)} y1={mid + Math.sin(at) * (r - w / 2 - 2)}
                                                x2={mid + Math.cos(at) * (r + w / 2 + 2)} y2={mid + Math.sin(at) * (r + w / 2 + 2)} />}
      </svg>
      <b aria-hidden="true" style={{ fontSize: size > 80 ? 22 : 15 }}>{text}</b>
    </span>
  );
}

/** The course of the last days as a bare line, for beside a number that says what it is. */
function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const w = 108, h = 34, max = Math.max(1, ...values);
  const p = values.map((v, i) => [2 + (i * (w - 8)) / (values.length - 1), h - 4 - (v / max) * (h - 8)]);
  return (
    <svg className="spark" width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
      <path className="spark-area" d={`M${p[0][0]},${h}L${p.map((q) => q.join(",")).join("L")}L${p[p.length - 1][0]},${h}Z`} />
      <polyline points={p.map((q) => q.join(",")).join(" ")} />
      <circle cx={p[p.length - 1][0]} cy={p[p.length - 1][1]} r={3} />
    </svg>
  );
}

/** One figure: what it is, the number, one line of context, and its course or a ring beside it. */
export function Stat({ label, value, sub, spark, ring }: {
  label: string; value: React.ReactNode; sub?: React.ReactNode; spark?: number[]; ring?: React.ReactNode;
}) {
  return (
    <div className={`panel stat${ring ? " with-ring" : ""}`}>
      {ring}
      <div className="stat-text">
        <div className="stat-label">{label}</div>
        {value !== null && <div className="stat-value">{value}{spark && <Spark values={spark} />}</div>}
        {sub && <div className="stat-sub">{sub}</div>}
      </div>
    </div>
  );
}

/** A ranked list with a bar behind each number; the longest is the first. ``limit``: the rest behind a button. */
export function BarRows({ rows, more, limit = 10, full = false }: {
  rows: { key: string; name: React.ReactNode; value: number; text?: string; note?: React.ReactNode }[]; more?: (n: number) => string; limit?: number;
  full?: boolean;  // the values are shares of 1, not amounts to compare with the longest
}) {
  const [all, setAll] = useState(false);
  const locale = useLocale();
  const max = full ? 1 : Math.max(1, ...rows.map((r) => r.value));
  return (<>
    <ul className="bar-rows">
      {(all ? rows : rows.slice(0, limit)).map((r) => (
        <li key={r.key}>
          <span className="bar-name">{r.name}</span>
          <span className="bar-value">{r.text ?? r.value.toLocaleString(intl(locale))}{r.note && <small>{r.note}</small>}</span>
          <span className="bar-track" aria-hidden="true"><span style={{ width: `${(r.value / max) * 100}%` }} /></span>
        </li>))}
    </ul>
    {!all && rows.length > limit && more && <button type="button" className="secondary btn-sm" onClick={() => setAll(true)}>{more(rows.length)}</button>}
  </>);
}

/** Parts of a whole as one bar, with its legend and numbers under it. */
export function Split({ parts }: { parts: { key: string; name: string; value: number; tone: string }[] }) {
  const locale = useLocale();
  const some = parts.filter((p) => p.value > 0);
  return (
    <div className="split-chart">
      {some.length > 0 && <div className="split" aria-hidden="true">{some.map((p) => <span key={p.key} className={`tone-${p.tone}`} style={{ flexGrow: p.value }} />)}</div>}
      <ul>{parts.map((p) => <li key={p.key}><i className={`tone-${p.tone}`} aria-hidden="true" />{p.name} <b>{p.value.toLocaleString(intl(locale))}</b></li>)}</ul>
    </div>
  );
}
