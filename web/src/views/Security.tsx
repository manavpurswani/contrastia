import { useMemo, useState } from "react";
import type { ViewProps } from "../App";
import { post, useGet, withAsOf } from "../api";
import { ErrorBox, Num, Panel, Seg, Skeleton } from "../components/bits";
import { LineChart, type Pt } from "../components/LineChart";
import { big, byUnit, date, num, pct } from "../format";
import { useApp } from "../state";
import type { Rec } from "../types";
import type { IdeasPayload } from "./Morning";

interface SecPayload {
  subject: string;
  meta: { name?: string; sector?: string; country?: string; sample?: boolean; title?: string };
  prices: { providers: string[]; primary?: string; series?: Record<string, Pt[]>; disagreements?: { period: string; providers: Record<string, Pt> }[]; last?: Rec; change_pct?: Rec; missing?: string };
  filings: { rows: { form: string; filed: string; period: string; accession: string; url: string }[]; missing?: string };
  estimates: { missing: string }; news: { missing: string }; ownership: { missing: string };
  journal: { id: string; created_at: string; kind: string; title: string; subject: string | null }[];
}
interface FundPayload { name?: string | null; periods: string[]; rows: { field: string; label: string; cells: Record<string, Rec> }[]; has_data?: boolean; ratios: { name: string; record: Rec | null; missing?: string }[] }

const RANGES = { "1M": 22, "3M": 66, "6M": 130, "1Y": 260, "2Y": 520, Max: 100000 } as const;
type Range = keyof typeof RANGES;
const RATIO_LABEL: Record<string, string> = { market_cap: "Market cap", pe: "P/E", net_debt: "Net debt", ev_ebit: "EV / EBIT", fcf_yield: "FCF yield", operating_margin: "Operating margin" };

function ratioText(lang: "en" | "es", name: string, r: Rec): string {
  if (name === "market_cap" || name === "net_debt") return big(lang, r.value);
  if (name === "pe" || name === "ev_ebit") return num(lang, r.value, 1) + "×";
  return pct(lang, r.value, 1);
}

/** No ticker yet: say how to pick one and list what is already stored. */
function Pick() {
  const { t, go } = useApp();
  const stored = useGet<{ subject: string; name: string }[]>("/api/search?q=");
  return (
    <Panel title={t.views.security} note="Press any letter to search, or / to open the command bar.">
      {stored.data?.length ? (
        <ul className="list">
          {stored.data.map((s) => (
            <li key={s.subject}><button type="button" className="row-btn" style={{ gridTemplateColumns: "auto 1fr" }} onClick={() => go("security", s.subject)}>
              <span className="mono">{s.subject}</span><span className="t">{s.name}</span>
            </button></li>
          ))}
        </ul>
      ) : <div className="empty">No company stored yet. Type a ticker to fetch one.</div>}
    </Panel>
  );
}

