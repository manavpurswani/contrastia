import { useEffect, useRef } from "react";
import { useApp } from "../state";

const KEYS_EN: [string, string][] = [
  ["Open the command bar", "⌘K  /  Ctrl K  /  /"],
  ["Start typing a ticker", "any letter"],
  ["Switch view", "1 to 8"],
  ["Where a number comes from", "Enter on the number"],
  ["Close a card or dialog", "Esc"],
  ["Read a chart point by point", "← →  (Shift: 20 at a time)"],
  ["Chart point's source", "Enter on the chart"],
  ["Theme", "Shift T"],
  ["Language", "Shift L"],
  ["This list", "?"],
];
const KEYS_ES: [string, string][] = [
  ["Abrir la barra de comandos", "⌘K  /  Ctrl K  /  /"],
  ["Empezar a escribir un ticker", "cualquier letra"],
  ["Cambiar de vista", "1 a 8"],
  ["De dónde sale un número", "Enter sobre el número"],
  ["Cerrar una tarjeta o diálogo", "Esc"],
  ["Leer un gráfico punto a punto", "← →  (Shift: de a 20)"],
  ["Fuente del punto del gráfico", "Enter sobre el gráfico"],
  ["Tema", "Shift T"],
  ["Idioma", "Shift L"],
  ["Esta lista", "?"],
];

export function Help() {
  const { help, setHelp, lang, t } = useApp();
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!help) return;
    const back = document.activeElement as HTMLElement | null;
    window.setTimeout(() => btn.current?.focus(), 0);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setHelp(false); } };
    window.addEventListener("keydown", onKey, true);
    return () => { window.removeEventListener("keydown", onKey, true); back?.focus?.(); };
  }, [help, setHelp]);
  const keys = lang === "es" ? KEYS_ES : KEYS_EN;
  return (
    <>
      {help ? (
        <>
          <div className="scrim" style={{ zIndex: 50 }} onClick={() => setHelp(false)} />
          <div className="modal" role="dialog" aria-modal="true" aria-labelledby="help-h">
            <div className="drawer-h">
              <h2 id="help-h">{t.help}</h2>
              <button ref={btn} className="iconbtn" type="button" onClick={() => setHelp(false)}>{t.close} <kbd>Esc</kbd></button>
            </div>
            <div className="keys">
              {keys.map(([a, b]) => <div key={a}><span>{a}</span><span className="mono muted">{b}</span></div>)}
            </div>
            <p className="small muted" style={{ padding: "0 16px 16px", margin: 0 }}>
              {lang === "es"
                ? "Comandos: un ticker (AAPL), dcf GGAL, chart YPF, buy 10 MSFT, sell 5 AAPL, note texto, thesis, save nombre (guarda esta pantalla), alert AR:USD_BLUE moves 3%. Las operaciones son de práctica y piden confirmación."
                : "Commands: a ticker (AAPL), dcf GGAL, chart YPF, buy 10 MSFT, sell 5 AAPL, note some text, thesis, save a name (keeps this screen), alert AAPL above 200. Trades are paper and ask before saving."}
            </p>
          </div>
        </>
      ) : null}
    </>
  );
}
