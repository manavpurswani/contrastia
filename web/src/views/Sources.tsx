import { useState } from "react";
import type { ViewProps } from "../App";
import { post, useGet } from "../api";
import type { Layout } from "../components/CommandBar";
import { Panel, Skeleton } from "../components/bits";
import { date } from "../format";
import { useApp } from "../state";

interface Provider {
  id: string; name: string; state: string; route: string; covers: string[]; terms: string; terms_url: string | null; checked: string;
  redistribution: string; limits?: Record<string, number>; key: string | null; key_present: boolean; quarantined: null | { reason: string; at: string };
  last_fetch: null | { at: string; ok: boolean; kind?: string; records?: number }; requests_24h: number; attribution?: string | null;
}

const STATE_BADGE: Record<string, string> = { enabled: "b-fresh", "needs-key": "b-estimated", rejected: "b-suspect", "not-enabled": "b-missing" };

function LayoutsPanel() {
  const { t, say, go, setAsOf } = useApp();
  const l = useGet<Layout[]>("/api/layouts");
  const remove = async (name: string) => {
    try { await post("/api/layouts/delete", { name }); say(`Layout "${name}" removed.`); l.reload(); } catch (e) { say((e as Error).message); }
  };
  return (
    <Panel title="Saved layouts" id="layouts" note={<>Save the screen you are on from the command bar: <span className="mono">save</span> and a name. Open one by typing its name there.</>}>
      {l.data ? (l.data.length ? (
        <ul className="list">
          {l.data.map((x) => (
            <li key={x.name} className="alert-row" style={{ gridTemplateColumns: "1fr auto auto" }}>
              <span><span className="t">{x.name}</span><span className="d"> · {[t.views[x.view], x.ticker, x.as_of ? `as of ${x.as_of}` : null].filter(Boolean).join(" · ")}</span></span>
              <button type="button" className="btn sm" onClick={() => { go(x.view, x.ticker ?? undefined); setAsOf(x.as_of ?? null); }} aria-label={`Open layout ${x.name}`}>Open</button>
              <button type="button" className="btn sm" onClick={() => remove(x.name)} aria-label={`Remove layout ${x.name}`}>Remove</button>
            </li>
          ))}
        </ul>
      ) : <div className="empty">No saved layouts yet.</div>) : <Skeleton rows={2} />}
    </Panel>
  );
}

