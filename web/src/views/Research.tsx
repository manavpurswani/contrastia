import { useMemo, useState } from "react";
import type { ViewProps } from "../App";
import { useGet } from "../api";
import { Badge, ErrorBox, Panel, Seg, Skeleton } from "../components/bits";
import { date, num, pct } from "../format";
import { useApp } from "../state";
import type { Check, Idea, IdeasPayload } from "./Morning";

interface Evidence { record_id: string; feed_id: string; entity: string; place: { name: string | null; lat: number | null; lon: number | null }; event_time: string; ingestion_time: string; value: number | null; unit: string; quality_flags: string[]; source: string; terms: string }
interface VerifyRow { check: string; ok: boolean | null; detail: string }
interface IdeaDetail extends Idea {
  verification: { idea: VerifyRow[]; checks: Record<string, VerifyRow[]>; note: string; ledger_ok: boolean };
  pooling: string; evidence: Evidence[]; evidence_total: number; evidence_capped: boolean;
}

type LabelFilter = "all" | "confirmed" | "neutral" | "contradicted" | "not_evaluated";
const PAGE = 50;
const EVIDENCE_ROWS = 20;

function labelText(v: string) { return v.replace("_", " "); }

function Mark({ ok }: { ok: boolean | null }) {
  if (ok === null) return <span className="muted" aria-label="not checked">·</span>;
  return ok ? <span className="ok" aria-label="matches">✓</span> : <span className="no" aria-label="does not match">✕</span>;
}

