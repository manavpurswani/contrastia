import type { ViewProps } from "../App";
import { useGet, withAsOf } from "../api";
import { Badge, ErrorBox, Num, Panel, Skeleton, Spark } from "../components/bits";
import { byFmt, date, num, pct, tone } from "../format";
import { useApp } from "../state";
import type { Rec } from "../types";
import { AlertsPanel } from "../components/Alerts";

export interface Tile {
  group: string; label: string; subject: string; field: string; fmt: string;
  record: Rec | null; previous: Rec | null; change: Rec | null; change_pct: Rec | null; spark: number[];
  missing?: string; alert?: boolean;
}
export interface Change { kind: string; text: string; detail?: string; subject?: string; journal_id?: string; idea_id?: string; book?: string; at?: string | null; fake?: boolean; record?: Rec }
export interface Check {
  check_id: string; rule_id: string; rule_version: number; rule_text: string; rule_hash: string; registered_at: string;
  observed: number | null; result: string; reason: string | null; quality_flags: string[]; evidence_snapshot_id: string | null;
  rule_summary: string; baseline_mean: number | null; baseline_sd: number | null; baseline_windows: number[];
  threshold_text: string; window_text: string;
  snapshot?: { frozen_at: string | null; records: number; content_sha256: string | null } | null;
}
export interface Idea {
  idea_id: string; subject: string; name: string; display_name: string; direction: string; book: string; created_at: string; base_score: number;
  factors: { name: string; value: number | null; weight: number; note?: string }[];
  label: { value: string; reason: string; rule_id: string | null; rule_version: number | null; registered_at: string; labelled_at: string; ledger_ref?: { book_id: string; seq: number } };
  checks: Check[]; pooled: boolean;
  fake?: boolean;
}
export interface Feed { id: string; name: string; status: string; status_help: string; last_record_at: string; gap_hours: number; forward_only: boolean; useful: string }
export interface IdeasPayload {
  connected: boolean; fake?: boolean; message?: string; ideas: Idea[]; total?: number; counts?: Record<string, number>; pooling?: string;
  label_stats?: { label: string; n: number; mean_return: number | null; ci_low: number | null; ci_high: number | null; benchmark_mean: number | null; horizon: string; too_small?: boolean }[];
  min_sample?: number; health?: { feeds: Feed[]; name: string; version: string; as_of?: string };
  ledger?: { entries: number; problems: string[]; checked_here: boolean };
}
interface MorningPayload { as_of: string | null; now: string; strip: Tile[]; changes: Change[]; ideas: IdeasPayload; sample: boolean }
export interface BookSummary {
  id: string; name: string; starting_notional: number; currency: string;
  valuation: { cash: number; equity: number; drawdown: number; costs_paid: number; positions: { subject: string; quantity: number; price: number; price_record: string; price_status: string; value: number; weight: number; return: number | null; sector: string }[] };
}

const DOT: Record<string, string> = { review_due: "warn", position: "down", alert: "warn", engine_label: "info", engine_feed: "", restated: "info", quarantine: "down", move: "info", data: "warn", book: "down" };

function ChangeTile({ tile }: { tile: Tile }) {
  const { lang } = useApp();
  const pctLike = tile.fmt === "pct" || tile.fmt === "pct1";
  const ch = tile.change?.value;
  let text = "";
  let rec = tile.change_pct;
  if (pctLike && ch != null) {
    rec = tile.change;
    text = tile.fmt === "pct" ? `${num(lang, ch * 100, 0, true)} bp` : `${num(lang, ch, 1, true)} pp`;
  } else if (tile.change_pct?.value != null) {
    text = pct(lang, tile.change_pct.value, 2, true);
  }
  return rec && rec.value != null ? <Num rec={rec} text={text} className={`chg ${tone(rec.value)}`} label={`${tile.label} change`} showBadge={false} /> : <span className="chg muted small">n/a</span>;
}

export function Strip({ tiles }: { tiles: Tile[] }) {
  const { lang, t } = useApp();
  const out: React.ReactNode[] = [];
  let g = "";
  let first = false;
  for (const tile of tiles) {
    if (tile.group !== g) {
      g = tile.group;
      first = true;
    }
    const r = tile.record;
    const head = first;
    first = false;
    out.push(
      <div className={`tile${tile.alert ? " fired" : ""}`} key={tile.subject + tile.field}>
        <span className="lbl" title={`${tile.group}: ${tile.label}`}>{head ? <b>{tile.group}</b> : null}{tile.label}</span>
        {r && r.value != null ? (
          <>
            <Num rec={r} text={byFmt(lang, r.value, tile.fmt)} className="val" label={tile.label} showBadge={false} />
            <ChangeTile tile={tile} />
          </>
        ) : (
          <span className="muted small" style={{ gridColumn: "1 / -1" }}>{tile.missing ?? t.statusHelp.missing}</span>
        )}
        <span className="meta">
          <span className="mono">{r ? date(lang, r.period) : ""} <Badge status={r ? String(r.status) : "missing"} /></span>
          <Spark values={tile.spark} />
        </span>
      </div>,
    );
  }
  return <div className="strip">{out}</div>;
}

