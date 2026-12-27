import type { ViewProps } from "../App";
import { useApp } from "../state";

/* Written from what the code does (src/contrastia/connectors, store, vault, api). Drafts for legal review. */

export function Privacy({ status }: ViewProps) {
  const { lang } = useApp();
  if (lang === "es") {
    return (
      <section className="panel"><div className="prose">
        <p className="draft">Borrador para revisión legal</p>
        <h1>Tus datos</h1>
        <p>Contrastia corre en tu computadora. No tiene cuentas, ni analítica, ni servidor propio. Nadie que no seas vos ve lo que guardás.</p>
        <h2>Qué se guarda y dónde</h2>
        <p>Todo queda en la carpeta <span className="mono">data/</span> del programa: los datos de mercado bajados, el diario, las carteras de práctica y las alertas. Las claves de las fuentes se guardan cifradas en <span className="mono">data/vault.enc</span>, con la llave en <span className="mono">.secrets/vault.key</span>. El navegador guarda tres preferencias en su almacenamiento local: tema, idioma y último ticker. No hay cookies.</p>
        <h2>Qué sale de tu computadora</h2>
        <p>Solo los pedidos a cada fuente de datos, con la clave de esa fuente y nada más: FRED recibe tu clave de FRED; la SEC recibe el User-Agent que declaraste (normalmente un nombre y un correo, como exige la SEC); Massive recibe tu clave de Massive y Alpha Vantage la suya, si la cargaste. BCRA, Bluelytics, DolarApi, datos.gob.ar y el Banco Mundial (precios mensuales del oro, la plata y el cobre) no reciben ninguna clave. Cada fuente ve tu dirección IP, como cualquier sitio web.</p>
        <h2>Borrar</h2>
        <p>Borrar la carpeta <span className="mono">data/</span> borra todo. Para borrar lo bajado de una sola fuente: <span className="mono">uv run contrastia purge &lt;fuente&gt;</span>. El diario y las operaciones no se pueden editar desde la app a propósito, pero el archivo es tuyo.</p>
        {status?.sample ? <p>Este es el espacio de ejemplo: los datos son inventados y no se baja nada.</p> : null}
      </div></section>
    );
  }
  return (
    <section className="panel"><div className="prose">
      <p className="draft">Draft for legal review</p>
      <h1>Your data</h1>
      <p>Contrastia runs on your computer. It has no accounts, no analytics and no server of its own. Nobody but you sees what you keep in it.</p>
      <h2>What is stored, and where</h2>
      <p>Everything stays in the program&apos;s <span className="mono">data/</span> folder: downloaded market data, the journal, the paper books and the alerts. Provider keys are kept encrypted in <span className="mono">data/vault.enc</span>, with the key file in <span className="mono">.secrets/vault.key</span>. Your browser keeps three preferences in its local storage: theme, language and the last ticker. There are no cookies.</p>
      <h2>What leaves your computer</h2>
      <p>Only requests to each data source, carrying that source&apos;s own key and nothing else. FRED receives your FRED key. The SEC receives the User-Agent you declared (usually a name and an email address, which the SEC requires). Massive receives your Massive key, and Alpha Vantage its key if you added one. BCRA, Bluelytics, DolarApi, datos.gob.ar and the World Bank (monthly gold, silver and copper prices) receive no key. Each source sees your IP address, as any website does.</p>
      <h2>Deleting</h2>
      <p>Deleting the <span className="mono">data/</span> folder deletes everything. To delete what came from one source: <span className="mono">uv run contrastia purge &lt;source&gt;</span>. The app deliberately cannot edit journal entries or trades, but the files are yours.</p>
      {status?.sample ? <p>This is the sample workspace: its data is invented and nothing is fetched.</p> : null}
    </div></section>
  );
}

export function Terms(_: ViewProps) {
  const { lang } = useApp();
  if (lang === "es") {
    return (
      <section className="panel"><div className="prose">
        <p className="draft">Borrador para revisión legal</p>
        <h1>Términos</h1>
        <p>Contrastia es software libre bajo la licencia Apache 2.0. Se ofrece tal cual, sin garantías.</p>
        <h2>No es asesoramiento</h2>
        <p>Es una herramienta de investigación. Nada de lo que muestra es una recomendación de comprar o vender. Las operaciones son de práctica: el programa no tiene conexión con ningún bróker y no puede enviar órdenes.</p>
        <h2>Las condiciones de cada fuente siguen valiendo</h2>
        <p>Los datos que bajás quedan sujetos a las condiciones de su fuente. Algunas solo permiten uso personal y no permiten compartir los datos (por ejemplo Massive y algunas series de FRED). La vista Fuentes muestra las condiciones de cada una y la fecha en que se leyeron. Exportar te avisa cuando una fuente no permite compartir.</p>
        <p>This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.</p>
      </div></section>
    );
  }
  return (
    <section className="panel"><div className="prose">
      <p className="draft">Draft for legal review</p>
      <h1>Terms</h1>
      <p>Contrastia is open-source software under the Apache License 2.0. It comes as is, without warranty.</p>
      <h2>Not advice</h2>
      <p>It is a research tool. Nothing it shows is a recommendation to buy or sell. Trades are paper only: the program has no broker connection and cannot send an order.</p>
      <h2>Each source&apos;s terms still apply</h2>
      <p>Data you download stays under its source&apos;s terms. Some allow personal use only and forbid passing the data on (Massive, and some FRED series, for example). The Sources view shows each source&apos;s terms and the date they were read. Export warns you when a source does not allow sharing.</p>
      <p>This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.</p>
    </div></section>
  );
}
