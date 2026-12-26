import { Fragment, useEffect, useState } from "react";
import type { ViewProps } from "../App";
import { ApiError, get, post, useGet, withAsOf } from "../api";
import { ErrorBox, Num, Panel, Seg, Skeleton } from "../components/bits";
import { LineChart } from "../components/LineChart";
import { date, num, pct, tone } from "../format";
import { useApp } from "../state";
import type { BookSummary } from "./Morning";

interface BookDetail {
  book: { id: string; name: string; starting_notional: number; currency: string; created_at: string };
  mandate: { benchmark: string; limits: Record<string, number | boolean>; costs: { bps: number; source: string } };
  valuation: BookSummary["valuation"] & { as_of: string | null };
  trades: { id: string; created_at: string; subject: string; side: string; quantity: number; thesis_id: string | null; status: string; reason: string | null; fill_period: string | null; fill_price: number | null; fill_record: string | null; cost: number | null }[];
  analytics: {
    observations: number; window: { start: string; end: string } | null; twr: number | null; volatility: number | null; downside_deviation: number | null;
    max_drawdown: { depth: number; peak: string; trough: string; recovery: string | null } | null; warning: string | null;
    benchmark: { id: string; return: number | null; note: string } | null; beta: number | null;
    attribution: { market: number; picks: number; costs: number; note: string } | null;
    stress: { case: string; loss: number }[]; risk_contribution: Record<string, number>;
    exposure: { sector: Record<string, number>; country: Record<string, number>; currency: Record<string, number> };
    formulas: Record<string, string>;
  };
  golive: { text: string; locked: boolean; locked_at: string | null; intact: boolean } | null;
  curve: [string, number][];
}
interface Check { rule: string; ok: boolean; message: string }
interface Entry { id: string; kind: string; title: string; subject: string | null; created_at: string }

const LIMIT_LABEL: Record<string, string> = {
  max_position_pct: "Largest position", max_sector_pct: "Largest sector", max_drawdown_pct: "Drawdown pause",
  loss_review_pct: "Loss that needs a review", cooling_off_hours: "Wait after a thesis (hours)", max_input_age_days: "Oldest price allowed (days)", allow_short: "Short selling",
};