export function Sources({ status, reloadStatus }: ViewProps) {
  const { lang, say } = useApp();
  const [busy, setBusy] = useState(false);
  if (!status) return <Panel title="Sources"><Skeleton rows={10} /></Panel>;
  const providers = status.providers as unknown as Provider[];

  const refresh = async () => {
    setBusy(true);
    try {
      const r = await post<{ ok: boolean; message?: string; results?: { provider: string; ok: boolean; error?: string }[] }>("/api/refresh", { scope: "morning" });
      say(r.message ?? (r.ok ? "Refreshed." : `Refreshed with gaps: ${(r.results ?? []).filter((x) => !x.ok).map((x) => x.provider).join(", ")}`));
      reloadStatus();
    } catch (e) { say((e as Error).message); } finally { setBusy(false); }
  };
  const release = async (p: string) => {
    try { await post(`/api/quarantine/${p}/release`, {}); say(`${p} released from quarantine.`); reloadStatus(); } catch (e) { say((e as Error).message); }
  };

  return (
    <div className="grid g-sec">
      <Panel title="Data sources" id="providers" className="span-all"
        actions={<button className="btn sm primary" type="button" disabled={busy || status.sample} onClick={refresh} title={status.sample ? "The sample workspace never fetches" : undefined}>{busy ? "Refreshing…" : "Refresh market data"}</button>}
        note="Every source has its terms recorded with the date they were read. Rejected sources are listed so you can see why they are not used. Fetched data stays on this computer.">
        <div className="scroll-x">
          <table className="t">
            <thead><tr><th>Source</th><th>State</th><th>Key</th><th>Last fetch</th><th className="r">Requests 24 h</th><th>Limits</th><th>Sharing</th><th>Terms read</th></tr></thead>
            <tbody>
              {providers.map((p) => (
                <tr key={p.id}>
                  <td style={{ whiteSpace: "normal", minWidth: 220 }}>
                    <details>
                      <summary>{p.name}</summary>
                      <p className="small" style={{ margin: "6px 0" }}>{p.covers?.join(", ")}</p>
                      <p className="small muted" style={{ margin: "0 0 6px" }}>{p.route}</p>
                      <p className="small" style={{ margin: "0 0 6px" }}>{p.terms}</p>
                      {p.terms_url ? <a className="small" href={p.terms_url} target="_blank" rel="noreferrer noopener">Terms</a> : null}
                    </details>
                  </td>
                  <td><span className={`badge ${STATE_BADGE[p.state] ?? "b-missing"}`}>{p.state}</span>{p.quarantined ? <><br /><span className="badge b-suspect" title={p.quarantined.reason}>quarantined</span> <button className="linklike small" type="button" onClick={() => release(p.id)}>release</button></> : null}</td>
                  <td className="small">{p.key ? (p.key_present ? <span className="ok">{p.key} stored</span> : <span className="muted">{p.key} not set</span>) : "none needed"}</td>
                  <td className="mono small">{p.last_fetch ? <>{date(lang, p.last_fetch.at, true)} {p.last_fetch.ok ? "" : <span className="no">({p.last_fetch.kind ?? "failed"})</span>}</> : "never"}</td>
                  <td className="r mono">{p.requests_24h}</td>
                  <td className="mono small">{p.limits ? Object.entries(p.limits).map(([k, v]) => `${v}/${k.replace("per_", "")}`).join(", ") : "·"}</td>
                  <td className="small">{p.redistribution}</td>
                  <td className="mono small">{p.checked}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel title="Keys" id="keys" note="Kept in an encrypted file on this computer, locked by a key in the system keychain where there is one. Names only: values are never shown, logged or sent anywhere except to their own provider.">
        <table className="t">
          <tbody>{status.keys.map((k) => <tr key={k.name}><td className="mono">{k.name}</td><td>{k.provider}</td><td>{k.present ? <span className="ok">stored</span> : <span className="muted">not set</span>}</td></tr>)}</tbody>
        </table>
        <div className="panel-note">Add or change a key from a terminal: <span className="mono">uv run contrastia vault set NAME</span></div>
      </Panel>

      <LayoutsPanel />

      <Panel title="This workspace" id="ws">
        <dl className="kv panel-b">
          <dt>Workspace</dt><dd>{status.workspace}{status.sample ? " (invented data)" : ""}</dd>
          <dt>Records stored</dt><dd className="mono">{status.records.toLocaleString(lang === "es" ? "es-AR" : "en-US")}</dd>
          <dt>Key vault</dt><dd>{status.vault_ok ? <span className="ok">opens</span> : <span className="no">cannot open</span>}{status.vault_backend ? <span className="muted"> · key in {status.vault_backend === "keyring" ? "system keychain" : status.vault_backend === "passphrase" ? "passphrase" : "key file"}</span> : null}</dd>
          <dt>Journal chain</dt><dd>{status.journal_chain.ok ? <span className="ok">intact ({status.journal_chain.checked})</span> : <span className="no">broken</span>}</dd>
          <dt>Research engine</dt><dd>{status.engine.connected ? `${status.engine.name}, contract ${status.engine.contract}` : status.engine.message ?? "not connected"}</dd>
          <dt>Version</dt><dd className="mono">{status.version}</dd>
        </dl>
        {status.errors.length ? (
          <div className="panel-b" style={{ borderTop: "1px solid var(--line)" }}>
            <h3 className="small muted" style={{ margin: "0 0 6px" }}>Recent errors</h3>
            <ul className="checks">{(status.errors as { at: string; provider: string; message: string }[]).slice(0, 8).map((e, i) => <li key={i}><span className="no">✕</span><span className="small"><span className="mono">{e.at?.slice(0, 16)}</span> {e.provider}: {e.message}</span></li>)}</ul>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
