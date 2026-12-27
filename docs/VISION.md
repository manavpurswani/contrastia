# Market terminal: what the finished product does

Describes the finished product, not build steps.

## 1. Vision
One workspace to take an idea from first look to a logged paper trade, with every number tracing to its source and the moment it was retrieved. It runs on OpenBB's Open Data Platform for market data and adds what OpenBB does not provide: an evidence layer fed by the research engine, a confirmation label per idea, and a journal that records why each decision was made. The finished terminal opens to one screen: what moved, what changed in the evidence, and which open ideas need attention.

## 2. Principles and refusals
Principles: every number carries source, retrieval time and the time it describes; providers that disagree are both shown; nothing is filled silently (gaps show as gaps, estimates are labelled); research not advice and paper only; local first; keyboard first with calm density; any screen reproducible later from stored snapshots.
Refusals: no live order routing or brokerage connection; no score without a drill-down to inputs; no social-media hype feeds as signals; no automatic trading of any kind.

## 3. Primary workflows
1. Morning scan: market strip (indices, rates, currencies, oil, gold with freshness badges) and a changes list (open ideas that moved, evidence feeds that produced something new, paper positions that crossed a preset threshold). Nothing is highlighted unless a rule the owner wrote earlier fires.
2. Research one company: price history, fundamentals, filings, estimates, news and surrounding evidence, all with source and time.
3. Value a company with an adjustable model and see what the price implies.
4. Track a thesis with what would prove it wrong; log a paper position at the next close.
5. Weekly review: paper performance, which ideas were confirmed or contradicted and how each group did, silent feeds, kill rules that fired; export as a dated record.
A read-only phone-sized view shows the changes list and the journal; nothing else.

## 4. Views and panels
Panels form a grid saved as named layouts; any panel can be linked to others so selecting a security updates all linked panels. Every panel exports a dated snapshot of what was on screen. Panels never hide missing data and never combine two sources into one number without showing both.
| View | Shows | Notes |
| --- | --- | --- |
| Morning screen | Market strip, changes list, open-idea alerts | Default layout; rules decide what appears |
| Security page | Price chart, fundamentals, filings, estimates, news, ownership | Each field shows source and retrieval time |
| Chart | Price and volume, overlays, comparison, event markers | Markers: filings, earnings, evidence-store events |
| Fundamentals | Income statement, balance sheet, cash flow, ratios, years and quarters | Restatements shown with both versions |
| Estimates | Analyst estimates and revisions over time | Only when a provider supplies them |
| Screener | Filters across a stored universe | Saved screens are versioned |
| Macro | Rates, inflation, currencies, commodities, yield curves | Official and parallel Argentine exchange rates shown separately, labelled |
| News | Headlines linked to securities, deduplicated | No sentiment score shown as fact |
| Portfolio | Paper positions, exposure, risk, correlation, drawdown | Per book |
| Evidence | Alternative-data signals and confirmation labels | Read-only, from the research engine |
| Journal | Notes, theses, decisions, reviews | Searchable, time-stamped |

## 5. Data layer and provenance
All market data enters through one layer built on the ODP. Each record: value, subject, period, retrieved_at, provider and connector version, the exact request, status (fresh, stale, estimated, restated, missing).
- Freshness badge on every panel (oldest and newest retrieval among inputs).
- Provider disagreement: show both with sources; per-data-type default provider is a visible setting.
- Restatements kept as two records; the terminal can show a figure as it was known on any past date.
- Raw responses cached locally, never edited; derived values recomputed from raw with a formula version.
- API keys in an encrypted local vault; per-provider usage meter and rate-limit guard; degrade to labelled cache when a provider is unavailable.
- Provider register lists terms, redistribution limits and whether free tier is enough. Data under restrictive terms never leaves the machine.

