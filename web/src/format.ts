import type { Lang } from "./i18n";

const loc = (l: Lang) => (l === "es" ? "es-AR" : "en-US");
const cache = new Map<string, Intl.NumberFormat>();

function nf(l: Lang, opts: Intl.NumberFormatOptions): Intl.NumberFormat {
  const k = l + JSON.stringify(opts);
  let f = cache.get(k);
  if (!f) {
    f = new Intl.NumberFormat(loc(l), opts);
    cache.set(k, f);
  }
  return f;
}

export const MINUS = "\u2212";

function signed(s: string, v: number, sign: boolean): string {
  const body = s.replace(/^-/, "");
  if (!/[1-9]/.test(body)) return body; // rounds to zero: no sign
  if (v < 0) return MINUS + body;
  if (sign && v > 0) return "+" + body;
  return body;
}

/** Plain number with a fixed number of decimals. */
export function num(l: Lang, v: number | null | undefined, digits = 2, sign = false): string {
  if (v == null || !Number.isFinite(v)) return "n/a";
  return signed(nf(l, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v), v, sign);
}

/** A fraction shown as a percent: 0.0123 becomes 1.23%. */
export function pct(l: Lang, v: number | null | undefined, digits = 2, sign = false): string {
  if (v == null || !Number.isFinite(v)) return "n/a";
  return signed(nf(l, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v * 100), v, sign) + "%";
}

/** Large money in millions or billions, e.g. 4,084.4 M. */
export function big(l: Lang, v: number | null | undefined, sign = false): string {
  if (v == null || !Number.isFinite(v)) return "n/a";
  const a = Math.abs(v);
  if (a >= 1e12) return signed(nf(l, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v / 1e12), v, sign) + (l === "es" ? " billones" : " T");
  if (a >= 1e9) return signed(nf(l, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v / 1e9), v, sign) + (l === "es" ? " mil M" : " B");
  if (a >= 1e6) return signed(nf(l, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(v / 1e6), v, sign) + " M";
  return num(l, v, 0, sign);
}

/** Format a stored value by the unit it carries. */
export function byUnit(l: Lang, v: number | null | undefined, unit: string, sign = false): string {
  if (v == null) return "n/a";
  const u = (unit || "").toLowerCase();
  if (u === "fraction") return pct(l, v, 2, sign);
  if (u === "%" || u === "percent") return num(l, v, 2, sign) + "%";
  if (u === "shares") return big(l, v, sign) + (l === "es" ? " acc." : " sh");
  if (u === "ratio" || u === "x") return num(l, v, 1, sign) + "×";
  if (Math.abs(v) >= 1e6) return big(l, v, sign);
  return num(l, v, 2, sign);
}

/** Strip tile formats from the server: index, pct (a percent number), pct1, num, usd, ars. */
export function byFmt(l: Lang, v: number | null | undefined, fmt: string): string {
  if (v == null) return "n/a";
  switch (fmt) {
    case "pct": return num(l, v, 2) + "%";
    case "pct1": return num(l, v, 1) + "%";
    case "index": return num(l, v, 2);
    case "ars": return num(l, v, 2);
    case "usd": return num(l, v, 2);
    default: return num(l, v, 2);
  }
}

const MONTH_ONLY = /^\d{4}-\d{2}$/;

function monthOnly(l: Lang, iso: string): string {
  return new Intl.DateTimeFormat(loc(l), { year: "numeric", month: "short", timeZone: "UTC" }).format(new Date(iso + "-15T12:00:00Z"));
}

export function date(l: Lang, iso: string | null | undefined, withTime = false): string {
  if (!iso) return "n/a";
  if (MONTH_ONLY.test(iso)) return monthOnly(l, iso);
  const d = new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(loc(l), withTime
    ? { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC", timeZoneName: "short" }
    : { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" }).format(d);
}

export function shortDate(l: Lang, iso: string): string {
  if (MONTH_ONLY.test(iso)) return monthOnly(l, iso);
  const d = new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(loc(l), { month: "short", day: "numeric", timeZone: "UTC" }).format(d);
}

export function tone(v: number | null | undefined): "up" | "down" | "flat" {
  if (v == null || Math.abs(v) < 1e-12) return "flat";
  return v > 0 ? "up" : "down";
}

export function monthYear(l: Lang, iso: string): string {
  const d = new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(loc(l), { month: "short", year: "2-digit", timeZone: "UTC" }).format(d);
}
