# Market terminal: working context for Claude Code

Name: Contrastia (repo `contrastia`), chosen 2026-12-27 after the earlier working name was found taken. Read `docs/VISION.md` for the full spec of the finished product. This file is the short version you load every session.

## What this is
A local-first market research workspace built on OpenBB's Open Data Platform (ODP). It is a personal research cockpit, not a Bloomberg clone: panels for securities, charts, fundamentals, valuation (DCF), portfolio analytics, macro and news, plus a research journal, a paper portfolio, and read-only panels showing the research engine's ideas, labels and evidence. Every number on screen traces to its source and retrieval time.

## Hard rules
1. **Paper only.** No brokerage connection, no order routing, no command that sends an order. The paper rule stays until the written go-live criteria are met; no date or personal milestone is a criterion.
2. **Provenance on every number.** Each data point is a record: value, subject, period, retrieved_at, provider (and connector version), the exact request, status (fresh, stale, estimated, restated, missing). Panels show freshness; when providers disagree show both, never average silently; never fill gaps silently.
3. **The terminal never writes labels or rules.** The idea, label and evidence panels are read-only views of the research engine.
4. **Research, not advice.** Every screen showing an idea, label or valuation carries a short notice.
5. **Local first.** Data, journal and keys stay on the machine. API keys go in an encrypted local vault, never in logs, exports, commits or chat. If a key appears in chat, a commit or a log, tell the user to revoke it immediately before anything else.
6. **No licensing guesses.** Verified 2026-12-26: OpenBB's LICENSE reads "All files in this repository are licensed under the Apache License, Version 2.0" (since the V5 release, PR #7489, 2026-09-29; it was AGPL-3.0 from 2024-05-14). `github.com/OpenBB-finance/OpenBB` now redirects to `github.com/openbq-org/OpenBB`; openbb.co's post "OpenBB belongs to everyone" (2026-08-25, edited 2026-10-01) names OpenBQ, a non-profit led from BrightQuery, as the steward at github.com/openbq-org, so that org is the official home now, not an unofficial copy. Still: install OpenBB only as PyPI packages and check each package's licence on PyPI (some extensions, e.g. openbb-yfinance, openbb-polygon, openbb-fmp, are still AGPL-3.0-only); copy no OpenBB code without re-reading the licence of that exact file's repo. This repo is Apache-2.0 (owner's choice, 2026-12-26).
7. **Provider terms.** Every provider has a register entry with its terms; fetched data stays local and never ships in the repo; warn before any export that could redistribute it.
8. **Trademarks.** Do not use the Bloomberg or OpenBB names in the app title or logo; describe it as built on the Open Data Platform.
9. **Do not invent data or facts.** Mark anything unverified.

## Conventions
- Python 3.11 or 3.12 (OpenBB lists 3.9.21 to 3.12). Lockfile, pinned dependencies, pytest, ruff, pre-commit with gitleaks.
- `.env.example` only; gitignore `data/` and any cache. No real name, school or city in repo metadata; use the GitHub no-reply email.
- The repo is public and should fit anyone who uses it: phrase owner-specific items generically ("the user's local market", "the owner's country"). Market features stay named (Argentina: BCRA, dollar rates, CEDEARs).
- Keyboard-first UI, command bar, panels linked by colour groups, saved layouts. Calm, dense, no decoration.
- Time-travel: any screen can be reproduced as of a past date from stored records (raw responses are cached locally and never edited; derived values are recomputed with a formula version).
- Terminal must work when the research engine and perception lab are absent (market workspace + journal + paper portfolio).
- Support multiple **books** from the start (personal paper book, test book, later others). Each book has its own positions, notes, benchmark and a mandate file that the guardrails read from.

## Interfaces
- **Research engine** (`attest-engine`): read-only access to ideas, scores, labels, checks, ledger entries and evidence snapshots, and evidence records by entity, place and time window with quality flags.
- **Perception lab** (`parallax-lab`): never talks to the terminal directly; its data reaches the evidence map only through the engine's store.
- Both read market data through the same OpenBB layer but keep separate caches.

## Build order (approved by the owner 2026-12-26)
Start with the data layer and provenance records, then security page and chart panel, then fundamentals, DCF and portfolio analytics, then command bar and layouts, then the journal and paper portfolio. Evidence and idea panels come last and only once the engine's read interface exists.

## Unverified or open
- The OpenBB product page also mentions a Workspace-style interface; whether that front end can be built on or must be rewritten is unknown.
- Providers and their terms: see `src/contrastia/providers.yaml` (the register). No free provider allows storing analyst estimates.
- How to treat instruments in the user's local market. Argentina is the first market covered (BCRA rates, official and parallel dollar rates, CEDEARs, inflation-adjusted returns); those stay named as features.
- Form: a local web app (Python 3.12 backend on 127.0.0.1, React front end). Desktop wrapper optional later.
