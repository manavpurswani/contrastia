"""Check the engine's ledger chain here, without trusting the engine.

The formula matches attest-engine's ledger export: sha256 over canonical JSON (sorted keys,
no whitespace, UTF-8) of book_id, seq, kind, recorded_at, body and prev_hash. Each book has
its own chain starting from 64 zeros.
"""

from __future__ import annotations

import hashlib
import json

GENESIS_PREV = "0" * 64


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def entry_hash(e: dict) -> str:
    core = {k: e[k] for k in ("book_id", "seq", "kind", "recorded_at", "body", "prev_hash")}
    return hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest()


def verify_chain(entries: list[dict]) -> list[str]:
    """Problems found, empty when every chain is intact. Entries must be in seq order per book."""
    problems: list[str] = []
    expected: dict[str, tuple[int, str]] = {}
    for e in entries:
        try:
            book = e["book_id"]
            seq_prev, hash_prev = expected.get(book, (0, GENESIS_PREV))
            if e["seq"] != seq_prev + 1:
                problems.append(f"{book}#{e['seq']}: expected sequence {seq_prev + 1}")
            if e["prev_hash"] != hash_prev:
                problems.append(f"{book}#{e['seq']}: previous hash does not match the entry before it")
            if entry_hash(e) != e["entry_hash"]:
                problems.append(f"{book}#{e['seq']}: hash does not match the entry's contents")
            expected[book] = (e["seq"], e["entry_hash"])
        except (KeyError, TypeError):
            problems.append("an entry is missing ledger fields")
    return problems
