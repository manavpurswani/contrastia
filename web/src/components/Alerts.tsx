// Alerts: rules the user writes about market data ("blue more than 10% above wholesale").
// They are checked on the stored data each time the morning screen loads; nothing is sent anywhere.
import { useState } from "react";
import { post, useGet, withAsOf } from "../api";
import { date } from "../format";
import { useApp } from "../state";
import { ErrorBox, Panel, Skeleton } from "./bits";

export interface AlertItem {
  id: string; subject: string; field: string; kind: string; threshold: number; against: string | null; text: string;
  created_at: string; fired: boolean; detail: string; record: { period: string } | null;
}

export interface SubjectOption { subject: string; field: string; label: string }

const KINDS: { v: string; en: string; es: string; unit: string }[] = [
  { v: "above", en: "is above", es: "está por encima de", unit: "" },
  { v: "below", en: "is below", es: "está por debajo de", unit: "" },
  { v: "move_pct", en: "moves at least, in %", es: "se mueve al menos, en %", unit: "%" },
  { v: "move_abs", en: "moves at least, in units", es: "se mueve al menos, en unidades", unit: "" },
  { v: "gap_above", en: "is above another by at least, in %", es: "supera a otro por al menos, en %", unit: "%" },
];

export function AlertsPanel({ subjects, onChange }: { subjects: SubjectOption[]; onChange?: () => void }) {
  const { lang, asOf, say, ticker } = useApp();
  const es = lang === "es";
  const list = useGet<AlertItem[]>(withAsOf("/api/alerts", asOf));
  const [subject, setSubject] = useState("");
  const [kind, setKind] = useState("above");
  const [threshold, setThreshold] = useState("");
  const [against, setAgainst] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const options = [...subjects];
  if (ticker && !options.some((o) => o.subject === ticker)) options.push({ subject: ticker, field: "", label: ticker });

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    const subj = subject.trim().toUpperCase();
    const known = options.find((o) => o.subject === subj);
    setBusy(true);
    try {
      await post("/api/alerts", { subject: subj, field: known?.field || undefined, kind, threshold: threshold.replace(",", "."), against: kind === "gap_above" ? against.trim().toUpperCase() : undefined });
      setThreshold("");
      say(es ? "Alerta guardada." : "Alert saved.");
      list.reload();
      onChange?.();
    } catch (x) {
      setErr((x as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (a: AlertItem) => {
    try {
      await post(`/api/alerts/${encodeURIComponent(a.id)}/delete`, {});
      say(es ? "Alerta borrada." : "Alert removed.");
      list.reload();
      onChange?.();
    } catch (x) {
      say((x as Error).message);
    }
  };

  return (
    <Panel title={es ? "Alertas" : "Alerts"} id="alerts" className="span-all"
      note={es ? "Se revisan sobre los datos guardados cada vez que abrís esta pantalla. Nada sale de esta computadora." : "Checked against stored data each time this screen loads. Nothing leaves this computer."}>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {list.data ? (
        list.data.length ? (
          <ul className="list">
            {list.data.map((a) => (
              <li key={a.id} className="alert-row">
                <span className={`dot ${a.fired ? "warn" : ""}`} aria-hidden="true" />
                <span>
                  <span className="t">{a.text}</span>
                  <span className="d"> · {a.fired ? (es ? "se cumple" : "met") : (es ? "no se cumple" : "not met")}{a.detail ? `: ${a.detail}` : ""}{a.record ? ` · ${date(lang, a.record.period)}` : ""}</span>
                </span>
                <button type="button" className="btn sm" onClick={() => remove(a)} aria-label={`${es ? "Borrar alerta" : "Remove alert"}: ${a.text}`}>{es ? "Borrar" : "Remove"}</button>
              </li>
            ))}
          </ul>
        ) : <div className="empty">{es ? "Todavía no hay alertas." : "No alerts yet."}</div>
      ) : list.loading ? <Skeleton rows={3} /> : null}

      <form className="panel-b form-grid alert-form" onSubmit={add} aria-label={es ? "Nueva alerta" : "New alert"}>
        <datalist id="alert-subjects">
          {options.map((o) => <option key={o.subject + o.field} value={o.subject}>{o.label}</option>)}
        </datalist>
        <label className="field">
          {es ? "Serie o ticker" : "Series or ticker"}
          <input id="alert-subject" className="n" list="alert-subjects" value={subject} onChange={(e) => setSubject(e.target.value)} required maxLength={40} placeholder="AR:USD_BLUE" autoComplete="off" spellCheck={false} />
        </label>
        <label className="field">
          {es ? "Condición" : "Condition"}
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => <option key={k.v} value={k.v}>{es ? k.es : k.en}</option>)}
          </select>
        </label>
        <label className="field">
          {es ? "Valor" : "Value"}{KINDS.find((k) => k.v === kind)?.unit ? " (%)" : ""}
          <input className="n" inputMode="decimal" value={threshold} onChange={(e) => setThreshold(e.target.value)} required pattern="-?[0-9]+([.,][0-9]+)?" placeholder="10" />
        </label>
        {kind === "gap_above" ? (
          <label className="field">
            {es ? "Comparado con" : "Compared with"}
            <input className="n" list="alert-subjects" value={against} onChange={(e) => setAgainst(e.target.value)} required maxLength={40} placeholder="AR:USD_WHOLESALE" autoComplete="off" spellCheck={false} />
          </label>
        ) : null}
        <button className="btn primary" type="submit" disabled={busy} style={{ alignSelf: "end" }}>{busy ? "…" : es ? "Agregar alerta" : "Add alert"}</button>
        {err ? <div className="err" role="alert" style={{ gridColumn: "1 / -1" }}>{err}</div> : null}
      </form>
    </Panel>
  );
}
