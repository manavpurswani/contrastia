import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { DICTS, type Dict, type Lang } from "./i18n";
import type { ViewId } from "./types";

export type Theme = "light" | "dark";

export interface TradeDraft { subject: string; side: "buy" | "sell"; quantity: number }

interface Ctx {
  lang: Lang; setLang: (l: Lang) => void; t: Dict;
  theme: Theme; setTheme: (t: Theme) => void;
  view: ViewId; go: (v: ViewId, ticker?: string) => void;
  ticker: string | null; setTicker: (t: string) => void;
  asOf: string | null; setAsOf: (d: string | null) => void;
  prov: string | null; openProv: (id: string | null) => void;
  palette: boolean; setPalette: (o: boolean, seed?: string) => void; paletteSeed: string;
  help: boolean; setHelp: (o: boolean) => void;
  toast: string | null; say: (m: string) => void;
  trade: TradeDraft | null; setTrade: (d: TradeDraft | null) => void;
  noteSeed: { kind: "note" | "thesis"; subject?: string; text?: string } | null;
  setNoteSeed: (n: Ctx["noteSeed"]) => void;
  narrow: boolean;
}

const C = createContext<Ctx | null>(null);

const VIEW_IDS: ViewId[] = ["morning", "security", "valuation", "portfolio", "macro", "journal", "research", "screener", "sources", "privacy", "terms"];

function readHash(): { view: ViewId; ticker: string | null } {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/");
  const v = (VIEW_IDS as string[]).includes(parts[0]) ? (parts[0] as ViewId) : "morning";
  const tk = parts[1] ? decodeURIComponent(parts[1]).toUpperCase().replace(/[^A-Z0-9.\-:_]/g, "").slice(0, 24) : null;
  return { view: v, ticker: tk };
}

function initialTheme(): Theme {
  const s = localStorage.getItem("contrastia.theme");
  if (s === "light" || s === "dark") return s;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function initialLang(): Lang {
  const s = localStorage.getItem("contrastia.lang");
  if (s === "en" || s === "es") return s;
  return navigator.language.toLowerCase().startsWith("es") ? "es" : "en";
}

export function StateProvider({ children }: { children: ReactNode }) {
  const first = readHash();
  const [lang, setLangS] = useState<Lang>(initialLang);
  const [theme, setThemeS] = useState<Theme>(initialTheme);
  const [view, setView] = useState<ViewId>(first.view);
  const [ticker, setTickerS] = useState<string | null>(first.ticker ?? localStorage.getItem("contrastia.ticker"));
  const [asOf, setAsOf] = useState<string | null>(null);
  const [prov, openProv] = useState<string | null>(null);
  const [palette, setPaletteS] = useState(false);
  const [paletteSeed, setPaletteSeed] = useState("");
  const [help, setHelp] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [trade, setTrade] = useState<TradeDraft | null>(null);
  const [noteSeed, setNoteSeed] = useState<Ctx["noteSeed"]>(null);
  const [narrow, setNarrow] = useState(() => window.matchMedia("(max-width: 720px)").matches);

  useEffect(() => {
    const m = window.matchMedia("(max-width: 720px)");
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("contrastia.theme", theme);
  }, [theme]);
  useEffect(() => {
    document.documentElement.lang = lang === "es" ? "es-AR" : "en";
    localStorage.setItem("contrastia.lang", lang);
  }, [lang]);

  useEffect(() => {
    const h = `#/${view}${ticker && (view === "security" || view === "valuation") ? "/" + encodeURIComponent(ticker) : ""}`;
    if (window.location.hash !== h) window.history.replaceState(null, "", h);
  }, [view, ticker]);

  useEffect(() => {
    const on = () => {
      const r = readHash();
      setView(r.view);
      if (r.ticker) setTickerS(r.ticker);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const setTicker = useCallback((tk: string) => {
    const clean = tk.toUpperCase();
    setTickerS(clean);
    localStorage.setItem("contrastia.ticker", clean);
  }, []);
  const go = useCallback((v: ViewId, tk?: string) => {
    if (tk) setTicker(tk);
    setView(v);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, [setTicker]);
  const say = useCallback((m: string) => {
    setToast(m);
    window.setTimeout(() => setToast((cur) => (cur === m ? null : cur)), 3200);
  }, []);
  const setPalette = useCallback((o: boolean, seed = "") => {
    setPaletteSeed(seed);
    setPaletteS(o);
  }, []);

  const value = useMemo<Ctx>(() => ({
    lang, setLang: setLangS, t: DICTS[lang], theme, setTheme: setThemeS, view, go, ticker, setTicker,
    asOf, setAsOf, prov, openProv, palette, setPalette, paletteSeed, help, setHelp, toast, say,
    trade, setTrade, noteSeed, setNoteSeed, narrow,
  }), [lang, theme, view, go, ticker, setTicker, asOf, prov, palette, setPalette, paletteSeed, help, toast, say, trade, noteSeed, narrow]);

  return <C.Provider value={value}>{children}</C.Provider>;
}

export function useApp(): Ctx {
  const c = useContext(C);
  if (!c) throw new Error("useApp outside provider");
  return c;
}
