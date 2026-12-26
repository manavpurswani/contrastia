import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { useGet } from "../api";
import { byUnit, date } from "../format";
import { useApp } from "../state";
import { Badge, ErrorBox, Skeleton } from "./bits";

interface ProvRec {
  id: string; subject: string; field: string; period: string; value: number | null; unit: string;
  provider: string; connector: string; request: string; retrieved_at: string; known_at: string;
  confirmed_at: string | null; status: string; display_status: string; raw_ref: string | null;
  note: string | null; formula: string | null; formula_text?: string | null; inputs: string[];
  provider_info: null | { name: string; route: string; terms: string; terms_url: string | null; checked: string; redistribution: string; attribution: string | null };
  versions: ProvRec[]; inputs_detail: ProvRec[];
  raw: null | { hash: string; size?: number; retrieved_at?: string };
}

/** The provenance card: what a number is, where it came from, when it was known, and how it was made. */
export function ProvenanceDrawer() {
  const { prov, openProv, t, lang } = useApp();
  const { data, error, loading, reload } = useGet<ProvRec>(prov ? `/api/provenance/${encodeURIComponent(prov)}` : null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (prov) {
      if (!opener.current) opener.current = document.activeElement;
      window.setTimeout(() => closeBtn.current?.focus(), 0);
    } else if (opener.current) {
      (opener.current as HTMLElement).focus?.();
      opener.current = null;
    }
  }, [prov]);

  useEffect(() => {
    if (!prov) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); openProv(null); } };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [prov, openProv]);

  const cite = (d: ProvRec) => {
    const who = d.provider_info?.name ?? d.provider;
    const txt = `${d.subject} ${d.field} ${d.period}: ${d.value} ${d.unit}. Source: ${who}${d.request ? ` (${d.request})` : ""}. Retrieved ${d.retrieved_at}. Record ${d.id}.${d.provider_info?.attribution ? " " + d.provider_info.attribution : ""}`;
    navigator.clipboard?.writeText(txt).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1600); }).catch(() => undefined);
  };

  return (
    <AnimatePresence>
      {prov ? (
        <>
          <motion.div key="scrim" className="scrim" onClick={() => openProv(null)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.14 }} />
          <motion.aside
            key="drawer"
            className="drawer"
            role="dialog"
            aria-modal="true"
            aria-labelledby="prov-h"
            initial={{ x: 32, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 24, opacity: 0 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
          >
            <div className="drawer-h">
              <h2 id="prov-h">{t.provenance}</h2>
              <button ref={closeBtn} className="iconbtn" type="button" onClick={() => openProv(null)} aria-label={t.close}>
                {t.close} <kbd>Esc</kbd>
              </button>
            </div>
            <div className="drawer-b">
              <ErrorBox error={error} onRetry={reload} />
              {loading && !data ? <Skeleton rows={8} /> : null}
              {data ? (
                <>
                  <div>
                    <div className="muted small mono">{data.subject} · {data.field} · {data.period}</div>
                    <div className="bigval n">{byUnit(lang, data.value, data.unit)} <span className="small muted">{data.unit}</span></div>
                    <div style={{ display: "flex", gap: 6, marginTop: 4, flexWrap: "wrap" }}>
                      <Badge status={data.display_status} always />
                      {data.versions.length > 1 ? <Badge status="restated" always /> : null}
                    </div>
                    <p className="small muted" style={{ margin: "6px 0 0" }}>{t.statusHelp[data.display_status]}</p>
                    {data.note ? <p className="small" style={{ margin: "6px 0 0" }}>{data.note}</p> : null}
                  </div>

                  <dl className="kv">
                    <dt>{t.provider}</dt><dd>{data.provider_info?.name ?? data.provider}</dd>
                    {data.provider_info?.route ? (<><dt>Route</dt><dd className="small">{data.provider_info.route}</dd></>) : null}
                    <dt>{t.known}</dt><dd className="n">{date(lang, data.known_at, true)}</dd>
                    <dt>{t.retrieved}</dt><dd className="n">{date(lang, data.retrieved_at, true)}</dd>
                    {data.confirmed_at ? (<><dt>{t.confirmed}</dt><dd className="n">{date(lang, data.confirmed_at, true)}</dd></>) : null}
                    <dt>{t.connector}</dt><dd className="small">{data.connector}</dd>
                    <dt>Record</dt><dd className="n small">{data.id}</dd>
                  </dl>

                  {data.request ? (<div><h3>{t.request}</h3><div className="code">{data.request}</div></div>) : null}

                  {data.formula ? (
                    <div>
                      <h3>{t.formula}</h3>
                      <div className="code">{data.formula}{data.formula_text ? `: ${data.formula_text}` : ""}</div>
                      <p className="small muted" style={{ margin: "6px 0" }}>{t.derivedFrom}</p>
                      <table className="t">
                        <thead><tr><th>{t.inputs}</th><th className="r">{t.value}</th><th>{t.provider}</th></tr></thead>
                        <tbody>
                          {data.inputs_detail.map((x) => (
                            <tr key={x.id}>
                              <td><button className="linklike" type="button" onClick={() => openProv(x.id)}>{x.subject} {x.field} {x.period}</button></td>
                              <td className="r n">{byUnit(lang, x.value, x.unit)}</td>
                              <td>{x.provider}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}

                  {data.versions.length > 1 ? (
                    <div>
                      <h3>{t.versions}</h3>
                      <table className="t">
                        <thead><tr><th>{t.known}</th><th className="r">{t.value}</th><th>{t.provider}</th></tr></thead>
                        <tbody>
                          {data.versions.map((v) => (
                            <tr key={v.id} aria-current={v.id === data.id ? "true" : undefined}>
                              <td className="n">{date(lang, v.known_at)}</td>
                              <td className="r n">{v.id === data.id ? <b>{byUnit(lang, v.value, v.unit)}</b> : byUnit(lang, v.value, v.unit)}</td>
                              <td>{v.provider}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}

                  {data.raw ? (
                    <div>
                      <h3>{t.raw}</h3>
                      <div className="code">sha256 {data.raw_ref}{data.raw.size ? ` · ${data.raw.size} bytes` : ""}{data.raw.retrieved_at ? ` · ${data.raw.retrieved_at}` : ""}</div>
                      <p className="small muted" style={{ margin: "4px 0 0" }}>Kept once, compressed, never edited. Recorded values can be re-parsed from it.</p>
                    </div>
                  ) : null}

                  {data.provider_info ? (
                    <div>
                      <h3>{t.terms_}</h3>
                      <p className="small" style={{ margin: 0 }}>{data.provider_info.terms}</p>
                      <dl className="kv" style={{ marginTop: 6 }}>
                        <dt>{t.redistribution}</dt><dd>{data.provider_info.redistribution}</dd>
                        <dt>{t.checked}</dt><dd className="n">{data.provider_info.checked}</dd>
                        {data.provider_info.attribution ? (<><dt>{t.attribution}</dt><dd className="small">{data.provider_info.attribution}</dd></>) : null}
                      </dl>
                      {data.provider_info.terms_url ? <a className="small" href={data.provider_info.terms_url} target="_blank" rel="noreferrer noopener">{data.provider_info.terms_url}</a> : null}
                    </div>
                  ) : null}

                  <div><button className="btn sm" type="button" onClick={() => cite(data)}>{copied ? t.copied : t.copyCitation}</button></div>
                </>
              ) : null}
            </div>
          </motion.aside>
        </>
      ) : null}
    </AnimatePresence>
  );
}