export function Morning(_: ViewProps) {
  const { t, asOf, go, lang } = useApp();
  const m = useGet<MorningPayload>(withAsOf("/api/morning", asOf));
  const books = useGet<BookSummary[]>(withAsOf("/api/books", asOf));
  const d = m.data;

  const openChange = (c: Change) => {
    if (c.kind === "review_due") go("journal");
    else if (c.kind === "position") go("portfolio");
    else if (c.kind.startsWith("engine")) go("research");
    else if (c.subject && !c.subject.includes(":")) go("security", c.subject);
    else go("macro");
  };

  return (
    <div className="grid g-morning">
      <Panel title={t.strip} className="span-all" id="strip" actions={d ? <span className="small muted mono">{date(lang, d.now, true)}</span> : null}>
        <ErrorBox error={m.error} onRetry={m.reload} />
        {d ? <Strip tiles={d.strip} /> : m.loading ? <Skeleton rows={4} widths={["100%", "100%", "100%", "60%"]} /> : null}
      </Panel>

      <Panel title={t.changedTitle} id="changes">
        {d ? (
          d.changes.length ? (
            <ul className="list">
              {d.changes.map((c, i) => (
                <li key={i}>
                  <button type="button" className="row-btn" onClick={() => openChange(c)}>
                    <span className={`dot ${DOT[c.kind] ?? ""}`} aria-hidden="true" />
                    <span>
                      <span className="t">{c.text}</span>
                      {c.detail ? <span className="d"> · {c.detail}</span> : null}
                      {c.fake ? <span className="d"> · invented</span> : null}
                    </span>
                    <span className="d mono">{c.at ? date(lang, c.at) : ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : <div className="empty">{t.changedEmpty}</div>
        ) : <Skeleton rows={6} />}
      </Panel>

      <Panel title={t.booksTitle} id="books" actions={<button className="btn sm" type="button" onClick={() => go("portfolio")}>{t.open} <kbd>4</kbd></button>}>
        <ErrorBox error={books.error} onRetry={books.reload} />
        {books.data ? books.data.map((b) => {
          const v = b.valuation;
          const total = v.equity / b.starting_notional - 1;
          return (
            <div key={b.id} style={{ borderBottom: "1px solid var(--line)" }}>
              <div className="panel-b" style={{ paddingBottom: 4 }}>
                <div className="small muted">{b.name}</div>
                <div style={{ display: "flex", gap: 14, alignItems: "baseline", flexWrap: "wrap" }}>
                  <button type="button" className="numlink mono" style={{ fontSize: 18 }} onClick={() => go("portfolio")} aria-label={`${t.equity} ${num(lang, v.equity, 0)} ${b.currency}. Open the book to see every trade and price behind it.`} title="Built from the book's trades and the prices below. Open the book for the detail.">
                    {num(lang, v.equity, 0)} <span className="small muted">{b.currency}</span>
                  </button>
                  <span className={`mono small ${tone(total)}`}>{pct(lang, total, 2, true)} since start</span>
                  <span className={`mono small ${v.drawdown < -0.0001 ? "down" : "muted"}`}>{t.drawdown} {pct(lang, v.drawdown, 1)}</span>
                </div>
              </div>
              {v.positions.length ? (
                <table className="t">
                  <thead><tr><th>{t.positions}</th><th className="r">{t.price}</th><th className="r">{t.ret}</th><th className="r">{t.weight}</th></tr></thead>
                  <tbody>
                    {v.positions.map((p) => (
                      <tr key={p.subject}>
                        <td><button type="button" className="linklike mono" onClick={() => go("security", p.subject)}>{p.subject}</button></td>
                        <td className="r"><Num rec={{ id: p.price_record, value: p.price, unit: "", period: "", provider: "", status: p.price_status, retrieved_at: "", known_at: "" }} text={num(lang, p.price, 2)} label={`${p.subject} price`} /></td>
                        <td className={`r mono ${tone(p.return)}`}>{pct(lang, p.return, 1, true)}</td>
                        <td className="r mono">{pct(lang, p.weight, 1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <div className="empty small">No positions.</div>}
            </div>
          );
        }) : books.loading ? <Skeleton rows={5} /> : null}
      </Panel>

      <IdeasPanel ideas={d?.ideas} className="ideas-p" compact />

      <AlertsPanel subjects={(d?.strip ?? []).map((x) => ({ subject: x.subject, field: x.field, label: x.label }))} onChange={m.reload} />
    </div>
  );
}

export function IdeasPanel({ ideas, className = "", compact = false }: { ideas: IdeasPayload | undefined; className?: string; compact?: boolean }) {
  const { t, go, lang } = useApp();
  return (
    <Panel title={t.ideasTitle} id={compact ? "ideas-m" : "ideas"} className={className}
      actions={compact ? <button className="btn sm" type="button" onClick={() => go("research")}>{t.open} <kbd>7</kbd></button> : null}
      note={ideas?.fake ? t.fakeEngine : ideas?.connected ? "Labels and rules come from the research engine. The terminal only shows them." : undefined}>
      {!ideas ? <Skeleton rows={5} /> : !ideas.connected ? <div className="empty">{ideas.message ?? t.engineOff}</div> : (
        <ul className="list">
          {ideas.ideas.map((i) => (
            <li key={i.idea_id}>
              <button type="button" className="row-btn" onClick={() => go("security", i.subject)} style={{ gridTemplateColumns: "1fr auto" }}>
                <span>
                  <span className="t"><span className="mono">{i.subject}</span>{i.display_name !== i.subject ? <> · {i.display_name}</> : null}</span>
                  <span className="d" style={{ display: "block" }}>{i.label.reason}</span>
                </span>
                <span style={{ textAlign: "right" }}>
                  <span className={`badge b-${i.label.value}`}>{i.label.value.replace("_", " ")}</span>
                  <span className="d mono" style={{ display: "block" }}>{date(lang, i.label.labelled_at)}</span>
                </span>
              </button>
            </li>
          ))}
          {ideas.total && ideas.total > ideas.ideas.length ? <li className="small muted" style={{ padding: "8px 12px" }}>{ideas.ideas.length} most recent of {ideas.total}. All of them are in Research.</li> : null}
        </ul>
      )}
    </Panel>
  );
}
