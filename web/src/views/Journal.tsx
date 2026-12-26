import { useEffect, useState } from "react";
import type { ViewProps } from "../App";
import { ApiError, post, useGet, withAsOf } from "../api";
import { ErrorBox, Panel, Seg, Skeleton } from "../components/bits";
import { date } from "../format";
import { useApp } from "../state";

interface Entry { id: string; created_at: string; kind: string; book: string; subject: string | null; title: string; body: Record<string, string>; corrects: string | null; hash: string; corrected: boolean }
interface JournalPayload { entries: Entry[]; due: Entry[]; patterns: { reviews: number; reasons: Record<string, number>; tags: Record<string, number> }; chain: { ok: boolean; checked: number } }

type Kind = "note" | "thesis" | "review" | "correction";
const LABELS: Record<string, string> = {
  claim: "Claim", falsifier: "What would prove it wrong", evidence_for: "Evidence for", evidence_against: "Evidence against",
  horizon: "Check by", size_considered: "Size considered", why_wrong: "How I could be wrong", text: "Text", reason: "Why it went the way it did", thesis_id: "Thesis", tags: "Tags",
};

function Composer({ onSaved, due }: { onSaved: () => void; due: Entry[] }) {
  const { noteSeed, setNoteSeed, ticker, say } = useApp();
  const [kind, setKind] = useState<Kind>("note");
  const [subject, setSubject] = useState("");
  const [f, setF] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (noteSeed) {
      setKind(noteSeed.kind);
      setSubject(noteSeed.subject ?? "");
      setF(noteSeed.text ? { text: noteSeed.text, claim: noteSeed.text } : {});
      setNoteSeed(null);
      window.setTimeout(() => document.getElementById("composer-first")?.focus(), 50);
    }
  }, [noteSeed, setNoteSeed]);

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const body: Record<string, string> = {};
      const keys = kind === "thesis" ? ["claim", "falsifier", "evidence_for", "evidence_against", "horizon", "size_considered", "why_wrong"] : kind === "review" ? ["thesis_id", "reason", "text", "tags"] : ["text"];
      keys.forEach((k) => { if (f[k]) body[k] = f[k]; });
      await post("/api/journal", { kind, body, subject: subject || null, corrects: kind === "correction" ? f.corrects : undefined });
      say("Saved. Entries cannot be edited later; add a correction if needed.");
      setF({}); onSaved();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };

  return (
    <Panel title="New entry" id="composer" note="Entries are permanent and chained by hash. Fix a mistake with a correction, never by editing.">
      <form className="panel-b" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end", marginBottom: 10 }}>
          <Seg label="Kind" value={kind} options={[{ v: "note", l: "Note" }, { v: "thesis", l: "Thesis" }, { v: "review", l: "Review" }]} onChange={setKind} />
          <label className="field" style={{ width: 140 }}>Ticker (optional)<input className="n" value={subject} placeholder={ticker ?? ""} onChange={(e) => setSubject(e.target.value.toUpperCase())} maxLength={24} /></label>
        </div>
        {kind === "note" ? (
          <label className="field">Note<textarea id="composer-first" value={f.text ?? ""} onChange={set("text")} required /></label>
        ) : kind === "thesis" ? (
          <div className="form-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="field" style={{ gridColumn: "1 / -1" }}>Claim, in one sentence<input id="composer-first" value={f.claim ?? ""} onChange={set("claim")} required /></label>
            <label className="field" style={{ gridColumn: "1 / -1" }}>What would prove it wrong<input value={f.falsifier ?? ""} onChange={set("falsifier")} required /></label>
            <label className="field">Evidence for<textarea value={f.evidence_for ?? ""} onChange={set("evidence_for")} /></label>
            <label className="field">Evidence against<textarea value={f.evidence_against ?? ""} onChange={set("evidence_against")} /></label>
            <label className="field">Check by<input type="date" className="n" value={f.horizon ?? ""} onChange={set("horizon")} /></label>
            <label className="field">Size considered<input value={f.size_considered ?? ""} onChange={set("size_considered")} /></label>
          </div>
        ) : (
          <div className="form-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="field" style={{ gridColumn: "1 / -1" }}>Thesis
              <select id="composer-first" value={f.thesis_id ?? ""} onChange={set("thesis_id")} required>
                <option value="">Choose a thesis</option>
                {due.map((d) => <option key={d.id} value={d.id}>{d.title.slice(0, 80)}</option>)}
              </select>
            </label>
            <label className="field">Why it went the way it did
              <select value={f.reason ?? ""} onChange={set("reason")} required>
                <option value="">Choose</option>
                <option value="stated">For the reason I wrote down</option>
                <option value="luck">Luck, not my reason</option>
                <option value="missed">Something I missed</option>
                <option value="too-early">Too early to tell</option>
              </select>
            </label>
            <label className="field">Tags<input value={f.tags ?? ""} onChange={set("tags")} placeholder="sized too small" /></label>
            <label className="field" style={{ gridColumn: "1 / -1" }}>What I learned<textarea value={f.text ?? ""} onChange={set("text")} /></label>
          </div>
        )}
        {err ? <div className="err" role="alert" style={{ padding: "8px 0" }}>{err}</div> : null}
        <div style={{ marginTop: 10 }}><button className="btn primary" type="submit" disabled={busy}>Save entry</button></div>
      </form>
    </Panel>
  );
}

