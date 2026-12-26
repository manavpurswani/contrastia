import { useEffect, useState } from "react";
import type { ViewProps } from "../App";
import { post, useGet, withAsOf } from "../api";
import { ErrorBox, Panel, Skeleton } from "../components/bits";
import { big, num, pct, tone } from "../format";
import { useApp } from "../state";

interface Inputs { base_revenue: number; growth: number[]; margin: number[]; tax_rate: number; reinvestment: number[]; wacc: number; terminal_growth: number; net_debt: number; shares: number; price: number | null }
interface Defaults { subject: string; inputs?: Inputs; sources?: Record<string, { text: string; inputs: string[] }>; unit?: string; missing?: string }
interface Result {
  years: { year: number; revenue: number; ebit: number; nopat: number; reinvestment: number; fcff: number; discount_factor: number; pv: number }[];
  pv_explicit: number; terminal_value: number; pv_terminal: number; enterprise_value: number; equity_value: number; per_share: number;
  terminal_share: number; upside: number | null; warnings: string[]; implied_growth: number | null;
  sensitivity: { wacc: number[]; terminal_growth: number[]; per_share: (number | null)[][] }; formula_text: string;
}

type ArrKey = "growth" | "margin" | "reinvestment";
type PctKey = "wacc" | "terminal_growth" | "tax_rate";

function PctInput({ value, onChange, label, readOnly }: { value: number; onChange: (v: number) => void; label: string; readOnly?: boolean }) {
  const [txt, setTxt] = useState((value * 100).toFixed(2));
  useEffect(() => { setTxt((value * 100).toFixed(2)); }, [value]);
  return (
    <input className="n" inputMode="decimal" aria-label={label} value={txt} readOnly={readOnly}
      onChange={(e) => { setTxt(e.target.value); const v = Number(e.target.value.replace(",", ".")); if (Number.isFinite(v)) onChange(v / 100); }}
      style={{ width: "100%", textAlign: "right" }} />
  );
}

