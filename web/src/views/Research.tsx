import { useState } from "react";
import type { ViewProps } from "../App";
import { useGet } from "../api";
import { Badge, ErrorBox, Panel, Skeleton } from "../components/bits";
import { date, num, pct } from "../format";
import { useApp } from "../state";
import type { IdeasPayload } from "./Morning";

interface Evidence { record_id: string; feed_id: string; entity: string; place: { name: string; lat: number; lon: number }; event_time: string; ingestion_time: string; value: number | null; unit: string; quality_flags: string[]; source: string; terms: string }

export function Research(_: ViewProps) {
  const { lang, go } = useApp();
  const ideas = useGet<IdeasPayload>("/api/ideas");
  const [sel, setSel] = useState<string | null>(null);
  const d = ideas.data;
  const idea = d?.ideas.find((i) => i.idea_id === sel) ?? d?.ideas[0];
  const ev = useGet<{ connected: boolean; records: Evidence[] }>(idea ? `/api/evidence?entity=${encodeURIComponent(idea.subject)}` : null);

  if (ideas.error) return <Panel title="Research"><ErrorBox error={ideas.error} onRetry={ideas.reload} /></Panel>;
  if (!d) return <Panel title="Research"><Skeleton rows={8} /></Panel>;
  if (!d.connected) {
    return (
      <Panel title="Research engine" note="Set CONTRASTIA_ENGINE_URL to a local engine address to connect it. See docs/ENGINE-CONTRACT.md.">
        <div className="empty">{d.message ?? "The research engine is not connected. Everything else works without it."}</div>
      </Panel>
    );
  }

  return (
    <div className="grid g-sec">
      {d.fake ? <div className="banner sample span-all" style={{ borderRadius: 6, border: "1px solid var(--line)" }} role="note">Invented engine data. These panels are built against the engine's read-only contract; real ideas appear when the engine is connected.</div> : null}

      <Panel title="Ideas and their labels" id="r-ideas" note="The terminal shows labels and rules. It cannot write or change either.">
        <ul className="list">
          {d.ideas.map((i) => (
            <li key={i.idea_id}>
              <button type="button" className="row-btn" aria-pressed={idea?.idea_id === i.idea_id} onClick={() => setSel(i.idea_id)} style={{ gridTemplateColumns: "auto 1fr auto", background: idea?.idea_id === i.idea_id ? "var(--surface-2)" : undefined }}>
                <span className="mono small">{i.idea_id}</span>
                <span><span className="t"><span className="mono">{i.subject}</span> · {i.name}</span><span className="d" style={{ display: "block" }}>{i.direction}, book {i.book}, base score {num(lang, i.base_score, 2)}</span></span>
                <span className={`badge b-${i.label.value}`}>{i.label.value.replace("_", " ")}</span>
              </button>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel title="Label history" id="r-stats" note={`Average return after each label${d.label_stats?.[0] ? `, ${d.label_stats[0].horizon}` : ""}. Groups with fewer than ${d.min_sample} outcomes show the count only.`}>
        <table className="t">
          <thead><tr><th>Label</th><th className="r">Outcomes</th><th className="r">Mean</th><th className="r">95% range</th><th className="r">Benchmark</th></tr></thead>
          <tbody>
            {d.label_stats?.map((s) => (
              <tr key={s.label}>
                <td><span className={`badge b-${s.label}`}>{s.label.replace("_", " ")}</span></td>
                <td className="r mono">{s.n}</td>
                {s.too_small ? <td colSpan={3} className="r small muted">too few to say</td> : (
                  <>
                    <td className="r mono">{pct(lang, s.mean_return, 1, true)}</td>
                    <td className="r mono">{pct(lang, s.ci_low, 1, true)} to {pct(lang, s.ci_high, 1, true)}</td>
                    <td className="r mono">{pct(lang, s.benchmark_mean, 1, true)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      {idea ? (
        <Panel title={`${idea.idea_id}: ${idea.subject} check`} id="r-check" className="span-all"
          actions={<button className="btn sm" type="button" onClick={() => go("security", idea.subject)}>Open {idea.subject}</button>}
          note={`Label: ${idea.label.reason}`}>
          <div className="grid g-2 panel-b">
            <div>
              <h3 className="small muted" style={{ margin: "0 0 6px" }}>Factors behind the base score</h3>
              <table className="t">
                <thead><tr><th>Factor</th><th className="r">Value</th><th className="r">Weight</th></tr></thead>
                <tbody>{idea.factors.map((f) => <tr key={f.name}><td>{f.name}{f.note ? <span className="muted small"> · {f.note}</span> : null}</td><td className="r mono">{f.value != null ? num(lang, f.value, 2) : "n/a"}</td><td className="r mono">{pct(lang, f.weight, 0)}</td></tr>)}</tbody>
              </table>
            </div>
            <div>
              {idea.checks.map((c) => {
                const before = c.registered_at < idea.created_at;
                return (
                  <div key={c.check_id}>
                    <h3 className="small muted" style={{ margin: "0 0 6px" }}>Rule {c.rule_id} v{c.rule_version}</h3>
                    <p style={{ margin: "0 0 8px" }}>{c.rule_text}</p>
                    <dl className="kv">
                      <dt>Registered</dt><dd className="mono">{date(lang, c.registered_at)} <span className={before ? "ok" : "no"}>{before ? "before the idea" : "AFTER the idea"}</span></dd>
                      <dt>Idea decided</dt><dd className="mono">{date(lang, idea.created_at)}</dd>
                      <dt>Window</dt><dd>{c.window}</dd>
                      <dt>Observed</dt><dd className="mono">{c.observed != null ? num(lang, c.observed, 1) : "not run"} vs baseline {num(lang, c.baseline, 1)}, threshold {num(lang, c.threshold, 2)}</dd>
                      <dt>Result</dt><dd><span className={`badge b-${c.result}`}>{c.result.replace("_", " ")}</span></dd>
                      <dt>Quality flags</dt><dd>{c.quality_flags.length ? c.quality_flags.join("; ") : "none"}</dd>
                      <dt>Rule hash</dt><dd className="mono small">{c.rule_hash}</dd>
                      <dt>Evidence snapshot</dt><dd className="mono small">{c.evidence_snapshot_id}</dd>
                      {idea.label.ledger_ref ? (<><dt>Ledger entry</dt><dd className="mono small">{idea.label.ledger_ref.book_id} #{idea.label.ledger_ref.seq}</dd></>) : null}
                    </dl>
                  </div>
                );
              })}
            </div>
          </div>
          {ev.data?.records.length ? (
            <div className="scroll-x" style={{ borderTop: "1px solid var(--line)" }}>
              <table className="t">
                <thead><tr><th>Record</th><th>Feed</th><th>Place</th><th>Event time</th><th>Ingested</th><th className="r">Value</th><th>Flags</th></tr></thead>
                <tbody>
                  {ev.data.records.map((r) => (
                    <tr key={r.record_id}>
                      <td className="mono">{r.record_id}</td><td>{r.feed_id}</td><td>{r.place.name}</td>
                      <td className="mono">{date(lang, r.event_time, true)}</td><td className="mono">{date(lang, r.ingestion_time, true)}</td>
                      <td className="r mono">{r.value != null ? `${num(lang, r.value, 0)} ${r.unit}` : <Badge status="missing" always />}</td>
                      <td className="small">{r.quality_flags.join("; ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Panel>
      ) : null}

      <Panel title="Feeds" id="r-feeds">
        <table className="t">
          <thead><tr><th>Feed</th><th>Status</th><th>Last record</th><th className="r">Gap</th><th>Useful</th></tr></thead>
          <tbody>
            {d.health?.feeds.map((f) => (
              <tr key={f.id}>
                <td>{f.name}{f.forward_only ? <span className="muted small"> · forward only</span> : null}</td>
                <td><span className={`badge ${f.status === "running" ? "b-fresh" : f.status === "gap" ? "b-stale" : "b-suspect"}`}>{f.status}</span></td>
                <td className="mono">{date(lang, f.last_record_at, true)}</td>
                <td className="r mono">{f.gap_hours ? `${f.gap_hours} h` : "·"}</td>
                <td className="small">{f.useful}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <Panel title="Ledger check" id="r-ledger" note="Re-hashed here with the engine's formula, without trusting the engine.">
        <div className="panel-b">
          {d.ledger ? (d.ledger.problems.length
            ? <ul className="checks">{d.ledger.problems.map((p) => <li key={p}><span className="no">✕</span>{p}</li>)}</ul>
            : <p style={{ margin: 0 }}><span className="ok">✓</span> {d.ledger.entries} entries, every hash matches.</p>) : "n/a"}
        </div>
      </Panel>
    </div>
  );
}