export function Journal(_: ViewProps) {
  const { asOf, lang, go, narrow } = useApp();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => { const h = window.setTimeout(() => setQuery(q), 200); return () => window.clearTimeout(h); }, [q]);
  const j = useGet<JournalPayload>(withAsOf(`/api/journal?${query ? `q=${encodeURIComponent(query)}&` : ""}${kind ? `kind=${kind}` : ""}`, asOf));
  const [open, setOpen] = useState<string | null>(null);
  const d = j.data;

  return (
    <div className="grid g-sec">
      <Panel title="Journal" id="journal" className={narrow ? "span-all" : ""}
        actions={<>
          <input aria-label="Search the journal" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} style={{ height: 28, padding: "0 8px", border: "1px solid var(--line-strong)", borderRadius: 6, background: "var(--surface)", width: 160 }} />
          <Seg label="Kind" value={kind} options={[{ v: "", l: "All" }, { v: "thesis", l: "Theses" }, { v: "note", l: "Notes" }, { v: "review", l: "Reviews" }]} onChange={setKind} />
        </>}
        note={d ? (d.chain.ok ? `Hash chain intact across ${d.chain.checked} entries.` : "The hash chain is broken: an entry was changed outside the app.") : undefined}>
        <ErrorBox error={j.error} onRetry={j.reload} />
        {d ? (d.entries.length ? (
          <ul className="list">
            {d.entries.map((e) => (
              <li key={e.id}>
                <button type="button" className="row-btn" aria-expanded={open === e.id} onClick={() => setOpen(open === e.id ? null : e.id)} style={{ gridTemplateColumns: "auto 1fr auto" }}>
                  <span className="chip">{e.kind}</span>
                  <span><span className="t">{e.title}</span>{e.subject ? <span className="d mono"> · {e.subject}</span> : null}{e.corrected ? <span className="d"> · corrected later</span> : null}</span>
                  <span className="d mono">{date(lang, e.created_at)}</span>
                </button>
                {open === e.id ? (
                  <div className="panel-b" style={{ background: "var(--surface-2)" }}>
                    <dl className="kv">{Object.entries(e.body).map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{LABELS[k] ?? k}</dt><dd>{String(v)}</dd></div>)}</dl>
                    <div className="small muted mono" style={{ marginTop: 6 }}>#{e.hash.slice(0, 16)} {e.subject ? <button type="button" className="linklike" onClick={() => go("security", e.subject!)}>open {e.subject}</button> : null}</div>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        ) : <div className="empty">{query ? "Nothing matches." : "No entries yet."}</div>) : <Skeleton rows={6} />}
      </Panel>

      <div className="grid" style={{ alignContent: "start" }}>
        <Panel title="Reviews due" id="due" note={d ? `Reviews written: ${d.patterns.reviews}. ${Object.entries(d.patterns.reasons).map(([k, v]) => `${k}: ${v}`).join(", ")}` : undefined}>
          {d ? (d.due.length ? (
            <ul className="list">{d.due.map((e) => <li key={e.id}><div className="row-btn" style={{ cursor: "default", gridTemplateColumns: "auto 1fr" }}><span className="dot warn" aria-hidden="true" /><span><span className="t">{e.title}</span><span className="d" style={{ display: "block" }}>Check by {e.body.horizon}</span></span></div></li>)}</ul>
          ) : <div className="empty">No thesis is past its check-by date.</div>) : <Skeleton rows={3} />}
        </Panel>
        {narrow ? null : <Composer onSaved={j.reload} due={d ? d.entries.filter((e) => e.kind === "thesis").concat(d.due.filter((x) => !d.entries.some((e) => e.id === x.id))) : []} />}
      </div>
    </div>
  );
}
