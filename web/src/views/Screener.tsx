// Screener: filters across the securities stored on this computer. Every cell is a record that
// opens its source; a cell that cannot be computed says why instead of showing a number.
import { useMemo, useState } from "react";
import type { ViewProps } from "../App";
import { post, useGet, withAsOf } from "../api";
import { ErrorBox, Num, Panel, Skeleton } from "../components/bits";
import { byUnit, date } from "../format";
import { useApp } from "../state";
import type { Rec } from "../types";

interface Column { key: string; label: string; fmt: string; help?: string }
interface Row { subject: string; name: string; sector: string | null; country: string | null; cells: Record<string, Rec | null>; missing: Record<string, string> }
interface Payload { columns: Column[]; rows: Row[]; note: string }
interface Cond { column: string; op: ">" | "<"; value: number }
interface Screen { name: string; versions: { version: number; conditions: Cond[]; saved_at: string }[] }

/** What the user types for a column: percent for fractions, billions for market cap. */
function scale(fmt: string): { factor: number; unit: string } {
  if (fmt === "pct") return { factor: 100, unit: "%" };
  if (fmt === "big") return { factor: 1e-9, unit: "bn" };
  return { factor: 1, unit: "" };
}

export function Screener(_: ViewProps) {
  const { lang, asOf, go, say } = useApp();
  const data = useGet<Payload>(withAsOf("/api/screener", asOf));
  const saved = useGet<Screen[]>("/api/screens");
  const [conds, setConds] = useState<Cond[]>([]);
  const [col, setCol] = useState("pe");
  const [op, setOp] = useState<">" | "<">("<");
  const [val, setVal] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 }>({ key: "subject", dir: 1 });
  const [name, setName] = useState("");
  const [loaded, setLoaded] = useState<string | null>(null);

  const cols = data.data?.columns ?? [];
  const colBy = Object.fromEntries(cols.map((c) => [c.key, c]));

  const rows = useMemo(() => {
    const all = data.data?.rows ?? [];
    const kept = all.filter((r) => conds.every((c) => {
      const cell = r.cells[c.column];
      if (!cell || cell.value == null) return false;
      const v = cell.value * scale(colBy[c.column]?.fmt ?? "").factor;
      return c.op === ">" ? v > c.value : v < c.value;
    }));
    const key = sort.key;
    return [...kept].sort((a, b) => {
      if (key === "subject") return a.subject.localeCompare(b.subject) * sort.dir;
      const x = a.cells[key]?.value, y = b.cells[key]?.value;
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (x - y) * sort.dir;
    });
  }, [data.data, conds, sort, colBy]);

  const addCond = (e: React.FormEvent) => {
    e.preventDefault();
    const n = Number(val.replace(",", "."));
    if (!Number.isFinite(n)) { say("Type a number."); return; }
    setConds([...conds, { column: col, op, value: n }]);
    setVal("");
  };
  const condText = (c: Cond) => `${colBy[c.column]?.label ?? c.column} ${c.op} ${c.value}${scale(colBy[c.column]?.fmt ?? "").unit ? " " + scale(colBy[c.column]?.fmt ?? "").unit : ""}`;
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const s = await post<Screen>("/api/screens", { name, conditions: conds });
      say(`Screen "${s.name}" saved as version ${s.versions[s.versions.length - 1].version}.`);
      setLoaded(s.name);
      saved.reload();
    } catch (x) { say((x as Error).message); }
  };
  const load = (s: Screen) => {
    setConds(s.versions[s.versions.length - 1].conditions);
    setName(s.name);
    setLoaded(s.name);
  };
  const remove = async (s: Screen) => {
    try { await post("/api/screens/delete", { name: s.name }); say(`Screen "${s.name}" removed.`); saved.reload(); } catch (x) { say((x as Error).message); }
  };
  const sortBy = (key: string) => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : key === "subject" ? 1 : -1 }));
  const ariaSort = (key: string) => (sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none");

  return (
    <div className="grid g-sec">
      <Panel title="Screener" id="screen" className="span-all"
        note={<>Research, not advice. {data.data?.note} Percentages are typed as percent (10 means 10%), market cap in billions.</>}>
        <form className="panel-b form-grid" onSubmit={addCond} aria-label="Add a condition">
          <label className="field">Column
            <select value={col} onChange={(e) => setCol(e.target.value)}>
              {cols.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
          </label>
          <label className="field">Is
            <select value={op} onChange={(e) => setOp(e.target.value as ">" | "<")}>
              <option value=">">greater than</option>
              <option value="<">less than</option>
            </select>
          </label>
          <label className="field">Value{scale(colBy[col]?.fmt ?? "").unit ? ` (${scale(colBy[col]?.fmt ?? "").unit})` : ""}
            <input id="screen-value" className="n" inputMode="decimal" value={val} onChange={(e) => setVal(e.target.value)} required pattern="-?[0-9]+([.,][0-9]+)?" />
          </label>
          <button className="btn" type="submit" style={{ alignSelf: "end" }}>Add condition</button>
        </form>
        {conds.length ? (
          <div className="panel-b chips" style={{ paddingTop: 0 }}>
            {conds.map((c, i) => (
              <button key={i} type="button" className="cond-chip" onClick={() => setConds(conds.filter((_, j) => j !== i))} aria-label={`Remove condition ${condText(c)}`}>
                <span className="mono">{condText(c)}</span> <span aria-hidden="true">✕</span>
              </button>
            ))}
            <button type="button" className="linklike small" onClick={() => { setConds([]); setLoaded(null); }}>Clear all</button>
          </div>
        ) : null}
        <ErrorBox error={data.error} onRetry={data.reload} />
        {data.data ? (
          data.data.rows.length ? (
            <div className="scroll-x">
              <table className="t">
                <caption className="sr-only">{rows.length} of {data.data.rows.length} stored securities match.</caption>
                <thead>
                  <tr>
                    <th aria-sort={ariaSort("subject")}><button type="button" className="th-sort" onClick={() => sortBy("subject")}>Ticker</button></th>
                    {cols.map((c) => (
                      <th key={c.key} className="r" aria-sort={ariaSort(c.key)} title={c.help}>
                        <button type="button" className="th-sort" onClick={() => sortBy(c.key)}>{c.label}{sort.key === c.key ? (sort.dir === 1 ? " ↑" : " ↓") : ""}</button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.subject}>
                      <td>
                        <button type="button" className="linklike mono" onClick={() => go("security", r.subject)}>{r.subject}</button>
                        <div className="small muted" style={{ maxWidth: 220, whiteSpace: "normal" }}>{r.name}</div>
                      </td>
                      {cols.map((c) => {
                        const cell = r.cells[c.key];
                        return (
                          <td key={c.key} className="r">
                            {cell && cell.value != null
                              ? <Num rec={cell} text={byUnit(lang, cell.value, cell.unit)} label={`${r.subject} ${c.label}`} signTone={c.key.startsWith("ret_") || c.key === "revenue_growth"} />
                              : <span className="muted" title={r.missing[c.key] ?? "Not stored"}>·<span className="sr-only">{r.missing[c.key] ?? "Not stored"}</span></span>}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              {!rows.length ? <div className="empty">No stored security meets every condition.</div> : null}
            </div>
          ) : <div className="empty">Nothing stored yet. Open a ticker and refresh it to add it here.</div>
        ) : data.loading ? <Skeleton rows={6} /> : null}
        <div className="panel-note mono small">{data.data ? `${rows.length} of ${data.data.rows.length} match` : ""}</div>
      </Panel>

      <Panel title="Saved screens" id="screens" note="Saving under the same name keeps the earlier versions.">
        {saved.data ? (saved.data.length ? (
          <ul className="list">
            {saved.data.map((s) => {
              const v = s.versions[s.versions.length - 1];
              return (
                <li key={s.name} className="alert-row" style={{ gridTemplateColumns: "1fr auto auto" }}>
                  <span><span className="t">{s.name}{loaded === s.name ? " (shown)" : ""}</span><span className="d"> · version {v.version}, {date(lang, v.saved_at)} · {v.conditions.length} conditions</span></span>
                  <button type="button" className="btn sm" onClick={() => load(s)} aria-label={`Load screen ${s.name}`}>Load</button>
                  <button type="button" className="btn sm" onClick={() => remove(s)} aria-label={`Remove screen ${s.name}`}>Remove</button>
                </li>
              );
            })}
          </ul>
        ) : <div className="empty">No saved screens yet.</div>) : <Skeleton rows={2} />}
        <form className="panel-b form-grid" onSubmit={save} aria-label="Save this screen" style={{ borderTop: "1px solid var(--line)" }}>
          <label className="field">Name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} />
          </label>
          <button className="btn" type="submit" disabled={!conds.length} style={{ alignSelf: "end" }}>Save screen</button>
        </form>
      </Panel>
    </div>
  );
}
