import type { ReactNode } from "react";
import type { ApiError } from "../api";
import { byUnit, tone } from "../format";
import { useApp } from "../state";
import type { Rec } from "../types";

/** Status badge. Fresh numbers get no badge: the screen stays quiet unless something needs a look. */
export function Badge({ status, always = false }: { status?: string | null; always?: boolean }) {
  const { t } = useApp();
  if (!status || (!always && (status === "fresh" || status === "sample"))) return null;
  return (
    <span className={`badge b-${status}`} title={t.statusHelp[status] ?? ""}>
      {t.status[status] ?? status.replace("_", " ")}
    </span>
  );
}

/**
 * A number that opens its provenance card. Every number from the server carries a record id,
 * so every one of them is a button. Enter or click opens the card.
 */
export function Num({ rec, text, signTone = false, className = "", label, showBadge = true }: {
  rec: Rec | null | undefined;
  text?: string;
  signTone?: boolean;
  className?: string;
  label?: string;
  showBadge?: boolean;
}) {
  const { lang, t, openProv, prov } = useApp();
  if (!rec || rec.value == null) {
    return <span className="num missing-v" title={rec?.note ?? t.statusHelp.missing}>{t.missing}</span>;
  }
  const shown = text ?? byUnit(lang, rec.value, rec.unit);
  const tn = signTone ? tone(rec.value) : "";
  const st = String(rec.status);
  const badge = showBadge && st !== "fresh" && st !== "sample" ? (t.status[st] ?? st) : "";
  return (
    <button
      type="button"
      className={`num ${tn} ${className}`}
      aria-expanded={prov === rec.id}
      onClick={() => openProv(rec.id)}
    >
      {label ? <span className="sr-only">{label}: </span> : null}
      <span>{shown}</span>
      {badge ? <Badge status={st} /> : null}
      <span className="sr-only">. {t.provider}: {rec.provider || "see card"}. {t.provenance}.</span>
    </button>
  );
}

export function Panel({ title, actions, children, className = "", note, id }: {
  title: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; note?: ReactNode; id?: string;
}) {
  return (
    <section className={`panel ${className}`} aria-labelledby={id ? id + "-h" : undefined}>
      <div className="panel-h">
        <h2 id={id ? id + "-h" : undefined}>{title}</h2>
        <span className="sp" />
        {actions}
      </div>
      {children}
      {note ? <div className="panel-note">{note}</div> : null}
    </section>
  );
}

/** Skeleton shaped like rows of the content that is on its way. */
export function Skeleton({ rows = 5, widths }: { rows?: number; widths?: string[] }) {
  const { t } = useApp();
  return (
    <div className="skel-rows" role="status" aria-label={t.loading}>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skel" style={{ width: widths?.[i % widths.length] ?? `${90 - ((i * 17) % 40)}%` }} />
      ))}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: ApiError | null; onRetry?: () => void }) {
  const { t } = useApp();
  if (!error) return null;
  return (
    <div className="err" role="alert">
      <span>{error.status === 0 ? t.serverDown : error.message}</span>
      {onRetry ? <button className="btn sm" type="button" onClick={onRetry}>{t.retry}</button> : null}
    </div>
  );
}

export function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: { v: T; l: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.v} type="button" aria-pressed={value === o.v} onClick={() => onChange(o.v)}>{o.l}</button>
      ))}
    </div>
  );
}

export function Spark({ values, w = 64, h = 18 }: { values: number[]; w?: number; h?: number }) {
  if (!values || values.length < 2) return <svg className="spark" width={w} height={h} aria-hidden="true" />;
  const lo = Math.min(...values), hi = Math.max(...values);
  const span = hi - lo || 1;
  const d = values.map((v, i) => `${i ? "L" : "M"}${((i / (values.length - 1)) * w).toFixed(1)},${(h - 1 - ((v - lo) / span) * (h - 2)).toFixed(1)}`).join("");
  return <svg className="spark" width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true"><path d={d} /></svg>;
}
