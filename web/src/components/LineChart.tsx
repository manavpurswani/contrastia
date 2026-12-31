import { useEffect, useMemo, useRef, useState } from "react";
import { monthYear, num, shortDate } from "../format";
import { useApp } from "../state";

export interface Pt { period: string; value: number; id: string; status?: string }

/**
 * A plain SVG line chart, drawn here so no third-party chart logo or licence comes with it.
 * Keyboard: focus the chart, Left and Right move the cursor, Home and End jump, Enter opens
 * the provenance card of the point under the cursor.
 */
export interface ChartEvent { period: string; label: string }

export function LineChart({ points, compare, flags = [], events = [], height = 260, label, digits = 2 }: {
  points: Pt[]; compare?: Pt[]; flags?: string[]; events?: ChartEvent[]; height?: number; label: string; digits?: number;
}) {
  const { lang, openProv } = useApp();
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(800);
  const [cur, setCur] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.floor(e.contentRect.width))));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);

  const pad = { l: 8, r: 58, t: 10, b: 22 };
  const geo = useMemo(() => {
    if (points.length < 2) return null;
    const all = points.map((p) => p.value).concat((compare ?? []).map((p) => p.value));
    let lo = Math.min(...all), hi = Math.max(...all);
    const m = (hi - lo) * 0.06 || Math.abs(hi) * 0.01 || 1;
    lo -= m; hi += m;
    const iw = w - pad.l - pad.r, ih = height - pad.t - pad.b;
    const idx = new Map(points.map((p, i) => [p.period, i]));
    const x = (i: number) => pad.l + (i / (points.length - 1)) * iw;
    const y = (v: number) => pad.t + (1 - (v - lo) / (hi - lo)) * ih;
    const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
    const path2 = (compare ?? []).filter((p) => idx.has(p.period)).map((p, i) => `${i ? "L" : "M"}${x(idx.get(p.period)!).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
    const ticks = Array.from({ length: 5 }, (_, k) => lo + ((hi - lo) * (k + 0.5)) / 5);
    const xt = Array.from({ length: Math.min(6, points.length) }, (_, k) => Math.round((k * (points.length - 1)) / Math.max(1, Math.min(6, points.length) - 1)));
    const days = (Date.parse(points[points.length - 1].period) - Date.parse(points[0].period)) / 864e5;
    // each event sits on the first trading day on or after its date, inside the drawn range
    const marks = new Map<number, string[]>();
    for (const ev of events) {
      if (ev.period < points[0].period || ev.period > points[points.length - 1].period) continue;
      const i = points.findIndex((p) => p.period >= ev.period);
      if (i >= 0) marks.set(i, [...(marks.get(i) ?? []), ev.label]);
    }
    return { x, y, path, path2, ticks, xt, idx, marks, long: days > 300 };
  }, [points, compare, events, w, height]);

  if (!geo) return <div className="empty">{label}: not enough points to draw.</div>;
  const c = cur == null ? null : points[Math.max(0, Math.min(points.length - 1, cur))];
  const last = points[points.length - 1];

  const onKey = (e: React.KeyboardEvent) => {
    const n = points.length;
    const i = cur ?? n - 1;
    if (e.key === "ArrowLeft") { setCur(Math.max(0, i - (e.shiftKey ? 20 : 1))); e.preventDefault(); }
    else if (e.key === "ArrowRight") { setCur(Math.min(n - 1, i + (e.shiftKey ? 20 : 1))); e.preventDefault(); }
    else if (e.key === "Home") { setCur(0); e.preventDefault(); }
    else if (e.key === "End") { setCur(n - 1); e.preventDefault(); }
    else if ((e.key === "Enter" || e.key === " ") && (c ?? last).id) { openProv((c ?? last).id); e.preventDefault(); }
  };
  const onMove = (e: React.PointerEvent) => {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect();
    const fx = (e.clientX - r.left - pad.l) / (r.width - pad.l - pad.r);
    setCur(Math.round(Math.max(0, Math.min(1, fx)) * (points.length - 1)));
  };
  const shown = c ?? last;
  const shownMarks = geo.marks.get(c ? Math.max(0, Math.min(points.length - 1, cur!)) : points.length - 1);

  return (
    <div className="chart" ref={box}>
      <div
        tabIndex={0}
        role="img"
        aria-label={`${label}. ${points.length} points from ${points[0].period} to ${last.period}. Last ${num(lang, last.value, digits)}.${geo.marks.size ? ` ${geo.marks.size} filing dates marked.` : ""} Use Left and Right to read values, Enter for the source.`}
        onKeyDown={onKey}
        onBlur={() => setCur(null)}
      >
        <svg height={height} viewBox={`0 0 ${w} ${height}`} onPointerMove={onMove} onPointerLeave={() => setCur(null)} onClick={() => shown.id && openProv(shown.id)} style={{ cursor: "crosshair" }}>
          <g className="grid">{geo.ticks.map((v) => <line key={v} x1={pad.l} x2={w - pad.r} y1={geo.y(v)} y2={geo.y(v)} />)}</g>
          <g className="axis">
            {geo.ticks.map((v) => <text key={v} x={w - pad.r + 6} y={geo.y(v) + 3}>{num(lang, v, digits)}</text>)}
            {geo.xt.map((i) => <text key={i} x={geo.x(i)} y={height - 5} textAnchor={i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"}>{geo.long ? monthYear(lang, points[i].period) : shortDate(lang, points[i].period)}</text>)}
          </g>
          {geo.path2 ? <path className="line2" d={geo.path2} /> : null}
          <path className="line" d={geo.path} />
          <g className="events">{[...geo.marks.entries()].map(([i, ls]) => (
            <path key={i} className="event" d={`M${geo.x(i).toFixed(1)},${height - pad.b} l-4,-7 l8,0 z`}><title>{ls.join(", ")}</title></path>
          ))}</g>
          {flags.map((p) => geo.idx.has(p) ? <circle key={p} className="flag" cx={geo.x(geo.idx.get(p)!)} cy={geo.y(points[geo.idx.get(p)!].value)} r={3.5} /> : null)}
          {c ? (
            <g>
              <line x1={geo.x(cur!)} x2={geo.x(cur!)} y1={pad.t} y2={height - pad.b} stroke="var(--line-strong)" />
              <circle cx={geo.x(cur!)} cy={geo.y(c.value)} r={3.5} fill="var(--surface)" stroke="var(--ink)" />
            </g>
          ) : null}
        </svg>
      </div>
      <div className="tip mono" style={{ left: 8 }} aria-live="polite">
        {shortDate(lang, shown.period)} {shown.period.slice(0, 4)} · {num(lang, shown.value, digits)}
        {shown.status && shown.status !== "fresh" && shown.status !== "sample" ? ` · ${shown.status}` : ""}
        {shownMarks ? ` · ${shownMarks.join(", ")}` : ""}
      </div>
    </div>
  );
}