export function Security({ status }: ViewProps) {
  const { ticker, asOf, lang, go, t, say, setTrade, setNoteSeed } = useApp();
  const tk = ticker ?? "";
  const sec = useGet<SecPayload>(tk ? withAsOf(`/api/security/${encodeURIComponent(tk)}`, asOf) : null);
  const [freq, setFreq] = useState<"12m" | "3m">("12m");
  const fund = useGet<FundPayload>(tk ? withAsOf(`/api/fundamentals/${encodeURIComponent(tk)}?freq=${freq}`, asOf) : null);
  const ideas = useGet<IdeasPayload>("/api/ideas");
  const [range, setRange] = useState<Range>("1Y");
  const [prov, setProv] = useState<string | null>(null);
  const [fetching, setFetching] = useState(false);
  const [exportAsk, setExportAsk] = useState<string[] | null>(null);

  const s = sec.data;
  const primary = prov ?? s?.prices.primary ?? null;
  const pts = useMemo(() => (primary && s?.prices.series?.[primary] ? s.prices.series[primary].filter((p) => p.value != null) : []), [s, primary]);
  const shown = pts.slice(-RANGES[range]);
  const others = (s?.prices.providers ?? []).filter((p) => p !== primary);
  const compare = others.length && s?.prices.series ? s.prices.series[others[0]] : undefined;
  const suspects = pts.filter((p) => p.status === "suspect").map((p) => p.period);
  const filed = useMemo(() => (s?.filings.rows ?? []).filter((f) => f.filed).map((f) => ({ period: f.filed, label: `${f.form} filed ${f.filed}` })), [s]);
  const idea = ideas.data?.ideas.find((i) => i.subject === tk);

  if (!tk) return <Pick />;

  const fetchNow = async () => {
    setFetching(true);
    try {
      const r = await post<{ ok: boolean; message?: string; results?: { provider: string; ok: boolean; error?: string; records?: number }[] }>("/api/refresh", { scope: "ticker", ticker: tk });
      if (r.message) say(r.message);
      else say(r.ok ? `Fetched ${tk}.` : `Fetched with gaps: ${(r.results ?? []).filter((x) => !x.ok).map((x) => `${x.provider} (${x.error ?? "failed"})`).join(", ")}`);
      sec.reload(); fund.reload();
    } catch (e) { say((e as Error).message); }
    finally { setFetching(false); }
  };

  const exportIds = (): string[] => {
    const ids: string[] = [];
    if (s?.prices.last) ids.push(s.prices.last.id);
    fund.data?.ratios.forEach((r) => r.record && ids.push(r.record.id));
    fund.data?.rows.forEach((r) => Object.values(r.cells).forEach((c) => ids.push(c.id)));
    return ids;
  };
  const doExport = async (confirm: boolean) => {
    try {
      const r = await post<{ needs_confirmation?: boolean; restricted_providers?: string[]; records?: unknown[] }>("/api/export", { view: "security", params: { ticker: tk, as_of: asOf, freq }, record_ids: exportIds(), confirm });
      if (r.needs_confirmation) { setExportAsk(r.restricted_providers ?? []); return; }
      setExportAsk(null);
      const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = `${tk}-${asOf ?? "latest"}.json`; a.click();
      URL.revokeObjectURL(url);
      say(`Saved ${r.records?.length ?? 0} records with their sources.`);
    } catch (e) { say((e as Error).message); }
  };

  const name = s?.meta.name ?? s?.meta.title ?? fund.data?.name ?? "";
  const nothing = s && !s.prices.providers.length && !fund.data?.has_data;

  return (
    <div className="grid g-sec">
      <section className="panel span-all" aria-label={`${tk} summary`}>
        <div className="sec-head">
          <h1>{name || tk}</h1>
          <span className="tk">{tk}</span>
          {s?.prices.last ? <Num rec={s.prices.last} text={num(lang, s.prices.last.value, 2)} className="px" label={`${tk} last close`} /> : null}
          {s?.prices.change_pct ? <Num rec={s.prices.change_pct} text={pct(lang, s.prices.change_pct.value, 2, true)} signTone label="Change on the day" /> : null}
          {s?.prices.last ? <span className="small muted mono">close {date(lang, s.prices.last.period)} · {s.prices.last.unit}</span> : null}
          {s?.meta.sector ? <span className="chip">{s.meta.sector}</span> : null}
          {s?.meta.country ? <span className="chip">{s.meta.country}</span> : null}
          <span style={{ flex: 1 }} />
          <span className="hide-narrow sec-actions">
            <button className="btn sm" type="button" onClick={() => go("valuation", tk)}>Valuation <kbd>3</kbd></button>
            <button className="btn sm" type="button" onClick={() => { setTrade({ subject: tk, side: "buy", quantity: 0 }); go("portfolio"); }}>Paper trade</button>
            <button className="btn sm" type="button" onClick={() => { setNoteSeed({ kind: "note", subject: tk }); go("journal"); }}>Note</button>
            <button className="btn sm" type="button" onClick={() => doExport(false)}>Export</button>
          </span>
        </div>
        <ErrorBox error={sec.error} onRetry={sec.reload} />
        {exportAsk ? (
          <div className="panel-note" role="alert" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", color: "var(--warn)" }}>
            <span>This export includes data from {exportAsk.join(", ")}, whose terms do not allow passing it on. Keep the file on this computer.</span>
            <button className="btn sm" type="button" onClick={() => doExport(true)}>Export for my own use</button>
            <button className="btn sm" type="button" onClick={() => setExportAsk(null)}>Cancel</button>
          </div>
        ) : null}
        {nothing ? (
          <div className="panel-note" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <span>Nothing stored for {tk} yet.</span>
            {status?.sample ? <span>The sample workspace only has invented tickers ending in .S (try ALDR.S).</span> : (
              <button className="btn sm primary" type="button" disabled={fetching} onClick={fetchNow}>{fetching ? "Fetching…" : `Fetch ${tk} now`}</button>
            )}
          </div>
        ) : null}
      </section>

      <Panel title="Price" id="price"
        actions={<>
          {s?.prices.providers && s.prices.providers.length > 1 ? (
            <Seg label="Source" value={primary ?? ""} options={s.prices.providers.map((p) => ({ v: p, l: p }))} onChange={setProv} />
          ) : null}
          <Seg label="Range" value={range} options={(Object.keys(RANGES) as Range[]).map((r) => ({ v: r, l: r }))} onChange={setRange} />
        </>}
        note={<>
          {s?.prices.missing ? s.prices.missing + " " : ""}
          {compare ? `Dashed line: ${others[0]}, a second source, drawn where it has data. ` : ""}
          {s?.prices.disagreements?.length ? `${s.prices.disagreements.length} day(s) where sources disagree by more than 0.1%. ` : ""}
          {filed.length ? "Triangles along the bottom mark filing dates; the readout names the form. " : ""}
          {suspects.length ? `${suspects.length} point(s) failed a sanity check (marked) and are left out of calculations. ` : ""}
          Daily closes, adjusted for splits and dividends where the source does so.
        </>}>
        <div className="panel-b">
          {sec.loading && !s ? <Skeleton rows={6} widths={["100%"]} /> : shown.length > 1 ? (
            <LineChart points={shown} compare={compare} flags={suspects} events={filed} label={`${tk} daily close, ${primary}`} />
          ) : <div className="empty">{t.noData}</div>}
        </div>
        {s?.prices.disagreements?.length ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>Day</th>{s.prices.providers.map((p) => <th key={p} className="r">{p}</th>)}</tr></thead>
              <tbody>
                {s.prices.disagreements.slice(-5).map((d) => (
                  <tr key={d.period}>
                    <td className="mono">{date(lang, d.period)}</td>
                    {s.prices.providers.map((p) => {
                      const x = d.providers[p];
                      return <td key={p} className="r">{x ? <Num rec={{ ...x, unit: "", provider: p, retrieved_at: "", known_at: "", status: x.status ?? "" } as Rec} text={num(lang, x.value, 2)} /> : "n/a"}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Panel>

      <Panel title="Key numbers" id="ratios" note="Calculated here from filed numbers and the last close. Open any number to see its inputs.">
        {fund.data ? (
          <div className="stats">
            {fund.data.ratios.map((r) => (
              <div className="stat" key={r.name}>
                <div className="l">{RATIO_LABEL[r.name] ?? r.name}</div>
                <div className="v">{r.record ? <Num rec={r.record} text={ratioText(lang, r.name, r.record)} label={RATIO_LABEL[r.name]} /> : <span className="muted small" title={r.missing}>n/a</span>}</div>
              </div>
            ))}
          </div>
        ) : <Skeleton rows={4} />}
        {idea ? (
          <div className="panel-b" style={{ borderTop: "1px solid var(--line)" }}>
            <div className="small muted">Research engine{idea.fake ? " (invented)" : ""}</div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
              <span className={`badge b-${idea.label.value}`}>{idea.label.value.replace("_", " ")}</span>
              <span className="small">{idea.label.reason}</span>
            </div>
            <button className="linklike small" type="button" onClick={() => go("research")}>Rule, check and evidence</button>
          </div>
        ) : null}
      </Panel>

      <Panel title="Fundamentals" id="fund" className="span-all"
        actions={<Seg label="Period" value={freq} options={[{ v: "12m", l: "Annual" }, { v: "3m", l: "Quarterly" }]} onChange={setFreq} />}
        note="From company filings (SEC EDGAR). The value shown is what was filed for each period; a restated badge means a later filing changed it.">
        <ErrorBox error={fund.error} onRetry={fund.reload} />
        {fund.data ? (
          fund.data.periods.length ? (
            <div className="scroll-x">
              <table className="t">
                <thead><tr><th scope="col">{freq === "12m" ? "Fiscal year" : "Quarter"}</th>{fund.data.periods.map((p) => <th key={p} className="r" scope="col">{p}</th>)}</tr></thead>
                <tbody>
                  {fund.data.rows.filter((r) => Object.keys(r.cells).length).map((r) => (
                    <tr key={r.field}>
                      <th scope="row" style={{ fontWeight: 400, color: "var(--ink)", position: "static" }}>{r.label}</th>
                      {fund.data!.periods.map((p) => (
                        <td key={p} className="r">{r.cells[p] ? <Num rec={r.cells[p]} text={byUnit(lang, r.cells[p].value, r.cells[p].unit)} label={`${r.label} ${p}`} /> : <span className="muted">·</span>}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <div className="empty">No filed numbers stored for {tk}.</div>
        ) : fund.loading ? <Skeleton rows={8} widths={["100%"]} /> : null}
      </Panel>

      <Panel title="Filings" id="filings">
        {s?.filings.rows.length ? (
          <table className="t">
            <thead><tr><th>Form</th><th>Period</th><th>Filed</th></tr></thead>
            <tbody>
              {[...s.filings.rows].sort((a, b) => b.filed.localeCompare(a.filed)).slice(0, 12).map((f) => (
                <tr key={f.accession}>
                  <td>{f.url && !s.meta.sample ? <a href={f.url} target="_blank" rel="noreferrer noopener">{f.form}</a> : f.form}</td>
                  <td className="mono">{f.period}</td>
                  <td className="mono">{f.filed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">{s?.filings.missing ?? t.noData}</div>}
      </Panel>

      <Panel title="Not covered yet" id="gaps" note="Shown so a gap is never mistaken for a zero.">
        <dl className="kv panel-b">
          <dt>Estimates</dt><dd className="small">{s?.estimates.missing}</dd>
          <dt>News</dt><dd className="small">{s?.news.missing}</dd>
          <dt>Ownership</dt><dd className="small">{s?.ownership.missing}</dd>
        </dl>
        {s?.journal.length ? (
          <ul className="list" style={{ borderTop: "1px solid var(--line)" }}>
            {s.journal.map((j) => (
              <li key={j.id}><button className="row-btn" type="button" onClick={() => go("journal")} style={{ gridTemplateColumns: "auto 1fr auto" }}>
                <span className="chip">{j.kind}</span><span className="t">{j.title}</span><span className="d mono">{date(lang, j.created_at)}</span>
              </button></li>
            ))}
          </ul>
        ) : null}
      </Panel>
    </div>
  );
}
