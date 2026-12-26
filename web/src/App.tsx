import { AnimatePresence, motion, MotionConfig } from "framer-motion";
import { useEffect } from "react";
import { useGet } from "./api";
import { CommandBar } from "./components/CommandBar";
import { Help } from "./components/Help";
import { ProvenanceDrawer } from "./components/Provenance";
import { useApp } from "./state";
import { VIEWS } from "./types";
import { Journal } from "./views/Journal";
import { Macro } from "./views/Macro";
import { Morning } from "./views/Morning";
import { Portfolio } from "./views/Portfolio";
import { Privacy, Terms } from "./views/Legal";
import { Research } from "./views/Research";
import { Security } from "./views/Security";
import { Sources } from "./views/Sources";
import { Valuation } from "./views/Valuation";

export interface StatusPayload {
  workspace: string; sample: boolean; version: string; records: number; vault_ok: boolean;
  keys: { name: string; provider: string; present: boolean }[];
  engine: { connected: boolean; name?: string; fake?: boolean; contract?: string; message?: string; feeds?: unknown[] };
  providers: Record<string, unknown>[];
  refreshing: null | Record<string, unknown>;
  errors: Record<string, unknown>[];
  journal_chain: { ok: boolean; checked: number };
}

function typing(el: EventTarget | null): boolean {
  const e = el as HTMLElement | null;
  if (!e) return false;
  const tag = e.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.isContentEditable;
}

export function App() {
  const app = useApp();
  const { t, view, go, palette, setPalette, help, setHelp, prov, theme, setTheme, lang, setLang, asOf, setAsOf, toast } = app;
  const status = useGet<StatusPayload>("/api/status");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(!palette); return; }
      if (palette || help || prov || typing(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { e.preventDefault(); setPalette(true); return; }
      if (e.key === "?") { e.preventDefault(); setHelp(true); return; }
      const v = VIEWS.find((x) => x.key === e.key);
      if (v) { e.preventDefault(); go(v.id); return; }
      if (e.key === "T" && e.shiftKey) { setTheme(theme === "dark" ? "light" : "dark"); return; }
      if (e.key === "L" && e.shiftKey) { setLang(lang === "en" ? "es" : "en"); return; }
      if (/^[a-zA-Z]$/.test(e.key) && !e.shiftKey) { e.preventDefault(); setPalette(true, e.key.toUpperCase()); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [palette, help, prov, go, setPalette, setHelp, theme, setTheme, lang, setLang]);

  const s = status.data;
  const View = { morning: Morning, security: Security, valuation: Valuation, portfolio: Portfolio, macro: Macro, journal: Journal, research: Research, sources: Sources, privacy: Privacy, terms: Terms }[view];

  return (
    <MotionConfig reducedMotion="user">
      <div className="shell">
        <a href="#main" className="sr-only">Skip to content</a>
        <header className="topbar">
          <div className="brand" title="Meridian is a working name">
            <b>Meridian</b><span>{t.workingName}</span>
          </div>
          <button type="button" className="cmd-trigger" onClick={() => setPalette(true)} aria-label={t.commandHint} aria-keyshortcuts="Meta+K Control+K /">
            <span aria-hidden="true">›</span>
            <span className="grow">{t.commandHint}</span>
            <kbd>⌘K</kbd>
          </button>
          <div className="top-actions">
            <label className="asof" htmlFor="asof-input">
              <span>{t.asOf}</span>
              <input id="asof-input" type="date" value={asOf ?? ""} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setAsOf(e.target.value || null)} aria-label="As-of date (time travel)" />
            </label>
            <button type="button" className="iconbtn" onClick={() => setLang(lang === "en" ? "es" : "en")} aria-label={`${t.language}: ${lang === "en" ? "English" : "Español"}`} title="Shift L">
              {lang === "en" ? "EN" : "ES"}
            </button>
            <button type="button" className="iconbtn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={`${t.theme}: ${theme}`} title="Shift T">
              {theme === "dark" ? "☾" : "☀"}
            </button>
            <button type="button" className="iconbtn hide-narrow" onClick={() => setHelp(true)} aria-label={t.help} title="?">?</button>
          </div>
        </header>

        <nav className="tabs" aria-label="Views">
          {VIEWS.map((v) => (
            <button key={v.id} type="button" className="tab" aria-current={view === v.id ? "page" : undefined} onClick={() => go(v.id)} aria-keyshortcuts={v.key}>
              <span className="k" aria-hidden="true">{v.key}</span>{t.views[v.id]}
              {view === v.id ? <motion.span layoutId="tab-mark" className="tab-mark" transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }} /> : null}
            </button>
          ))}
        </nav>

        {s?.sample ? <div className="banner sample" role="note">{t.sampleBanner}</div> : null}
        {asOf ? (
          <div className="banner asof-b" role="status">
            <span>{t.asOfBanner(asOf)}</span>
            <button type="button" onClick={() => setAsOf(null)}>{t.clear}</button>
          </div>
        ) : null}
        {status.error ? <div className="banner asof-b" role="alert">{t.serverDown} {status.error.message}</div> : null}

        <main id="main" className="content" tabIndex={-1}>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={view} initial={{ y: 6 }} animate={{ y: 0 }} exit={{ y: 0 }} transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}>
              <View status={s} reloadStatus={status.reload} />
            </motion.div>
          </AnimatePresence>
        </main>

        <footer className="footer">
          <span>{t.notAdvice}</span>
          <span className="sp" />
          <span>{t.fredNotice}</span>
          <button type="button" className="linklike" onClick={() => go("privacy")}>{t.views.privacy}</button>
          <button type="button" className="linklike" onClick={() => go("terms")}>{t.views.terms}</button>
          {s ? <span className="mono">v {s.version}</span> : null}
        </footer>

        <CommandBar />
        <ProvenanceDrawer />
        <Help />
        <AnimatePresence>
          {toast ? (
            <motion.div className="toast" role="status" initial={{ opacity: 0, y: 8, x: "-50%" }} animate={{ opacity: 1, y: 0, x: "-50%" }} exit={{ opacity: 0, y: 4, x: "-50%" }} transition={{ duration: 0.16 }}>
              {toast}
            </motion.div>
          ) : null}
        </AnimatePresence>
      </div>
    </MotionConfig>
  );
}

export interface ViewProps { status: StatusPayload | null; reloadStatus: () => void }
