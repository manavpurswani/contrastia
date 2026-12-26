import { useState } from "react";
import type { ViewProps } from "../App";
import { useGet, withAsOf } from "../api";
import { ErrorBox, Num, Panel, Seg, Skeleton } from "../components/bits";
import { LineChart, type Pt } from "../components/LineChart";
import { date, num, pct } from "../format";
import { useApp } from "../state";
import type { Rec } from "../types";
import { Strip, type Tile } from "./Morning";

interface Quote extends Rec { field: string }
interface ArPayload {
  rates: { subject: string; label: string; quotes: Quote[] }[];
  gaps: { label: string; provider: string; record: Rec }[];
  inflation: Record<string, Rec | null>;
  cpi_points: number;
  regime: { text: string; source: string; checked: string };
}
interface RealReturn { start: string; end: string; inflation: Rec | null; real: number | null; in_dollars: Record<string, { usd_return: number | null; from: Rec; to: Rec }>; missing?: string }

const SERIES: { v: string; l: string; subject: string; field: string }[] = [
  { v: "wh", l: "Mayorista", subject: "AR:USD_WHOLESALE", field: "value" },
  { v: "blue", l: "Blue", subject: "AR:USD_BLUE", field: "sell" },
  { v: "mep", l: "MEP", subject: "AR:USD_MEP", field: "sell" },
  { v: "ccl", l: "CCL", subject: "AR:USD_CCL", field: "sell" },
];

function yearAgo(): [string, string] {
  const end = new Date();
  end.setUTCDate(1);
  end.setUTCMonth(end.getUTCMonth() - 1);
  const start = new Date(end);
  start.setUTCFullYear(end.getUTCFullYear() - 1);
  const f = (d: Date) => d.toISOString().slice(0, 7) + "-01";
  return [f(start), f(end)];
}