function Ticket({ book, onDone }: { book: string; onDone: () => void }) {
  const { trade, setTrade, ticker, say } = useApp();
  const [subject, setSubject] = useState(trade?.subject || ticker || "");
  const [side, setSide] = useState<"buy" | "sell">(trade?.side ?? "buy");
  const [qty, setQty] = useState(trade?.quantity ? String(trade.quantity) : "");
  const [thesis, setThesis] = useState("");
  const [theses, setTheses] = useState<Entry[]>([]);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { if (trade) { setSubject(trade.subject); setSide(trade.side); setQty(trade.quantity ? String(trade.quantity) : ""); setTrade(null); } }, [trade, setTrade]);
  useEffect(() => {
    if (!subject) { setTheses([]); return; }
    get<{ entries: Entry[] }>(`/api/journal?kind=thesis&subject=${encodeURIComponent(subject)}`).then((r) => {
      setTheses(r.entries);
      if (r.entries[0]) setThesis((cur) => cur || r.entries[0].id);
    }).catch(() => setTheses([]));
  }, [subject]);
  useEffect(() => {
    setConfirm(false);
    const q = Number(qty);
    if (!subject || !(q > 0)) { setChecks(null); return; }
    const h = window.setTimeout(() => {
      get<Check[]>(`/api/books/${book}/checks?subject=${encodeURIComponent(subject)}&side=${side}&quantity=${q}${thesis ? `&thesis_id=${thesis}` : ""}`)
        .then(setChecks).catch((e: ApiError) => setErr(e.message));
    }, 200);
    return () => window.clearTimeout(h);
  }, [subject, side, qty, thesis, book]);

  const blocked = checks?.some((c) => !c.ok) ?? true;
  const submit = async () => {
    if (!confirm) { setConfirm(true); return; }
    setBusy(true); setErr(null);
    try {
      await post(`/api/books/${book}/trades`, { subject, side, quantity: Number(qty), thesis_id: thesis || null });
      say(`Paper ${side} of ${qty} ${subject} logged. It fills at the first close after today.`);
      setQty(""); setConfirm(false); onDone();
    } catch (e) {
      const d = (e as ApiError).detail as { message?: string } | undefined;
      setErr(d?.message ?? (e as Error).message);
    } finally { setBusy(false); }
  };

  return (
    <Panel title="Paper ticket" id="ticket" note="Fills at the first close after the day it is logged, with the mandate's costs. No order goes anywhere: there is no broker connection in this program.">
      <form className="panel-b" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <div className="form-grid">
          <label className="field">Ticker<input className="n" value={subject} onChange={(e) => setSubject(e.target.value.toUpperCase().replace(/[^A-Z0-9.\-]/g, ""))} maxLength={12} required /></label>
          <div className="field">Side<Seg label="Side" value={side} options={[{ v: "buy", l: "Buy" }, { v: "sell", l: "Sell" }]} onChange={setSide} /></div>
          <label className="field">Quantity<input className="n" inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value.replace(",", "."))} required /></label>
          <label className="field">Thesis
            <select value={thesis} onChange={(e) => setThesis(e.target.value)}>
              <option value="">None</option>
              {theses.map((x) => <option key={x.id} value={x.id}>{x.title.slice(0, 60)}</option>)}
            </select>
          </label>
        </div>
        {checks ? (
          <ul className="checks" aria-live="polite">
            {checks.map((c) => <li key={c.rule}><span className={c.ok ? "ok" : "no"} aria-hidden="true">{c.ok ? "✓" : "✕"}</span><span><span className="sr-only">{c.ok ? "Passes" : "Blocks"}: </span>{c.message}</span></li>)}
          </ul>
        ) : <p className="small muted">Enter a ticker and quantity to see the mandate checks.</p>}
        {err ? <div className="err" role="alert" style={{ padding: "8px 0" }}>{err}</div> : null}
        <div style={{ display: "flex", gap: 8, marginTop: 10, alignItems: "center" }}>
          <button className="btn primary" type="submit" disabled={busy || blocked}>{confirm ? `Confirm paper ${side} of ${qty} ${subject}` : "Log paper trade"}</button>
          {confirm ? <button className="btn" type="button" onClick={() => setConfirm(false)}>Back</button> : null}
          {blocked && checks ? <span className="small muted">Fix the checks marked ✕ first.</span> : null}
        </div>
      </form>
    </Panel>
  );
}

