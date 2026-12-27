# Engine contract, version 1

The terminal reads from the research engine (attest-engine). It never writes to it. This
file is what the engine must expose for the Research view and the idea cards to work. The
terminal runs fully without the engine: every engine panel then says "not connected" and
nothing else changes.

Reference implementation of the reader: `src/contrastia/engine/contract.py`.
Invented stand-in used for building and tests: `src/contrastia/engine/fake.py`.
Ledger check done on the terminal side: `src/contrastia/engine/verify.py`.

## Rules the terminal enforces on itself

- GET only. The client has no code path that sends POST, PUT, PATCH or DELETE.
- Loopback only. `CONTRASTIA_ENGINE_URL` must point at `localhost` or a loopback address,
  otherwise the terminal refuses to connect.
- Contract check. `GET /v1/health` must answer `"contract": "1"`. Anything else and the
  terminal shows the engine as not connected, with the version it saw.
- Labels and rules are shown, never changed. There is no button, command or API route in
  the terminal that writes a label, a rule, a check or a ledger entry.
- Label history with fewer than 10 outcomes shows the count only. The terminal blanks the
  mean and the interval itself, whatever the engine sends.
- The ledger is re-hashed here. The terminal recomputes every entry hash with the formula
  below and shows a broken chain as a problem, not as data.

## What the engine must serve

All responses are JSON. Times are ISO 8601 UTC with a `Z` suffix. A missing object is a
404. Any other error status is shown as "engine error" and the panel falls back to empty.
The engine should bind to 127.0.0.1 and may pick any port; the terminal does not need to
know it in advance beyond the URL setting.

| Route | Query | Returns |
|---|---|---|
| `GET /v1/health` | | `{name, version, contract: "1", as_of, feeds: [Feed]}` |
| `GET /v1/ideas` | `book` (optional) | `[Idea]` |
| `GET /v1/ideas/{idea_id}` | | `Idea` plus `history: [LedgerEntry]` for that idea |
| `GET /v1/label-stats` | `book` (optional) | `[LabelStat]` |
| `GET /v1/evidence` | `entity`, `place`, `start`, `end` (all optional) | `[EvidenceRecord]` |
| `GET /v1/evidence/snapshots/{snapshot_id}` | | `{snapshot_id, idea_id, frozen_at, records: [record_id]}` |
| `GET /v1/evidence/snapshots/latest` | `subject` | `{snapshot_id}` or 404 |
| `GET /v1/ledger` | `since` (optional, compared to `recorded_at`) | `[LedgerEntry]` in `seq` order per book |
| `GET /v1/changes` | `since` (optional) | `[Change]`, newest first |

### Feed

`{id, name, status: running|gap|silent|retired, last_record_at, gap_hours, forward_only, useful: useful|not useful|under evaluation}`

### Idea

```
{idea_id, subject, name, direction: long|short, book, created_at, base_score,
 factors: [{name, value|null, weight, note?}],
 label: {value: confirmed|neutral|contradicted|not_evaluated, reason, rule_id|null,
         rule_version|null, registered_at, labelled_at, ledger_ref: {book_id, seq}},
 checks: [Check]}
```

`subject` is the ledger idea's `ticker`. `created_at` is its `decision_time`.
`ledger_ref` points at the label entry in the ledger so a reader can verify it.

### Check

```
{check_id, rule_id, rule_version, rule_text, rule_hash, registered_at,
 observed|null, baseline, threshold, window, result, quality_flags: [str],
 evidence_snapshot_id}
```

`registered_at` must be earlier than the idea's decision time. The terminal shows both, so
a reader can see the rule was fixed before the result was known.

### LabelStat

`{label, n, mean_return|null, ci_low|null, ci_high|null, benchmark_mean|null, horizon}`

### EvidenceRecord

`{record_id, feed_id, entity, place: {name, lat, lon}, event_time, ingestion_time, value|null, unit, quality_flags: [str], source, terms}`

### LedgerEntry

The engine's own export shape, unchanged:

`{book_id, seq, kind, recorded_at, body, prev_hash, entry_hash}`

`entry_hash = sha256(canonical_json({book_id, seq, kind, recorded_at, body, prev_hash}))`,
where canonical JSON has sorted keys, no whitespace and UTF-8 text. Each book's chain starts
from 64 zeros. This is the formula in attest-engine's `src/attest/ledger.py` as of commit
`5ca5f0b`; if the engine changes it, the contract version must change too.

### Change

`{kind: label|feed|rule, at, text, idea_id?, subject?, feed_id?}`

## What the terminal does with it

- Research view: ideas with their label, the rule text, when the rule was registered, the
  check's numbers and quality flags, and a link to the evidence snapshot.
- Morning screen: engine changes since the last visit, mixed into the change list.
- Security view: if the engine has an idea on the ticker, its label and checks appear as a
  card next to the fundamentals. The terminal never computes a label of its own.
- Status view: engine health, feeds, and the result of the ledger check.

## Not in version 1

Streaming, auth tokens (both processes are on one machine and bound to loopback), and any
write route. A later version that adds auth must still be read-only from this side.