export function Macro(_: ViewProps) {
  const { asOf, lang, t } = useApp();
  const es = lang === "es";
  const ar = useGet<ArPayload>(withAsOf("/api/argentina", asOf));
  const morning = useGet<{ strip: Tile[] }>(withAsOf("/api/morning", asOf));
  const [which, setWhich] = useState("blue");
  const sel = SERIES.find((s) => s.v === which)!;
  const ser = useGet<{ series: Record<string, Pt[]> }>(withAsOf(`/api/series?subject=${encodeURIComponent(sel.subject)}&field=${sel.field}`, asOf));
  const wh = useGet<{ series: Record<string, Pt[]> }>(withAsOf(`/api/series?subject=AR:USD_WHOLESALE&field=value`, asOf));
  const [[s0, e0]] = useState(yearAgo);
  const [start, setStart] = useState(s0);
  const [end, setEnd] = useState(e0);
  const [nominal, setNominal] = useState("");
  const rr = useGet<RealReturn>(`/api/real-return?start=${start}&end=${end}${nominal && Number.isFinite(Number(nominal.replace(",", "."))) ? `&nominal=${Number(nominal.replace(",", ".")) / 100}` : ""}`);

  const firstProv = ser.data ? Object.keys(ser.data.series)[0] : null;
  const pts = firstProv ? ser.data!.series[firstProv].slice(-520) : [];
  const whPts = which !== "wh" && wh.data ? Object.values(wh.data.series)[0] : undefined;
  const us = morning.data?.strip.filter((x) => x.group !== "Argentina") ?? [];

  return (
    <div className="grid g-2">
      <Panel title={es ? "Dólar en Argentina" : "Dollar rates in Argentina"} id="ar-rates"
        note={es ? "Compra y venta por fuente. El blue es un mercado informal: su valor es una estimación de sitios públicos." : "Buy and sell by source. The blue rate is an informal market; its value is an estimate from public quote sites."}>
        <ErrorBox error={ar.error} onRetry={ar.reload} />
        {ar.data ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>{es ? "Cotización" : "Rate"}</th><th>{t.provider}</th><th className="r">{es ? "Compra" : "Buy"}</th><th className="r">{es ? "Venta" : "Sell"}</th><th>{t.period}</th></tr></thead>
              <tbody>
                {ar.data.rates.flatMap((r) => {
                  const provs = Array.from(new Set(r.quotes.map((q) => q.provider)));
                  if (!provs.length) return [<tr key={r.subject}><td>{r.label}</td><td colSpan={4} className="muted small">{es ? "Sin datos guardados" : "Nothing stored"}</td></tr>];
                  return provs.map((p, i) => {
                    const buy = r.quotes.find((q) => q.provider === p && q.field === "buy");
                    const sell = r.quotes.find((q) => q.provider === p && (q.field === "sell" || q.field === "value"));
                    return (
                      <tr key={r.subject + p}>
                        <td>{i === 0 ? r.label : ""}</td>
                        <td className="small">{p}</td>
                        <td className="r">{buy ? <Num rec={buy} text={num(lang, buy.value, 2)} label={`${r.label} buy`} /> : <span className="muted">·</span>}</td>
                        <td className="r">{sell ? <Num rec={sell} text={num(lang, sell.value, 2)} label={`${r.label} sell`} /> : <span className="muted">·</span>}</td>
                        <td className="mono small">{(sell ?? buy) ? date(lang, (sell ?? buy)!.period) : ""}</td>
                      </tr>
                    );
                  });
                })}
              </tbody>
            </table>
          </div>
        ) : <Skeleton rows={8} widths={["100%"]} />}
      </Panel>

      <Panel title={es ? "Brecha con el oficial" : "Gap to the official rate"} id="ar-gaps"
        note={ar.data ? <>{ar.data.regime.text} <a href={ar.data.regime.source} target="_blank" rel="noreferrer noopener">BCRA</a> ({es ? "leído el" : "read on"} {ar.data.regime.checked}).</> : undefined}>
        {ar.data ? (
          <>
            <div className="stats">
              {ar.data.gaps.map((g) => (
                <div className="stat" key={g.label + g.provider}>
                  <div className="l">{g.label} <span className="muted">· {g.provider}</span></div>
                  <div className="v"><Num rec={g.record} text={pct(lang, g.record.value, 1, true)} label={`${g.label} gap`} /></div>
                </div>
              ))}
              {(["AR:INFLATION_MOM", "AR:INFLATION_YOY", "AR:INFLATION_EXPECTED_12M"] as const).map((k) => (
                <div className="stat" key={k}>
                  <div className="l">{{ "AR:INFLATION_MOM": es ? "Inflación mensual" : "Inflation, month", "AR:INFLATION_YOY": es ? "Inflación interanual" : "Inflation, year", "AR:INFLATION_EXPECTED_12M": es ? "Inflación esperada 12 m" : "Expected inflation, 12 m" }[k]}</div>
                  <div className="v">{ar.data!.inflation[k] ? <Num rec={ar.data!.inflation[k]} text={num(lang, ar.data!.inflation[k]!.value, 1) + "%"} /> : <span className="muted small">{es ? "Sin datos" : "Not stored"}</span>}</div>
                </div>
              ))}
            </div>
          </>
        ) : <Skeleton rows={4} />}
      </Panel>

      <Panel title={es ? "Historia" : "History"} id="ar-chart" className="span-all"
        actions={<Seg label="Series" value={which} options={SERIES.map((s) => ({ v: s.v, l: s.l }))} onChange={setWhich} />}
        note={which !== "wh" ? (es ? "Línea punteada: mayorista oficial." : "Dashed line: official wholesale rate.") : undefined}>
        <div className="panel-b">
          {pts.length > 1 ? <LineChart points={pts} compare={whPts} label={`${sel.l} ARS per USD`} /> : ser.loading ? <Skeleton rows={6} widths={["100%"]} /> : <div className="empty">{t.noData}</div>}
        </div>
      </Panel>

      <Panel title={es ? "Rendimiento real" : "Real return"} id="real"
        note={es ? "Descuenta la inflación (IPC del INDEC) y muestra cuánto rindió en dólares según cada tipo de cambio." : "Takes out inflation (INDEC CPI) and shows what the same money did in dollars at each exchange rate."}>
        <form className="panel-b" onSubmit={(e) => e.preventDefault()}>
          <div className="form-grid">
            <label className="field">{es ? "Desde" : "From"}<input type="date" className="n" value={start} onChange={(e) => setStart(e.target.value)} /></label>
            <label className="field">{es ? "Hasta" : "To"}<input type="date" className="n" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
            <label className="field">{es ? "Rendimiento en pesos %" : "Return in pesos %"}<input className="n" inputMode="decimal" value={nominal} placeholder="30" onChange={(e) => setNominal(e.target.value)} /></label>
          </div>
        </form>
        <ErrorBox error={rr.error} />
        {rr.data ? (
          rr.data.missing ? <div className="empty">{rr.data.missing}</div> : (
            <div className="stats">
              {!nominal ? <div className="stat" style={{ gridColumn: "span 2" }}><div className="l">{es ? "Escribí cuánto rindió en pesos para ver el resultado real y en dólares." : "Enter what it returned in pesos to see the real and dollar results."}</div></div> : null}
              <div className="stat"><div className="l">{es ? "Inflación del período" : "Inflation over the period"}</div><div className="v">{rr.data.inflation ? <Num rec={rr.data.inflation} text={pct(lang, rr.data.inflation.value, 1)} /> : "n/a"}</div></div>
              {rr.data.real != null ? <div className="stat"><div className="l">{es ? "Rendimiento real" : "Real return"}</div><div className="v n">{pct(lang, rr.data.real, 1, true)}</div></div> : null}
              {Object.entries(rr.data.in_dollars).map(([k, v]) => (
                <div className="stat" key={k}>
                  <div className="l">{es ? "En dólares" : "In dollars"} · {k.replace("AR:USD_", "").toLowerCase()}</div>
                  <div className="v n">{v.usd_return != null ? pct(lang, v.usd_return, 1, true) : "n/a"}</div>
                  <div className="small"><Num rec={v.from} text={num(lang, v.from.value, 0)} /> → <Num rec={v.to} text={num(lang, v.to.value, 0)} /></div>
                </div>
              ))}
            </div>
          )
        ) : null}
      </Panel>

      <Panel title={es ? "Estados Unidos y mercados" : "US and markets"} id="us">
        {us.length ? <Strip tiles={us} /> : <Skeleton rows={4} />}
      </Panel>
    </div>
  );
}
