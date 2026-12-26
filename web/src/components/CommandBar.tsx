/*
 * Command bar. Structure and keyboard behaviour adapted from "Command Palette" by
 * PrequelUI Animate (MIT), found on 21st.dev (https://21st.dev/@infiniterraetincelle/components/command-palette).
 * Restyled to Meridian's tokens, tweens instead of springs, no backdrop blur, and wired to
 * live ticker search and terminal commands.
 */
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useMemo, useRef, useState } from "react";
import { get } from "../api";
import { useApp } from "../state";
import { VIEWS, type ViewId } from "../types";

export interface Cmd { id: string; label: string; hint?: string; group: string; keys?: string; run: () => void; words?: string }

interface Hit { subject: string; name: string; stored: boolean }

const TICKER = /^[A-Za-z][A-Za-z0-9.\-]{0,11}$/;

export function CommandBar() {
  const app = useApp();
  const { palette, setPalette, paletteSeed, t, go, lang, setLang, theme, setTheme, setHelp, setAsOf, setTrade, setNoteSeed, ticker } = app;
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
    const m = raw.match(/^(dcf|val|chart|buy|sell|note|thesis)\s*(.*)$/i);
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

    for (const h of hits.slice(0, 7)) {
      out.push({ id: "tk-" + h.subject, group: "Tickers", label: h.subject, hint: h.name + (h.stored ? "" : " · not fetched yet"), keys: "↵", run: () => go("security", h.subject), words: h.subject + " " + h.name });
      if (out.filter((o) => o.group === "Tickers").length === 1) {
        out.push({ id: "tkv-" + h.subject, group: "Tickers", label: `${h.subject} valuation`, hint: "Discounted cash flow with every input sourced", run: () => go("valuation", h.subject), words: h.subject + " dcf valuation" });
      }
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

    if (!raw || m) return out.filter((o) => !m || ["Paper", "Journal", "Go", "Tickers"].includes(o.group) && (o.id === "trade" || o.id === "note" || o.id.startsWith("dcf-") || o.id.startsWith("chart-") || o.group === "Tickers"));
    const needle = raw.toLowerCase();
    return out.filter((o) => o.group === "Tickers" || (o.label + " " + (o.hint ?? "") + " " + (o.words ?? "") + " " + o.group).toLowerCase().includes(needle));
  }, [q, hits, t, theme, lang, ticker, go, setHelp, setTheme, setLang, setAsOf, setTrade, setNoteSeed]);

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
    <AnimatePresence>
      {palette ? (
        <motion.div className="palette-wrap" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.12 }}>
          <div className="scrim" onClick={() => setPalette(false)} aria-hidden="true" />
          <motion.div
            className="palette"
            role="dialog"
            aria-modal="true"
            aria-label="Command bar"
            initial={{ opacity: 0, scale: 0.98, y: -6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.99, y: -4 }}
            transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
          >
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
                <div className="empty">{TICKER.test(q.trim()) ? `Press Enter to open ${q.trim().toUpperCase()}.` : "No matching command. Try a ticker, or: dcf, buy, sell, note, thesis."}</div>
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
                        {on ? <motion.span layoutId="cmd-hl" className="hl" transition={{ duration: 0.12, ease: "easeOut" }} /> : null}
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
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
