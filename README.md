# Contrastia

A local research terminal for US and Argentine markets. It runs on your own computer, keeps
every number it shows tied to where it came from, and trades on paper only.

Built on the Open Data Platform (the `openbb-core` and `openbb-fred` packages from PyPI) plus
direct connectors to public sources. Not affiliated with any data provider.

**Research tool, not investment advice.** There is no broker connection and no code that can
send an order.

## What it does

- **Morning screen.** US indices, yields, oil, gold (World Bank monthly average), the dollar,
  and the Argentine official, blue, MEP and CCL rates with monthly inflation. Below it: what
  changed since the last close (big moves, stale or suspect data, reviews due, positions past
  their loss limit, engine labels) and your own alerts, each shown as met or not met.
- **Provenance on every number.** Press Enter on any number (or click it) to see the source,
  the exact request (keys redacted), when it was fetched, when it was known, the formula and
  inputs if it was calculated here, earlier versions if the source restated it, and the
  source's terms.
- **Time travel.** Pick an as-of date and every screen shows only what was known by then.
- **Security view.** Price chart (both sources when two disagree), filed fundamentals from SEC
  EDGAR, ratios with their inputs, filings, and a plain list of what is not covered yet.
- **Valuation.** A discounted cash flow model whose defaults come from filings, each with a
  link to its source, placeholders marked as placeholders, the growth the current price
  implies, and a sensitivity grid.
- **Paper books.** Fixed starting amount, a mandate file per book, fills at the next close
  with costs, guardrails (thesis first, cooling off, position and sector limits, no stale or
  suspect prices, drawdown pause, loss review), go-live criteria locked at the first trade,
  and risk and attribution with the formulas shown.
- **Screener.** Every security stored on this computer with returns, market cap, P/E, EV/EBIT,
  free cash flow yield, margin and revenue growth, each cell opening its inputs. Filter, sort,
  and save screens; saving under the same name keeps every earlier version.
- **Journal.** Notes, theses (a claim plus what would prove it wrong) and reviews. Entries
  are permanent and hash-chained; mistakes get a correction.
- **Research panels.** Read-only views of the research engine (attest-engine): ideas, labels,
  the rule behind each check and when it was registered, evidence, feeds, and a ledger check
  done here. The terminal works fully without the engine. See `docs/ENGINE-CONTRACT.md`.
- **Keyboard first.** Type a ticker anywhere, `1` to `9` switch views, `?` lists the keys.
  In the command bar, `save NAME` keeps the current screen as a layout and
  `alert AAPL above 200` adds an alert.
- English and Spanish (Argentine number formats), light and dark, and a read-only phone layout.

## What it does not claim

- No analyst estimates, news or ownership data yet. No free source allows keeping them, so
  the screen says so instead of showing zeros.
- No gold price: FRED stopped carrying the LBMA series and no registered free source has it.
- The blue dollar rate is an estimate of an informal market from public quote sites.
- Prices are end of day.

## Run it

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node 20.19 or newer.

```sh
uv sync
cd web && npm ci && npm run build && cd ..
uv run contrastia serve --sample     # invented sample data, nothing is fetched
```

Open http://127.0.0.1:4480. The server only listens on this computer.

For real data, put keys in `.env` (see `.env.example`); on start they move into an encrypted
vault (`data/vault.enc`), whose key is kept in the system keychain (macOS Keychain, Windows
Credential Locker or Secret Service; a `0600` key file where there is none), and only their
names are ever printed:

- `FRED_API_KEY`: free from FRED.
- `SEC_USER_AGENT`: a name and email, which SEC EDGAR requires.
- `MASSIVE_API_KEY`: optional, for daily US stock prices (free tier: 5 requests a minute).
- `ALPHAVANTAGE_API_KEY`: optional second price source.

Argentine sources (BCRA, Bluelytics, DolarApi, datos.gob.ar) need no key, and neither does the
World Bank Pink Sheet (monthly average gold, silver and copper prices, CC BY 4.0). Gold is a
monthly average because no free daily gold price allows storing the data.

```sh
uv run contrastia serve                  # your own data
uv run contrastia refresh --ticker AAPL  # fetch from the command line
uv run contrastia vault list             # key names, never values
uv run contrastia purge massive          # delete everything one source supplied
```

The project was called Meridian until 2026-12-27. Old `MERIDIAN_*` settings still work, with a
warning, until the next release.

## Sources and their terms

Every source has an entry in `src/contrastia/providers.yaml` with its terms, limits and the
date they were read, including the sources that were considered and rejected and why. Fetched
data stays in `data/` and is never committed. Some sources allow personal use only; export
warns before writing anything you may not pass on.

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank
of St. Louis.

## Develop

```sh
uv run pytest -q                       # backend tests
uv run ruff check src tests
cd web && npm run dev                  # http://127.0.0.1:4481, forwards /api to 4480
node tests/ui.mjs http://127.0.0.1:4480   # persona missions and an accessibility scan
```

Ports 4480 to 4489 are the ones this project uses.

## License

Apache License 2.0. See `LICENSE` and `NOTICE`.