## 6. Valuation and portfolio analytics
**DCF workbench**: starts from reported cash flows; set growth, margin, reinvestment and discount rate per year; shows implied value per share and a reverse view (what growth the current price assumes); two-assumption sensitivity grid; cross-checks (multiples vs peers and own history, dividend or earnings yield); models saved with assumptions and date, later compared with actual performance.
**Portfolio analytics** (per book): time-weighted returns vs benchmark; volatility, downside deviation, max drawdown with dates; correlation and covariance (matrix and clusters); risk contribution per position; exposure by sector, country and currency (including the effect of the user's local currency, such as the Argentine peso); return attribution (market, picks, costs); simple stress cases (past drawdown applied to current weights). Each metric shows formula, window and source on demand; the terminal states sample size and warns when a statistic rests on too little data.

## 7. Command bar and keyboard model
One command bar opens from anywhere. It takes a ticker or company name, commands (`chart`, `dcf`, `compare`, `screen`, `note`, `paper`, `evidence`, `export`, with arguments and completion), pairings (`AAPL vs MSFT`, `AAPL evidence 30d`) and plain questions (routed to the research engine's assistant, answering from stored records with citations). Everything reachable by mouse is reachable by keyboard with visible hints; colour-group linking; named layouts on one key; searchable, replayable command history with saved macros; destructive actions always ask first and show what changes. No command has side effects outside the machine, and none sends an order.

## 8. Alternative-data and confirmation panels (read-only)
- **Idea card**: base score and factors, confirmation label (confirmed, neutral, contradicted, not evaluated), the checks behind it (value observed, baseline, rule as registered, registration date); "not evaluated" states why.
- **Evidence map**: map and timeline of the raw evidence behind a check (vessels near a port, aircraft at an airport, fires near a region), selecting an item shows its record, quality flags and source. Carries a reminder that patterns found by eye are hypotheses, not results. May use the MIT-licensed `gods-eye-view` globe as an optional front end.
- **Label history**: how past confirmed, neutral and contradicted ideas did on paper, with sample sizes and uncertainty bands; too small a sample shows the count and nothing else.
- **Feed health strip**: which collectors run, which have gaps, which feeds are forward-only or not useful.
All link back to underlying records; none shows a trade instruction.

## 9. Trust, audit and correctness
Drill-down provenance card on any number; reconciliation checks across providers (prices, fundamentals not adding up, unapplied splits); sanity rules hold back implausible values (negative share count, tenfold price jump) as suspect; time-travel to any past date; reproducible exports (data, code version and query); tests for key calculations (returns, drawdown, discounting, currency conversion) against known examples, results visible on a status page; a readable error log. The terminal states what it cannot verify: provider data can be wrong at the source and it can only show disagreement.

## 10. Research journal and thesis tracking
Thesis card fields written at the time of the idea: claim in one sentence, why the market may be wrong, evidence for, evidence against, **what would prove it wrong (required; cannot save without it)**, horizon, size considered. Dated entries cannot be silently edited (corrections are linked new entries). A thesis links to filings, panels, snapshots and evidence records, and opening it shows what the terminal displayed that day. At horizon dates the terminal asks for a review (thesis as written, outcome, was it the stated reasons, luck, or something missed), feeding a decision-quality record. A pattern view counts recurring weaknesses from the owner's own entries. Everything is searchable and the assistant can answer from the journal with citations.

## 11. Paper portfolio, books and guardrails
Paper trades record security, direction, size, entry rule and the idea it came from; fills are simulated at the next available price with the research engine's cost model; each position links to its thesis card and the evidence snapshot on entry day; fixed starting notional and no mid-test top-ups; a benchmark portfolio with the same cash flows runs beside it.
**Books and mandates**: several books (personal paper, test, later others), each with a mandate file (limits on position size, sector exposure and drawdown; allowed data; who may change limits). Guardrails are read from the mandate, not hard-coded, and every mandate change is logged with date. A firm-level view aggregates exposure across books. Guardrails: maximum position and sector share; written review after a preset loss; cooling-off between idea creation and logging; pause new trades past a drawdown limit until a review is written; no trade if inputs are stale or suspect. The terminal also supports use as an oversight tool for an outside manager's results (benchmark, mandate compliance, attribution).
**Go-live criteria**: a dated written list (minimum paper trades, confirmed ideas beating unconfirmed after costs, max drawdown not exceeded, clean data-quality record) that cannot be edited after paper trading begins. No date or personal milestone is a criterion.

## 12. Licensing, data terms and legal posture
Public repository under Apache-2.0 (chosen 2026-12-26 after reading OpenBB's LICENSE, which is Apache-2.0 since 2026-09-29). OpenBB is used only as PyPI packages; extensions still published as AGPL-3.0 are not used. Provider register for terms. No Bloomberg/OpenBB names in the title. Public sources only: no import path for tips, leaked documents or paid data of unclear origin. No brokerage connection until the go-live criteria are met; whether a resident of the owner's country can open and fund a foreign brokerage account is not researched (for Argentina this includes exchange controls and the dollar rate that applies).

## 13. Performance, reliability, security
Local-first so common actions never wait on the network: cached values appear at once and refresh in place with a visible state; heavy jobs run in the background with progress. Providers fail, throttle and change formats: degrade to labelled cache; a scheduled job refreshes the most-used data within limits; each connector is isolated and a connector returning odd shapes is quarantined and reported; scheduled local backups with a tested restore; offline use for everything stored. Security: encrypted key vault; no inbound network ports by default (local server binds to the machine); pinned dependencies reviewed before merging; exports checked for keys and personal details; assistant has read access to store and journal only, never the vault. Hardware needs are measured when the system exists.

## 14. Non-goals
No brokerage connection, order routing or automated trading; no claim to match a Bloomberg Terminal's breadth, news wire or messaging network; no tick-level data or paid real-time exchange feeds; no social or sentiment feeds as signals; no hosted service for others unless the license question is resolved; no mobile app beyond the read-only view; no treasury or bank features.

## 15. Open questions
- Which free providers cover fundamentals and estimates for US stocks and for the user's local market (Argentina is the first one covered), and under what terms.
- Whether the Workspace-style interface can be built on or must be written separately.
- How to treat instruments in the user's local market. For Argentina, the first market covered: CEDEARs, the official and parallel dollar rates, and inflation-adjusted returns.
- The owner's computer and operating system (decides hardware needs and packaging).
- Whether the owner treats it as a portfolio piece or a daily tool (decides how much interface polish is worth it).

## 16. Definition of done
1. One install on a fresh machine reaches the morning screen with cached sample data.
2. Every number on the security, valuation and portfolio panels opens a provenance card, and a test checks none is missing one.
3. DCF and portfolio calculations match worked examples to a stated tolerance.
4. A past date's screen can be reproduced from stored records.
5. The paper portfolio enforces every guardrail, and a test tries to break each.
6. Evidence and idea panels display the engine's labels, sample sizes and quality flags without being able to alter them.
7. Provider failure degrades to labelled cache in a test.
8. A reader who has never seen it can learn from the README and in-app help what it does and does not claim.

## Sources
- https://github.com/OpenBB-finance/OpenBB, which now redirects to https://github.com/openbq-org/OpenBB, the official home since OpenBB handed stewardship to the non-profit OpenBQ (openbb.co, 2026-10-01). Licence read 2026-12-26: Apache-2.0 since 2026-09-29.
- https://github.com/stefan-jansen/machine-learning-for-trading
- https://github.com/bilawalsidhu/gods-eye-view