export function Research(_: ViewProps) {
  const { lang } = useApp();
  const ideas = useGet<IdeasPayload>("/api/ideas");
  const [sel, setSel] = useState<string | null>(null);
  const [filter, setFilter] = useState<LabelFilter>("all");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(PAGE);
  const d = ideas.data;

  const list = useMemo(() => {
    const all = d?.ideas ?? [];
    const needle = q.trim().toUpperCase();
    return all.filter((i) => (filter === "all" || i.label.value === filter)
      && (!needle || i.subject.toUpperCase().includes(needle) || i.display_name.toUpperCase().includes(needle)));
  }, [d, filter, q]);
  const current = sel ?? list[0]?.idea_id ?? null;
  const detail = useGet<IdeaDetail>(current ? `/api/ideas/${encodeURIComponent(current)}` : null);

  if (ideas.error) return <Panel title="Research"><ErrorBox error={ideas.error} onRetry={ideas.reload} /></Panel>;
  if (!d) return <Panel title="Research"><Skeleton rows={8} /></Panel>;
  if (!d.connected) {
    return (
      <Panel title="Research engine" note="Set CONTRASTIA_ENGINE_URL to a local engine address to connect it. See docs/ENGINE-CONTRACT.md.">
        <div className="empty">{d.message ?? "The research engine is not connected. Everything else works without it."}</div>
      </Panel>
    );
  }
  const counts = d.counts ?? {};
  const options: { v: LabelFilter; l: string }[] = [
    { v: "all", l: `All ${d.total ?? d.ideas.length}` },
    ...(["confirmed", "neutral", "contradicted", "not_evaluated"] as const).map((v) => ({ v, l: `${labelText(v)} ${counts[v] ?? 0}` })),
  ];
  const horizon = d.label_stats?.[0]?.horizon;

  return (
    <div className="grid g-sec">
      {d.fake ? <div className="banner sample span-all" style={{ borderRadius: 6, border: "1px solid var(--line)" }} role="note">Invented engine data. These panels read the engine's read-only contract; real ideas appear when the engine is connected.</div> : null}

      <Panel title="Ideas and their labels" id="r-ideas" note="Research, not advice. Labels and rules come from the engine; the terminal cannot write or change either.">
        <div className="panel-b" style={{ display: "grid", gap: 8, borderBottom: "1px solid var(--line)" }}>
          <Seg label="Show ideas labelled" value={filter} options={options} onChange={(v) => { setFilter(v); setShown(PAGE); setSel(null); }} />
          <label className="field">
            <span className="small muted">Find a ticker or company</span>
            <input type="search" value={q} onChange={(e) => { setQ(e.target.value); setShown(PAGE); setSel(null); }} placeholder="e.g. SYN-D09" />
          </label>
        </div>
        {list.length === 0 ? <div className="empty">No idea matches.</div> : (
          <ul className="list" style={{ maxHeight: 560, overflowY: "auto" }}>
            {list.slice(0, shown).map((i) => (
              <li key={i.idea_id}>
                <button type="button" className="row-btn" aria-pressed={current === i.idea_id} onClick={() => setSel(i.idea_id)} style={{ gridTemplateColumns: "1fr auto", background: current === i.idea_id ? "var(--surface-2)" : undefined }}>
                  <span>
                    <span className="t"><span className="mono">{i.subject}</span>{i.display_name !== i.subject ? <> · {i.display_name}</> : null}</span>
                    <span className="d" style={{ display: "block" }}>{i.direction}, book {i.book}, decided {date(lang, i.created_at)}{i.pooled ? `, ${i.checks.length} rules` : ""}</span>
                  </span>
                  <span className={`badge b-${i.label.value}`}>{labelText(i.label.value)}</span>
                </button>
              </li>
            ))}
            {list.length > shown ? (
              <li style={{ padding: 8 }}>
                <button type="button" className="btn sm" onClick={() => setShown((n) => n + PAGE)}>Show {Math.min(PAGE, list.length - shown)} more ({list.length - shown} left)</button>
              </li>
            ) : null}
          </ul>
        )}
      </Panel>

      <Panel title="Label history" id="r-stats" note={`Paper returns after costs${horizon ? ` over ${horizon}` : ""} following each label. Benchmark: an equal-weight basket over the same dates. Groups with fewer than ${d.min_sample} outcomes show the count only.`}>
        <div className="scroll-x"><table className="t">
          <thead><tr><th>Label</th><th className="r" title="Outcomes">n</th><th className="r">Mean after costs</th><th className="r">95% range</th><th className="r">Benchmark</th></tr></thead>
          <tbody>
            {d.label_stats?.map((s) => (
              <tr key={s.label}>
                <td><span className={`badge b-${s.label}`}>{labelText(s.label)}</span></td>
                <td className="r mono">{s.n}</td>
                {s.too_small ? <td colSpan={3} className="r small muted">too few to say</td> : (
                  <>
                    <td className="r mono">{pct(lang, s.mean_return, 2, true)}</td>
                    <td className="r mono">{pct(lang, s.ci_low, 2, true)} to {pct(lang, s.ci_high, 2, true)}</td>
                    <td className="r mono">{pct(lang, s.benchmark_mean, 2, true)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table></div>
      </Panel>

      {current ? <IdeaPanel detail={detail.data} loading={detail.loading} error={detail.error} reload={detail.reload} /> : null}

      <Panel title="Feeds" id="r-feeds">
        <table className="t">
          <thead><tr><th>Feed</th><th>Status</th><th>Last record</th><th className="r">Gap</th><th>Useful</th></tr></thead>
          <tbody>
            {d.health?.feeds.map((f) => (
              <tr key={f.id}>
                <td>{f.name}{f.forward_only ? <span className="muted small"> · forward only</span> : null}</td>
                <td><span title={f.status_help} className={`badge ${f.status === "running" ? "b-fresh" : f.status === "gap" ? "b-stale" : "b-suspect"}`}>{f.status}</span></td>
                <td className="mono">{date(lang, f.last_record_at, true)}</td>
                <td className="r mono">{f.gap_hours ? `${num(lang, f.gap_hours, 0)} h` : "·"}</td>
                <td className="small">{f.useful}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <dl className="kv panel-b small">
          <dt>gap</dt><dd>A recorded gap still inside the feed's silence limit. Checks keep running and say so.</dd>
          <dt>retired</dt><dd>Quarantined by a kill rule. Checks that need it are not evaluated.</dd>
        </dl>
      </Panel>

      <Panel title="Ledger check" id="r-ledger" note="Re-hashed here with the engine's formula, without trusting the engine.">
        <div className="panel-b">
          {d.ledger ? (d.ledger.problems.length
            ? <ul className="checks">{d.ledger.problems.slice(0, 20).map((p) => <li key={p}><span className="no">✕</span>{p}</li>)}</ul>
            : <p style={{ margin: 0 }}><span className="ok">✓</span> {num(lang, d.ledger.entries, 0)} entries, every hash matches.</p>) : "n/a"}
        </div>
      </Panel>
    </div>
  );
}

function IdeaPanel({ detail, loading, error, reload }: { detail: IdeaDetail | null; loading: boolean; error: import("../api").ApiError | null; reload: () => void }) {
  const { lang, go } = useApp();
  if (error) return <Panel title="Idea" className="span-all"><ErrorBox error={error} onRetry={reload} /></Panel>;
  if (!detail || loading) return <Panel title="Idea" className="span-all"><Skeleton rows={6} /></Panel>;
  const v = detail.verification;
  return (
    <Panel title={<><span className="mono">{detail.subject}</span>{detail.display_name !== detail.subject ? ` · ${detail.display_name}` : ""}: {labelText(detail.label.value)}</>} id="r-check" className="span-all"
      actions={<button className="btn sm" type="button" onClick={() => go("security", detail.subject)}>Open {detail.subject}</button>}
      note={`Research, not advice. Idea ${detail.idea_id}, ${detail.direction}, book ${detail.book}, decided ${date(lang, detail.created_at)}.`}>
      <div className="grid g-2 panel-b">
        <div>
          <h3 className="small muted" style={{ margin: "0 0 6px" }}>Label</h3>
          <p style={{ margin: "0 0 8px" }}>{detail.label.reason}</p>
          {detail.pooled ? <p className="small" style={{ margin: "0 0 8px" }}>{detail.pooling}</p> : null}
          <ul className="checks" aria-label="What the terminal checked">
            {v.idea.map((r) => <li key={r.check}><Mark ok={r.ok} />{r.check}: {r.detail}</li>)}
            <li><Mark ok={v.ledger_ok} />ledger chain: {v.ledger_ok ? "every hash matches" : "has problems, see Ledger check"}</li>
          </ul>
          <h3 className="small muted" style={{ margin: "12px 0 6px" }}>Factors behind the base score ({num(lang, detail.base_score, 2)})</h3>
          <table className="t">
            <thead><tr><th>Factor</th><th className="r">Value</th><th className="r">Weight</th></tr></thead>
            <tbody>{detail.factors.map((f) => <tr key={f.name}><td>{f.name}{f.note ? <span className="muted small"> · {f.note}</span> : null}</td><td className="r mono">{f.value != null ? num(lang, f.value, 2) : "n/a"}</td><td className="r mono">{pct(lang, f.weight, 0)}</td></tr>)}</tbody>
          </table>
        </div>
        <div style={{ display: "grid", gap: 14 }}>
          {detail.checks.map((c) => <CheckCard key={c.check_id} c={c} idea={detail} rows={v.checks[c.check_id] ?? []} />)}
          <p className="small muted" style={{ margin: 0 }}>{v.note}</p>
        </div>
      </div>
      <div style={{ borderTop: "1px solid var(--line)" }}>
        <div className="panel-note">
          Evidence the checks read: {num(lang, detail.evidence_total, 0)} records{detail.evidence_total > EVIDENCE_ROWS ? `, the latest ${EVIDENCE_ROWS} shown` : ""}.
          {" "}Alternative-data feeds only, never prices. Aircraft without an airline callsign appear under the engine's pseudonym, and the terminal does not try to identify them.
        </div>
        {detail.evidence.length ? (
          <div className="scroll-x">
            <table className="t">
              <thead><tr><th>Record</th><th>Feed</th><th>Place</th><th>Event time</th><th>Ingested</th><th className="r">Value</th><th>Flags</th></tr></thead>
              <tbody>
                {detail.evidence.slice(0, EVIDENCE_ROWS).map((r) => (
                  <tr key={r.record_id}>
                    <td className="mono small">{r.record_id}</td><td>{r.feed_id}</td><td>{r.place?.name ?? <span className="muted">·</span>}</td>
                    <td className="mono">{date(lang, r.event_time, true)}</td><td className="mono">{date(lang, r.ingestion_time, true)}</td>
                    <td className="r mono">{r.value != null ? `${num(lang, r.value, 0)} ${r.unit}` : <Badge status="missing" always />}</td>
                    <td className="small">{r.quality_flags.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No evidence records for this idea.</div>}
      </div>
    </Panel>
  );
}

function CheckCard({ c, idea, rows }: { c: Check; idea: Idea; rows: VerifyRow[] }) {
  const { lang } = useApp();
  const before = c.registered_at < idea.created_at;
  return (
    <div>
      <h3 className="small muted" style={{ margin: "0 0 6px" }}>Rule {c.rule_id} v{c.rule_version} <span className={`badge b-${c.result}`}>{labelText(c.result)}</span></h3>
      {c.reason ? <p style={{ margin: "0 0 6px" }}>{c.reason}</p> : null}
      <p className="small" style={{ margin: "0 0 8px" }}>{c.rule_summary}</p>
      <dl className="kv">
        <dt>Registered</dt><dd className="mono">{date(lang, c.registered_at)} <span className={before ? "ok" : "no"}>{before ? "before the idea" : "AFTER the idea"}</span></dd>
        <dt>Window</dt><dd>{c.window_text}</dd>
        <dt>Observed</dt><dd className="mono">{c.observed != null ? num(lang, c.observed, 1) : "not run"}</dd>
        <dt>Baseline</dt><dd className="mono">{c.baseline_mean != null ? `${num(lang, c.baseline_mean, 1)}${c.baseline_sd != null ? ` ± ${num(lang, c.baseline_sd, 1)}` : ""}${c.baseline_windows.length ? ` over ${c.baseline_windows.length} windows` : ""}` : "none"}</dd>
        <dt>Threshold</dt><dd className="mono">{c.threshold_text}</dd>
        <dt>Quality flags</dt><dd>{c.quality_flags.length ? c.quality_flags.join("; ") : "none"}</dd>
        <dt>Evidence snapshot</dt><dd className="mono small">{c.evidence_snapshot_id ?? "none"}{c.snapshot ? `, ${num(lang, c.snapshot.records, 0)} records frozen ${date(lang, c.snapshot.frozen_at, true)}` : ""}</dd>
        {c.snapshot?.content_sha256 ? (<><dt>Snapshot hash</dt><dd className="mono small">{c.snapshot.content_sha256.slice(0, 16)}…</dd></>) : null}
        <dt>Rule hash</dt><dd className="mono small">{c.rule_hash.slice(0, 16)}…</dd>
      </dl>
      {rows.length ? (
        <ul className="checks" style={{ marginTop: 6 }} aria-label={`Checks on rule ${c.rule_id}`}>
          {rows.map((r) => <li key={r.check}><Mark ok={r.ok} />{r.check}: {r.detail}</li>)}
        </ul>
      ) : null}
    </div>
  );
}
