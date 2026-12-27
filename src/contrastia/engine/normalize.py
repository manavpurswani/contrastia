"""Turn engine payloads (contract v1) into what the panels show, and check what can be checked.

Nothing here changes a label, a rule or a number: it adds readable fields next to the engine's
own and records whether the terminal could confirm them against the hash-chained ledger.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable

POOLING = ("The idea's label pools its rules: confirmed or contradicted if any rule says so, "
           "not evaluated if the rules disagree. Each rule's own result is listed below.")

FEED_STATUS = {
    "running": "Records are arriving within the feed's expected rhythm.",
    "gap": "The feed has a recorded gap that is still inside its silence limit, so checks keep running and say so.",
    "retired": "Quarantined by a kill rule: the engine stopped using this feed, and checks that need it are not evaluated.",
    "silent": "No records for longer than the feed's silence limit.",
}


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def parse_rule(rule_text: str | None) -> dict | None:
    if not rule_text or not rule_text.lstrip().startswith("{"):
        return None
    try:
        r = json.loads(rule_text)
    except ValueError:
        return None
    return r if isinstance(r, dict) else None


def rule_summary(rule: dict | None, fallback: str | None) -> str:
    if not rule:
        return fallback or ""
    parts = []
    if rule.get("feed"):
        parts.append(f"feed {rule['feed']}")
    if rule.get("measure"):
        w = rule.get("window_days")
        parts.append(f"{rule['measure'].replace('_', ' ')}" + (f" over {w} days" if w else ""))
    b = rule.get("baseline") or {}
    if b.get("kind"):
        parts.append(f"against {b['kind'].replace('_', ' ')}" + (f" ({b['windows']} windows)" if b.get("windows") else ""))
    if rule.get("direction"):
        parts.append(rule["direction"].replace("_", " "))
    t = rule.get("threshold")
    if isinstance(t, dict) and t:
        parts.append("threshold " + ", ".join(f"{k} {v}" for k, v in t.items()))
    link = rule.get("entity_link") or {}
    if link.get("public_basis"):
        parts.append(f"link: {link['public_basis']}")
    return "; ".join(parts) or (fallback or "")


def threshold_text(t) -> str:
    if isinstance(t, dict):
        return ", ".join(f"{k} {v}" for k, v in t.items()) or "none"
    if t is None:
        return "none"
    return str(t)


def normalize_check(c: dict) -> dict:
    out = dict(c)
    rule = parse_rule(c.get("rule_text"))
    out["rule"] = rule
    out["rule_summary"] = rule_summary(rule, c.get("rule_text"))
    b = c.get("baseline")
    if isinstance(b, dict):
        out["baseline_mean"], out["baseline_sd"] = _num(b.get("mean")), _num(b.get("sd"))
        out["baseline_windows"] = [w for w in (b.get("windows") or []) if _num(w) is not None]
    else:
        out["baseline_mean"], out["baseline_sd"], out["baseline_windows"] = _num(b), None, []
    out["threshold_text"] = threshold_text(c.get("threshold"))
    w = c.get("window")
    out["window_text"] = f"{w} days" if isinstance(w, int) else (str(w) if w is not None else "")
    out.setdefault("reason", None)
    return out


def normalize_idea(i: dict, name_for: Callable[[str], str | None]) -> dict:
    out = dict(i)
    subject = i.get("subject") or ""
    engine_name = i.get("name")
    found = name_for(subject)
    # The engine sends the ticker as the name; show a company name when the terminal has one.
    out["display_name"] = found or (engine_name if engine_name and engine_name != subject else subject)
    out["checks"] = [normalize_check(c) for c in i.get("checks") or []]
    out["pooled"] = len(out["checks"]) > 1
    return out


def label_entries(entries: Iterable[dict]) -> list[dict]:
    return [e for e in entries if e.get("kind") == "label"]


def verify_idea(idea: dict, entries: list[dict], snapshots: dict[str, dict | None]) -> dict:
    """Cross-check an idea's checks against the (already re-hashed) ledger and the served snapshots."""
    labels = [e for e in label_entries(entries) if (e.get("body") or {}).get("idea_id") == idea.get("idea_id")]
    results = []
    ref = (idea.get("label") or {}).get("ledger_ref") or {}
    pooled_entry = next((e for e in entries if e.get("book_id") == ref.get("book_id") and e.get("seq") == ref.get("seq")), None)
    if ref:
        ok = bool(pooled_entry) and (pooled_entry.get("body") or {}).get("label") == idea["label"].get("value")
        results.append({"check": "pooled label", "ok": ok,
                        "detail": (f"ledger {ref.get('book_id')} #{ref.get('seq')} records {(pooled_entry or {}).get('body', {}).get('label')!r}"
                                   if pooled_entry else f"ledger {ref.get('book_id')} #{ref.get('seq')} is not in the ledger")})
    per_check = {}
    for c in idea.get("checks") or []:
        rows = []
        sid = c.get("evidence_snapshot_id")
        entry = next((e for e in labels if e["body"].get("snapshot_id") == sid and sid), None) or \
            next((e for e in labels if e["body"].get("rule_id") == c.get("rule_id")), None)
        if entry is None:
            rows.append({"check": "ledger entry", "ok": False, "detail": "no label entry for this rule in the ledger"})
        else:
            body = entry["body"]
            rows.append({"check": "result", "ok": body.get("label") == c.get("result"),
                         "detail": f"ledger #{entry.get('seq')} says {body.get('label')!r}, check says {c.get('result')!r}"})
            if body.get("rule_sha256") and c.get("rule_hash"):
                rows.append({"check": "rule hash", "ok": body["rule_sha256"] == c["rule_hash"], "detail": "rule text hash matches the ledger"
                             if body["rule_sha256"] == c["rule_hash"] else "rule hash differs from the ledger"})
            snap = snapshots.get(sid) if sid else None
            if sid and snap is None:
                rows.append({"check": "evidence snapshot", "ok": False, "detail": f"snapshot {sid} was not served"})
            elif snap is not None:
                want = body.get("snapshot_sha256")
                have = snap.get("content_sha256")
                if want and have:
                    rows.append({"check": "snapshot hash", "ok": want == have,
                                 "detail": "matches the hash written into the ledger when the label was made" if want == have
                                 else "differs from the hash in the ledger: the evidence changed after labelling"})
                else:
                    rows.append({"check": "snapshot hash", "ok": None, "detail": "no hash to compare"})
                n = ((body.get("numbers") or {}).get("n_records"))
                if isinstance(n, int):
                    rows.append({"check": "record count", "ok": n == len(snap.get("records") or []),
                                 "detail": f"{len(snap.get('records') or [])} records in the snapshot, {n} in the ledger"})
        per_check[c.get("check_id")] = rows
    return {"idea": results, "checks": per_check,
            "note": "The snapshot hash is compared with the one in the hash-chained ledger. Recomputing it needs record payloads, which contract v1 does not serve."}