export function Portfolio(_: ViewProps) {
  const { asOf, lang, go, t, narrow } = useApp();
  const list = useGet<BookSummary[]>("/api/books");
  const [book, setBook] = useState("personal");
  const d = useGet<BookDetail>(withAsOf(`/api/books/${book}`, asOf));
  const b = d.data;
  const a = b?.analytics;

  return (
    <div className="grid g-sec">
      <section className="panel span-all">
        <div className="sec-head">
          <h1>{b?.book.name ?? t.booksTitle}</h1>
          {list.data && list.data.length > 1 ? <Seg label="Book" value={book} options={list.data.map((x) => ({ v: x.id, l: x.id }))} onChange={setBook} /> : null}
          {b ? <span className="small muted">Started {date(lang, b.book.created_at)} with {num(lang, b.book.starting_notional, 0)} {b.book.currency}. The starting amount is fixed: no top-ups.</span> : null}
        </div>
        <ErrorBox error={d.error} onRetry={d.reload} />
        {b ? (
          <div className="stats">
            <div className="stat"><div className="l">{t.equity}</div><div className="v n">{num(lang, b.valuation.equity, 0)}</div></div>
            <div className="stat"><div className="l">{t.cash}</div><div className="v n">{num(lang, b.valuation.cash, 0)}</div></div>
            <div className="stat"><div className="l">Time-weighted return</div><div className={`v n ${tone(a?.twr)}`}>{pct(lang, a?.twr, 2, true)}</div></div>
            <div className="stat"><div className="l">Benchmark ({b.mandate.benchmark})</div><div className={`v n ${tone(a?.benchmark?.return)}`}>{pct(lang, a?.benchmark?.return, 2, true)}</div></div>
            <div className="stat"><div className="l">{t.drawdown}</div><div className={`v n ${tone(b.valuation.drawdown)}`}>{pct(lang, b.valuation.drawdown, 1)}</div></div>
            <div className="stat"><div className="l">{t.costs}</div><div className="v n">{num(lang, b.valuation.costs_paid, 2)}</div></div>
          </div>
        ) : <Skeleton rows={2} />}
      </section>

      <Panel title="Equity curve" id="curve" note={a?.warning ?? (a?.benchmark?.note)}>
        <div className="panel-b">
          {b && b.curve.length > 1 ? <LineChart points={b.curve.map(([p, v]) => ({ period: p, value: v, id: "" }))} label={`${b.book.name} equity`} digits={0} height={220} /> : <div className="empty">No filled trades yet.</div>}
        </div>
      </Panel>

      {narrow ? null : <Ticket book={book} onDone={d.reload} />}

      <Panel title={t.positions} id="pos" className="span-all">
        {b?.valuation.positions.length ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>Ticker</th><th className="r">{t.qty}</th><th className="r">{t.price}</th><th className="r">{t.value}</th><th className="r">Cost basis</th><th className="r">{t.ret}</th><th className="r">{t.weight}</th><th className="r">Risk share</th><th>Sector</th></tr></thead>
              <tbody>
                {b.valuation.positions.map((p) => (
                  <tr key={p.subject}>
                    <td><button type="button" className="linklike mono" onClick={() => go("security", p.subject)}>{p.subject}</button></td>
                    <td className="r mono">{num(lang, p.quantity, 0)}</td>
                    <td className="r"><Num rec={{ id: p.price_record, value: p.price, unit: "", period: "", provider: "", status: p.price_status, retrieved_at: "", known_at: "" }} text={num(lang, p.price, 2)} label={`${p.subject} price`} /></td>
                    <td className="r mono">{num(lang, p.value, 0)}</td>
                    <td className="r mono">{num(lang, (p as unknown as { cost_basis: number }).cost_basis, 0)}</td>
                    <td className={`r mono ${tone(p.return)}`}>{pct(lang, p.return, 1, true)}</td>
                    <td className="r mono">{pct(lang, p.weight, 1)}</td>
                    <td className="r mono">{a?.risk_contribution[p.subject] != null ? pct(lang, a.risk_contribution[p.subject], 0) : "n/a"}</td>
                    <td>{p.sector}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No open positions.</div>}
      </Panel>

      <Panel title="Risk and attribution" id="risk" note={a ? `${a.observations} daily observations${a.window ? `, ${a.window.start} to ${a.window.end}` : ""}. ${a.attribution?.note ?? ""}` : undefined}>
        {a ? (
          <div className="stats">
            <div className="stat"><div className="l">Volatility (annual)</div><div className="v n" title={a.formulas["volatility@1"]}>{pct(lang, a.volatility, 1)}</div></div>
            <div className="stat"><div className="l">Downside deviation</div><div className="v n" title={a.formulas["downside@1"]}>{pct(lang, a.downside_deviation, 1)}</div></div>
            <div className="stat"><div className="l">Max drawdown</div><div className="v n" title={a.formulas["max_drawdown@1"]}>{pct(lang, a.max_drawdown?.depth, 1)}</div><div className="small muted mono">{a.max_drawdown ? `${a.max_drawdown.peak} → ${a.max_drawdown.trough}` : ""}</div></div>
            <div className="stat"><div className="l">Beta</div><div className="v n" title={a.formulas["beta@1"]}>{num(lang, a.beta, 2)}</div></div>
            <div className="stat"><div className="l">From the market</div><div className={`v n ${tone(a.attribution?.market)}`}>{pct(lang, a.attribution?.market, 2, true)}</div></div>
            <div className="stat"><div className="l">From picks</div><div className={`v n ${tone(a.attribution?.picks)}`}>{pct(lang, a.attribution?.picks, 2, true)}</div></div>
            <div className="stat"><div className="l">From costs</div><div className={`v n ${tone(a.attribution?.costs)}`}>{pct(lang, a.attribution?.costs, 2, true)}</div></div>
            {a.stress.map((s) => <div className="stat" key={s.case}><div className="l">{s.case}</div><div className={`v n ${tone(-s.loss)}`}>{pct(lang, -s.loss, 2, true)}</div></div>)}
          </div>
        ) : <Skeleton rows={4} />}
        {a ? (
          <details className="panel-b"><summary className="small">Formulas</summary>
            <dl className="kv" style={{ marginTop: 8 }}>{Object.entries(a.formulas).map(([k, v]) => <Fragment key={k}><dt className="mono small">{k}</dt><dd className="small">{v}</dd></Fragment>)}</dl>
          </details>
        ) : null}
      </Panel>

      <Panel title="Mandate" id="mandate" note={b ? `Costs: ${b.mandate.costs.bps} bps a trade (${b.mandate.costs.source}).` : undefined}>
        {b ? (
          <dl className="kv panel-b">
            {Object.entries(b.mandate.limits).map(([k, v]) => <Fragment key={k}><dt>{LIMIT_LABEL[k] ?? k}</dt><dd className="mono">{typeof v === "boolean" ? (v ? "allowed" : "not allowed") : k.endsWith("_pct") ? `${v}%` : String(v)}</dd></Fragment>)}
          </dl>
        ) : <Skeleton rows={5} />}
        {b?.golive ? (
          <div className="panel-b" style={{ borderTop: "1px solid var(--line)" }}>
            <div className="small muted">Go-live criteria {b.golive.locked ? `(locked ${date(lang, b.golive.locked_at)}${b.golive.intact ? ", unchanged" : ", CHANGED after locking"})` : "(not locked yet)"}</div>
            <pre className="small" style={{ whiteSpace: "pre-wrap", fontFamily: "var(--font-sans)", margin: "6px 0 0" }}>{b.golive.text}</pre>
          </div>
        ) : null}
      </Panel>

      <Panel title="Trades" id="trades" className="span-all" note="Trades are never deleted. A mistake is fixed with an opposite trade and a journal note.">
        {b?.trades.length ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>Logged</th><th>Ticker</th><th>Side</th><th className="r">{t.qty}</th><th>Status</th><th>Fill day</th><th className="r">Fill price</th><th className="r">Cost</th></tr></thead>
              <tbody>
                {[...b.trades].reverse().map((x) => (
                  <tr key={x.id}>
                    <td className="mono">{date(lang, x.created_at)}</td>
                    <td className="mono">{x.subject}</td>
                    <td>{x.side}</td>
                    <td className="r mono">{num(lang, x.quantity, 0)}</td>
                    <td>{x.status}{x.reason ? ` · ${x.reason}` : ""}</td>
                    <td className="mono">{x.fill_period ?? "next close"}</td>
                    <td className="r">{x.fill_record && x.fill_price != null ? <Num rec={{ id: x.fill_record, value: x.fill_price, unit: "", period: x.fill_period ?? "", provider: "", status: "fresh", retrieved_at: "", known_at: "" }} text={num(lang, x.fill_price, 2)} label="Fill price" /> : "n/a"}</td>
                    <td className="r mono">{x.cost != null ? num(lang, x.cost, 2) : "n/a"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No trades yet.</div>}
      </Panel>
    </div>
  );
}