export function Valuation({ status }: ViewProps) {
  const { ticker, asOf, lang, openProv, t, narrow } = useApp();
  const tk = ticker ?? "";
  const d = useGet<Defaults>(tk ? withAsOf(`/api/dcf/${encodeURIComponent(tk)}`, asOf) : null);
  const [inp, setInp] = useState<Inputs | null>(null);
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { if (d.data?.inputs) setInp(d.data.inputs); else setInp(null); }, [d.data]);

  useEffect(() => {
    if (!inp || !tk) return;
    const h = window.setTimeout(() => {
      post<Result>(`/api/dcf/${encodeURIComponent(tk)}`, inp).then((r) => { setRes(r); setErr(null); }).catch((e: Error) => setErr(e.message));
    }, 220);
    return () => window.clearTimeout(h);
  }, [inp, tk]);

  if (!tk) return <Panel title={t.views.valuation}><div className="empty">Type a ticker first: press any letter.</div></Panel>;
  if (d.error) return <Panel title={t.views.valuation}><ErrorBox error={d.error} onRetry={d.reload} /></Panel>;
  if (d.data?.missing) return <Panel title={`${tk} valuation`}><div className="empty">{d.data.missing} {status?.sample ? "" : "Fetch the company's filings from the Security view first."}</div></Panel>;
  if (!inp || !d.data?.sources) return <Panel title={`${tk} valuation`}><Skeleton rows={8} /></Panel>;

  const src = d.data.sources;
  const unit = d.data.unit ?? "";
  const setArr = (k: ArrKey, i: number, v: number) => setInp({ ...inp, [k]: inp[k].map((x, j) => (j === i ? v : x)) });
  const setPct = (k: PctKey, v: number) => setInp({ ...inp, [k]: v });
  const Source = ({ k }: { k: string }) => {
    const s = src[k];
    if (!s) return null;
    return s.inputs.length
      ? <button type="button" className="linklike small" onClick={() => openProv(s.inputs[0])} title="Open the first input's source">{s.text}</button>
      : <span className="small" style={{ color: "var(--warn)" }}>{s.text}</span>;
  };

  const sens = res?.sensitivity;
  const mid = sens ? Math.floor(sens.wacc.length / 2) : 0;

  return (
    <div className="grid g-sec">
      <Panel title={`${tk} discounted cash flow`} id="dcf-in"
        actions={<button className="btn sm" type="button" onClick={() => d.data?.inputs && setInp(d.data.inputs)}>Reset to sourced defaults</button>}
        note="Defaults come from filed numbers; open a source to see the records. Yellow means a placeholder you should replace with your own view. This is a model of your assumptions, not a price target.">
        <div className="panel-b scroll-x">
          <table className="t" style={{ minWidth: 520 }}>
            <thead><tr><th>Per year</th>{inp.growth.map((_, i) => <th key={i} className="r">Year {i + 1}</th>)}<th>Source</th></tr></thead>
            <tbody>
              {([["growth", "Revenue growth %"], ["margin", "Operating margin %"], ["reinvestment", "Reinvestment % of NOPAT"]] as [ArrKey, string][]).map(([k, l]) => (
                <tr key={k}>
                  <th scope="row" style={{ fontWeight: 400, color: "var(--ink)", position: "static" }}>{l}</th>
                  {inp[k].map((v, i) => <td key={i} className="r" style={{ minWidth: 78 }}><PctInput value={v} label={`${l}, year ${i + 1}`} onChange={(x) => setArr(k, i, x)} readOnly={narrow} /></td>)}
                  <td style={{ whiteSpace: "normal", minWidth: 160 }}><Source k={k} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="form-grid" style={{ marginTop: 12 }}>
            {([["wacc", "Discount rate (WACC) %"], ["terminal_growth", "Terminal growth %"], ["tax_rate", "Tax rate %"]] as [PctKey, string][]).map(([k, l]) => (
              <label key={k} className="field">{l}<PctInput value={inp[k]} label={l} onChange={(x) => setPct(k, x)} readOnly={narrow} /><Source k={k} /></label>
            ))}
            <div className="field">Base revenue<span className="mono" style={{ color: "var(--ink)" }}>{big(lang, inp.base_revenue)} {unit}</span><Source k="base_revenue" /></div>
            <div className="field">Net debt<span className="mono" style={{ color: "var(--ink)" }}>{big(lang, inp.net_debt)} {unit}</span><Source k="net_debt" /></div>
            <div className="field">Shares<span className="mono" style={{ color: "var(--ink)" }}>{big(lang, inp.shares)}</span><Source k="shares" /></div>
            <div className="field">Price<span className="mono" style={{ color: "var(--ink)" }}>{inp.price != null ? num(lang, inp.price, 2) : "n/a"}</span><Source k="price" /></div>
          </div>
        </div>
      </Panel>

      <Panel title="Result" id="dcf-out" note={res ? `Formula dcf@1. ${res.warnings.length ? "" : "No warnings."}` : undefined}>
        {err ? <div className="err" role="alert">{err}</div> : null}
        {res ? (
          <>
            <div className="stats">
              <div className="stat"><div className="l">Value per share</div><div className="v n">{num(lang, res.per_share, 2)}</div></div>
              <div className="stat"><div className="l">Last price</div><div className="v n">{inp.price != null ? num(lang, inp.price, 2) : "n/a"}</div></div>
              <div className="stat"><div className="l">Difference</div><div className={`v n ${tone(res.upside)}`}>{pct(lang, res.upside, 1, true)}</div></div>
              <div className="stat"><div className="l">Growth the price implies</div><div className="v n">{res.implied_growth != null ? pct(lang, res.implied_growth, 1) : "n/a"}</div></div>
              <div className="stat"><div className="l">Enterprise value</div><div className="v n">{big(lang, res.enterprise_value)}</div></div>
              <div className="stat"><div className="l">From terminal value</div><div className="v n">{pct(lang, res.terminal_share, 0)}</div></div>
            </div>
            {res.warnings.length ? <div className="panel-b"><ul className="checks" style={{ marginTop: 0 }}>{res.warnings.map((w) => <li key={w}><span className="no" aria-hidden="true">!</span>{w}</li>)}</ul></div> : null}
            {sens ? (
              <div className="panel-b scroll-x" style={{ borderTop: "1px solid var(--line)" }}>
                <div className="small muted" style={{ marginBottom: 6 }}>Value per share by discount rate (rows) and terminal growth (columns). Outlined: your inputs.</div>
                <table className="t sens">
                  <thead><tr><th>WACC \ g</th>{sens.terminal_growth.map((g) => <th key={g} className="r">{pct(lang, g, 1)}</th>)}</tr></thead>
                  <tbody>
                    {sens.wacc.map((w, i) => (
                      <tr key={w}>
                        <th scope="row" className="mono" style={{ position: "static" }}>{pct(lang, w, 1)}</th>
                        {sens.per_share[i].map((v, j) => {
                          const cls = i === mid && j === mid ? "base" : v != null && inp.price != null ? (v > inp.price ? "above" : "below") : "";
                          return <td key={j} className={`r mono ${cls}`}>{v != null ? num(lang, v, 2) : "n/a"}</td>;
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </>
        ) : <Skeleton rows={6} />}
      </Panel>

      {res ? (
        <Panel title="Year by year" id="dcf-years" className="span-all">
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>Year</th><th className="r">Revenue</th><th className="r">EBIT</th><th className="r">NOPAT</th><th className="r">Reinvestment</th><th className="r">Free cash flow</th><th className="r">Discount factor</th><th className="r">Present value</th></tr></thead>
              <tbody>
                {res.years.map((y) => (
                  <tr key={y.year}>
                    <td className="mono">{y.year}</td>
                    <td className="r mono">{big(lang, y.revenue)}</td><td className="r mono">{big(lang, y.ebit)}</td><td className="r mono">{big(lang, y.nopat)}</td>
                    <td className="r mono">{big(lang, y.reinvestment)}</td><td className="r mono">{big(lang, y.fcff)}</td>
                    <td className="r mono">{num(lang, y.discount_factor, 4)}</td><td className="r mono">{big(lang, y.pv)}</td>
                  </tr>
                ))}
                <tr><td>Terminal</td><td colSpan={5} className="muted small">Gordon growth on the last year&apos;s free cash flow</td><td /><td className="r mono">{big(lang, res.pv_terminal)}</td></tr>
              </tbody>
            </table>
          </div>
          <details className="panel-b">
            <summary className="small">How this is calculated</summary>
            <pre className="code" style={{ whiteSpace: "pre-wrap" }}>{res.formula_text}</pre>
          </details>
        </Panel>
      ) : null}
    </div>
  );
}
