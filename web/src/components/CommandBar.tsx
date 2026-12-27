/*
 * Command bar. Structure and keyboard behaviour adapted from "Command Palette" by
 * PrequelUI Animate (MIT), found on 21st.dev (https://21st.dev/@infiniterraetincelle/components/command-palette).
 * Restyled to Contrastia's tokens, no backdrop blur, no open animation (it is opened from the
 * keyboard many times a day), and wired to
 * live ticker search and terminal commands.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { get, post } from "../api";
import { useApp } from "../state";
import { VIEWS, type ViewId } from "../types";

export interface Cmd { id: string; label: string; hint?: string; group: string; keys?: string; run: () => void; words?: string }

interface Hit { subject: string; name: string; stored: boolean }
export interface Layout { name: string; view: ViewId; ticker: string | null; as_of: string | null; saved_at: string }

const ALERT_RE = /^([A-Za-z0-9][A-Za-z0-9.:_\-]*)\s+(above|below|over|under|moves?)\s+(\d+(?:[.,]\d+)?)\s*(%?)$/i;

const TICKER = /^[A-Za-z][A-Za-z0-9.\-]{0,11}$/;

export function CommandBar() {
  const app = useApp();
  const { palette, setPalette, paletteSeed, t, go, lang, setLang, theme, setTheme, setHelp, setAsOf, setTrade, setNoteSeed, ticker, view, asOf, say } = app;
  const [layouts, setLayouts] = useState<Layout[]>([]);
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const [hits, setHits] = useState<Hit[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const opener = useRef<Element | null>(null);
  const rows = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (palette) {
      opener.current = document.activeElement;
      setQ(paletteSeed);
      setActive(0);
      window.setTimeout(() => input.current?.focus(), 0);
    } else if (opener.current) {
      (opener.current as HTMLElement).focus?.();
      opener.current = null;
    }
  }, [palette, paletteSeed]);

  useEffect(() => {
    if (palette) get<Layout[]>("/api/layouts").then(setLayouts).catch(() => setLayouts([]));
  }, [palette]);

  // live ticker search, debounced
  useEffect(() => {
    const word = q.trim().split(/\s+/).pop() ?? "";
    if (!palette || word.length < 1 || !TICKER.test(word)) { setHits([]); return; }
    const h = window.setTimeout(() => {
      get<Hit[]>(`/api/search?q=${encodeURIComponent(word)}`).then(setHits).catch(() => setHits([]));
    }, 90);
    return () => window.clearTimeout(h);
  }, [q, palette]);

  const items: Cmd[] = useMemo(() => {
    const out: Cmd[] = [];
    const raw = q.trim();
    const m = raw.match(/^(dcf|val|chart|buy|sell|note|thesis|save|alert)\s*(.*)$/i);
    const verb = m?.[1].toLowerCase();
    const rest = m?.[2] ?? "";

    if (verb === "buy" || verb === "sell") {
      const mm = rest.match(/^(\d+(?:\.\d+)?)\s+([A-Za-z][A-Za-z0-9.\-]*)$/) || rest.match(/^([A-Za-z][A-Za-z0-9.\-]*)\s+(\d+(?:\.\d+)?)$/);
      const qty = mm ? Number(/^\d/.test(mm[1]) ? mm[1] : mm[2]) : 0;
      const sym = mm ? (/^\d/.test(mm[1]) ? mm[2] : mm[1]).toUpperCase() : (rest.toUpperCase() || ticker || "");
      out.push({ id: "trade", group: "Paper", label: `Paper ${verb} ${qty || ""} ${sym}`.replace(/\s+/g, " "), hint: "Opens the paper ticket with its checks. Nothing is sent until you confirm.", run: () => { setTrade({ subject: sym, side: verb, quantity: qty }); go("portfolio"); } });
    }
    if (verb === "note" || verb === "thesis") {
      out.push({ id: "note", group: "Journal", label: verb === "thesis" ? "New thesis" : `New note${rest ? ": " + rest.slice(0, 40) : ""}`, hint: verb === "thesis" ? "A claim and what would prove it wrong" : "Saved to the append-only journal", run: () => { setNoteSeed({ kind: verb, text: rest, subject: ticker ?? undefined }); go("journal"); } });
    }
    if ((verb === "dcf" || verb === "val") && rest) {
      out.push({ id: "dcf-x", group: "Go", label: `Valuation for ${rest.toUpperCase()}`, run: () => go("valuation", rest.toUpperCase()) });
    }
    if (verb === "chart" && rest) {
      out.push({ id: "chart-x", group: "Go", label: `Chart ${rest.toUpperCase()}`, run: () => go("security", rest.toUpperCase()) });
    }

    if (verb === "save") {
      const name = rest.trim().slice(0, 40);
      const tk = view === "security" || view === "valuation" ? ticker : null;
      const what = [t.views[view], tk, asOf ? `as of ${asOf}` : null].filter(Boolean).join(" · ");
      out.push({
        id: "save-layout", group: "Layouts", label: name ? `Save this screen as "${name}"` : "Save this screen: type a name after save",
        hint: what, run: () => {
          if (!name) { setPalette(true, "save "); return; }
          post<Layout>("/api/layouts", { name, view, ticker: tk, as_of: asOf }).then(() => say(`Layout "${name}" saved. Find it in the command bar.`)).catch((e: Error) => say(e.message));
        },
      });
    }
    if (verb === "alert") {
      const am = rest.trim().match(ALERT_RE);
      if (am) {
        const subj = am[1].toUpperCase();
        const word = am[2].toLowerCase();
        const n = am[3].replace(",", ".");
        const kind = word === "above" || word === "over" ? "above" : word === "below" || word === "under" ? "below" : am[4] ? "move_pct" : "move_abs";
        const label = kind === "above" ? `${subj} is above ${n}` : kind === "below" ? `${subj} is below ${n}` : `${subj} moves ${n}${am[4] ? "%" : ""} or more in one step`;
        out.push({ id: "alert-new", group: "Alerts", label: `New alert: ${label}`, hint: "Checked on stored data each time the morning screen loads", run: () => {
          post("/api/alerts", { subject: subj, kind, threshold: n }).then(() => say(`Alert saved: ${label}.`)).catch((e: Error) => say(e.message));
        } });
      } else {
        out.push({ id: "alert-new", group: "Alerts", label: "New alert: for example alert AAPL above 200, alert AR:USD_BLUE moves 3%", hint: "Or open the alerts form on the morning screen", run: () => { go("morning"); window.setTimeout(() => document.getElementById("alert-subject")?.focus(), 60); } });
      }
    }

    for (const h of hits.slice(0, 7)) {
      out.push({ id: "tk-" + h.subject, group: "Tickers", label: h.subject, hint: h.name + (h.stored ? "" : " · not fetched yet"), keys: "↵", run: () => go("security", h.subject), words: h.subject + " " + h.name });
      if (out.filter((o) => o.group === "Tickers").length === 1) {
        out.push({ id: "tkv-" + h.subject, group: "Tickers", label: `${h.subject} valuation`, hint: "Discounted cash flow with every input sourced", run: () => go("valuation", h.subject), words: h.subject + " dcf valuation" });
      }
    }

    for (const l of layouts) {
      out.push({
        id: "lay-" + l.name, group: "Layouts", label: `Layout: ${l.name}`,
        hint: [t.views[l.view], l.ticker, l.as_of ? `as of ${l.as_of}` : null].filter(Boolean).join(" · "),
        run: () => { go(l.view, l.ticker ?? undefined); setAsOf(l.as_of ?? null); }, words: "layout saved " + l.name,
      });
    }

    VIEWS.forEach((v) => out.push({ id: "v-" + v.id, group: "Views", label: t.views[v.id as ViewId], keys: v.key, run: () => go(v.id), words: v.id }));

    out.push(
      { id: "help", group: "Settings", label: t.help, keys: "?", run: () => setHelp(true), words: "help keys shortcuts ayuda teclado" },
      { id: "theme", group: "Settings", label: `${t.theme}: ${theme === "dark" ? "light" : "dark"}`, keys: "⇧T", run: () => setTheme(theme === "dark" ? "light" : "dark"), words: "theme dark light tema oscuro claro" },
      { id: "lang", group: "Settings", label: lang === "en" ? "Español" : "English", keys: "⇧L", run: () => setLang(lang === "en" ? "es" : "en"), words: "language idioma spanish english español" },
      { id: "asof", group: "Settings", label: "Time travel: pick an as-of date", hint: "Shows only what was known on that day", run: () => window.setTimeout(() => document.getElementById("asof-input")?.focus(), 30), words: "as of time travel history fecha" },
      { id: "asof-clear", group: "Settings", label: "Back to today", run: () => setAsOf(null), words: "today now hoy clear" },
      { id: "new-note", group: "Journal", label: "New note", run: () => { setNoteSeed({ kind: "note", subject: ticker ?? undefined }); go("journal"); }, words: "note journal diario nota" },
      { id: "new-thesis", group: "Journal", label: "New thesis", hint: "A claim and what would prove it wrong", run: () => { setNoteSeed({ kind: "thesis", subject: ticker ?? undefined }); go("journal"); }, words: "thesis tesis" },
      { id: "privacy", group: "About", label: t.views.privacy, run: () => go("privacy"), words: "privacy data datos privacidad" },
      { id: "terms", group: "About", label: t.views.terms, run: () => go("terms"), words: "terms términos" },
    );

    if (!raw || m) return out.filter((o) => !m || ["Paper", "Journal", "Go", "Tickers"].includes(o.group) && (o.id === "trade" || o.id === "note" || o.id.startsWith("dcf-") || o.id.startsWith("chart-") || o.group === "Tickers") || o.id === "save-layout" || o.id === "alert-new");
    const needle = raw.toLowerCase();
    return out.filter((o) => o.group === "Tickers" || (o.label + " " + (o.hint ?? "") + " " + (o.words ?? "") + " " + o.group).toLowerCase().includes(needle));
  }, [q, hits, layouts, t, theme, lang, ticker, view, asOf, go, say, setPalette, setHelp, setTheme, setLang, setAsOf, setTrade, setNoteSeed]);

  const safe = items.length ? Math.min(active, items.length - 1) : -1;
  const cur = safe >= 0 ? items[safe] : undefined;

  useEffect(() => { if (cur) rows.current[cur.id]?.scrollIntoView({ block: "nearest" }); }, [cur]);

  const choose = (c: Cmd) => { setPalette(false); c.run(); };

  const onKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") { e.preventDefault(); setPalette(false); return; }
    if (e.key === "Tab") { e.preventDefault(); return; }
    if (!items.length) {
      if (e.key === "Enter" && TICKER.test(q.trim())) { setPalette(false); go("security", q.trim().toUpperCase()); }
      return;
    }
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((safe + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((safe - 1 + items.length) % items.length); }
    else if (e.key === "Home") { e.preventDefault(); setActive(0); }
    else if (e.key === "End") { e.preventDefault(); setActive(items.length - 1); }
    else if (e.key === "Enter" && cur) { e.preventDefault(); choose(cur); }
  };

  const groups: { name: string; items: Cmd[] }[] = [];
  for (const it of items) {
    const g = groups.find((x) => x.name === it.group);
    if (g) g.items.push(it); else groups.push({ name: it.group, items: [it] });
  }

  return (
    <>
      {palette ? (
        <div className="palette-wrap">
          <div className="scrim" onClick={() => setPalette(false)} aria-hidden="true" />
          <div className="palette" role="dialog" aria-modal="true" aria-label="Command bar">
            <div className="palette-in">
              <span aria-hidden="true" className="muted">›</span>
              <input
                ref={input}
                role="combobox"
                aria-expanded="true"
                aria-controls="cmd-list"
                aria-autocomplete="list"
                aria-activedescendant={cur ? "cmd-" + cur.id : undefined}
                aria-label={t.commandHint}
                placeholder={t.commandHint + ": AAPL, dcf GGAL, buy 10 MSFT, note…"}
                value={q}
                onChange={(e) => { setQ(e.target.value); setActive(0); }}
                onKeyDown={onKey}
                autoComplete="off"
                spellCheck={false}
              />
              <kbd>Esc</kbd>
            </div>
            <div id="cmd-list" role="listbox" aria-label="Commands" className="palette-list">
              {items.length === 0 ? (
                <div className="empty">{TICKER.test(q.trim()) ? `Press Enter to open ${q.trim().toUpperCase()}.` : "No matching command. Try a ticker, or: dcf, buy, sell, note, thesis, save, alert."}</div>
              ) : groups.map((g) => (
                <div key={g.name} role="group" aria-label={g.name}>
                  <div className="palette-g" aria-hidden="true">{g.name}</div>
                  {g.items.map((c) => {
                    const i = items.indexOf(c);
                    const on = i === safe;
                    return (
                      <button
                        key={c.id}
                        id={"cmd-" + c.id}
                        ref={(n) => { rows.current[c.id] = n; }}
                        type="button"
                        role="option"
                        aria-selected={on}
                        tabIndex={-1}
                        className="opt"
                        onMouseMove={() => setActive(i)}
                        onClick={() => choose(c)}
                      >
                        {on ? <span className="hl" /> : null}
                        <span className="l"><b className={c.group === "Tickers" ? "mono" : ""}>{c.label}</b>{c.hint ? <span>{c.hint}</span> : null}</span>
                        {c.keys ? <kbd>{c.keys}</kbd> : null}
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
            <div className="palette-f">
              <span><kbd>↑</kbd> <kbd>↓</kbd> move</span>
              <span><kbd>↵</kbd> open</span>
              <span><kbd>Esc</kbd> close</span>
              <span style={{ marginLeft: "auto" }}>Paper only. Nothing here can place a real order.</span>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
