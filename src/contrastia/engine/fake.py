"""An invented research engine, for building and testing the read-only panels.

Everything here is made up and says so: names end in "(invented)", tickers end in ".S", and
every payload carries "fake": true. It follows the same contract as the real engine.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from .contract import CONTRACT_VERSION
from .verify import GENESIS_PREV, entry_hash

_NOW = datetime(2026, 12, 24, 21, 0, tzinfo=UTC)


def _t(days: float) -> str:
    return (_NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


_RULE_TEXT = {
    "R-port-7": "Vessel arrivals at Puerto Ejemplo (invented) over 14 days vs. the same window's 2-year median; confirm if above +15%, contradict if below -15%.",
    "R-field-2": "Freight aircraft departures from Example Field (invented) over 30 days vs. trailing 6-month mean; confirm above +10%, contradict below -10%.",
    "R-fire-1": "Active-fire detections within 25 km of the Cedar Valley plant (invented) over 7 days; contradict if above 3 detections.",
}


def _check(cid, rule, version, observed, baseline, threshold, window, result, flags, snap, registered_days):
    return {
        "check_id": cid, "rule_id": rule, "rule_version": version, "rule_text": _RULE_TEXT[rule],
        "rule_hash": hashlib.sha256(_RULE_TEXT[rule].encode()).hexdigest()[:16],
        "registered_at": _t(registered_days), "observed": observed, "baseline": baseline, "threshold": threshold,
        "window": window, "result": result, "quality_flags": flags, "evidence_snapshot_id": snap,
    }


IDEAS = [
    {
        "idea_id": "I-101", "subject": "DUNE.S", "name": "Dune Energy (invented)", "direction": "long", "book": "personal",
        "created_at": _t(20), "base_score": 0.62,
        "factors": [{"name": "value (earnings yield vs sector)", "value": 0.31, "weight": 0.4},
                    {"name": "12-1 month momentum", "value": 0.18, "weight": 0.35},
                    {"name": "accruals quality", "value": 0.13, "weight": 0.25}],
        "label": {"value": "confirmed", "reason": "Vessel arrivals 22% above the 2-year median for the window.",
                  "rule_id": "R-port-7", "rule_version": 3, "registered_at": _t(200), "labelled_at": _t(18), "ledger_ref": {"book_id": "personal", "seq": 1}},
        "checks": [_check("C-1", "R-port-7", 3, 61, 50, 0.15, "14 days", "confirmed", [], "S-881", 200)],
    },
    {
        "idea_id": "I-102", "subject": "BRCK.S", "name": "Brookline Cement (invented)", "direction": "long", "book": "personal",
        "created_at": _t(12), "base_score": 0.55,
        "factors": [{"name": "value (EV/EBIT vs history)", "value": 0.29, "weight": 0.5},
                    {"name": "estimate revisions", "value": None, "weight": 0.0, "note": "no estimates source"},
                    {"name": "12-1 month momentum", "value": 0.26, "weight": 0.5}],
        "label": {"value": "not_evaluated", "reason": "Example Field departures feed has a 9-day gap inside the window; the check is not run on partial data.",
                  "rule_id": "R-field-2", "rule_version": 1, "registered_at": _t(150), "labelled_at": _t(11), "ledger_ref": {"book_id": "personal", "seq": 2}},
        "checks": [_check("C-2", "R-field-2", 1, None, 140, 0.10, "30 days", "not_evaluated", ["gap: 9 days", "receiver outage reported"], "S-902", 150)],
    },
    {
        "idea_id": "I-103", "subject": "CEDR.S", "name": "Cedar Health (invented)", "direction": "long", "book": "test",
        "created_at": _t(6), "base_score": 0.48,
        "factors": [{"name": "quality (gross profitability)", "value": 0.33, "weight": 0.6}, {"name": "low volatility", "value": 0.15, "weight": 0.4}],
        "label": {"value": "contradicted", "reason": "5 fire detections within 25 km in 7 days (threshold 3).",
                  "rule_id": "R-fire-1", "rule_version": 2, "registered_at": _t(90), "labelled_at": _t(5), "ledger_ref": {"book_id": "test", "seq": 1}},
        "checks": [_check("C-3", "R-fire-1", 2, 5, 0.4, 3, "7 days", "contradicted", ["cloud cover 40% on 2 days"], "S-915", 90)],
    },
    {
        "idea_id": "I-104", "subject": "ALDR.S", "name": "Alder Robotics (invented)", "direction": "long", "book": "personal",
        "created_at": _t(2), "base_score": 0.51,
        "factors": [{"name": "12-1 month momentum", "value": 0.38, "weight": 0.7}, {"name": "value", "value": 0.13, "weight": 0.3}],
        "label": {"value": "neutral", "reason": "Arrivals within ±15% of the median (+4%).",
                  "rule_id": "R-port-7", "rule_version": 3, "registered_at": _t(200), "labelled_at": _t(1), "ledger_ref": {"book_id": "personal", "seq": 3}},
        "checks": [_check("C-4", "R-port-7", 3, 52, 50, 0.15, "14 days", "neutral", [], "S-930", 200)],
    },
]

EVIDENCE = [
    {"record_id": f"E-{i:03d}", "feed_id": feed, "entity": ent, "place": {"name": pname, "lat": lat, "lon": lon},
     "event_time": _t(d), "ingestion_time": _t(d - 0.1), "value": v, "unit": unit, "quality_flags": flags,
     "source": src, "terms": "invented record"}
    for i, (feed, ent, pname, lat, lon, d, v, unit, flags, src) in enumerate([
        ("ais-demo", "DUNE.S", "Puerto Ejemplo (invented)", -38.05, -57.52, 16, 5, "vessel arrivals", [], "fake AIS feed"),
        ("ais-demo", "DUNE.S", "Puerto Ejemplo (invented)", -38.05, -57.52, 12, 7, "vessel arrivals", [], "fake AIS feed"),
        ("ais-demo", "DUNE.S", "Puerto Ejemplo (invented)", -38.05, -57.52, 8, 4, "vessel arrivals", ["position jitter"], "fake AIS feed"),
        ("ais-demo", "ALDR.S", "Puerto Ejemplo (invented)", -38.05, -57.52, 3, 4, "vessel arrivals", [], "fake AIS feed"),
        ("adsb-demo", "BRCK.S", "Example Field (invented)", 41.2, -95.9, 20, 6, "freight departures", [], "fake ADS-B feed"),
        ("adsb-demo", "BRCK.S", "Example Field (invented)", 41.2, -95.9, 10, None, "freight departures", ["gap: receiver outage"], "fake ADS-B feed"),
        ("firms-demo", "CEDR.S", "Cedar Valley plant (invented)", 37.8, -120.4, 6, 2, "fire detections", [], "fake fire feed"),
        ("firms-demo", "CEDR.S", "Cedar Valley plant (invented)", 37.8, -120.4, 5, 3, "fire detections", ["cloud cover 40%"], "fake fire feed"),
    ], start=1)
]

LABEL_STATS = [
    {"label": "confirmed", "n": 14, "mean_return": 0.021, "ci_low": -0.008, "ci_high": 0.050, "benchmark_mean": 0.012, "horizon": "20 trading days"},
    {"label": "neutral", "n": 11, "mean_return": 0.009, "ci_low": -0.019, "ci_high": 0.037, "benchmark_mean": 0.010, "horizon": "20 trading days"},
    {"label": "contradicted", "n": 6, "mean_return": None, "ci_low": None, "ci_high": None, "benchmark_mean": None, "horizon": "20 trading days"},
    {"label": "not_evaluated", "n": 4, "mean_return": None, "ci_low": None, "ci_high": None, "benchmark_mean": None, "horizon": "20 trading days"},
]

FEEDS = [
    {"id": "ais-demo", "name": "Vessel positions (invented)", "status": "running", "last_record_at": _t(0.2), "gap_hours": 0, "forward_only": True, "useful": "under evaluation"},
    {"id": "adsb-demo", "name": "Aircraft positions (invented)", "status": "gap", "last_record_at": _t(1.5), "gap_hours": 216, "forward_only": True, "useful": "under evaluation"},
    {"id": "firms-demo", "name": "Fire detections (invented)", "status": "running", "last_record_at": _t(0.5), "gap_hours": 0, "forward_only": False, "useful": "useful"},
    {"id": "news-demo", "name": "News counts (invented)", "status": "silent", "last_record_at": _t(9), "gap_hours": 216, "forward_only": True, "useful": "not useful"},
]


def _ledger():
    """Entries in attest-engine's own export shape, chained per book with its hash formula."""
    out, heads = [], {}
    for idea in sorted(IDEAS, key=lambda i: i["label"]["labelled_at"]):
        lab = idea["label"]
        book = idea["book"]
        seq, prev = heads.get(book, (0, GENESIS_PREV))
        body = {"idea_id": idea["idea_id"], "label": lab["value"], "rule_id": lab["rule_id"],
                "rule_version": lab["rule_version"], "reason": lab["reason"], "read_mode": "observed",
                "decision_time": idea["created_at"], "snapshot_id": idea["checks"][0]["evidence_snapshot_id"], "fake": True}
        e = {"book_id": book, "seq": seq + 1, "kind": "label", "recorded_at": lab["labelled_at"], "body": body, "prev_hash": prev}
        e["entry_hash"] = entry_hash(e)
        heads[book] = (seq + 1, e["entry_hash"])
        out.append(e)
    return out


class FakeEngine:
    name = "fake engine (invented data)"
    fake = True

    def health(self):
        return {"name": self.name, "version": "fake-1", "contract": CONTRACT_VERSION, "fake": True, "feeds": FEEDS, "as_of": _t(0)}

    def ideas(self, book=None):
        return [dict(i, fake=True) for i in IDEAS if book in (None, i["book"])]

    def idea(self, idea_id):
        for i in IDEAS:
            if i["idea_id"] == idea_id:
                return dict(i, fake=True, history=[e for e in _ledger() if e["body"]["idea_id"] == idea_id])
        return None

    def label_history(self, book=None):
        return [dict(s, fake=True) for s in LABEL_STATS]

    def evidence(self, entity=None, place=None, start=None, end=None):
        out = []
        for e in EVIDENCE:
            if entity and e["entity"] != entity.upper():
                continue
            if place and place.lower() not in e["place"]["name"].lower():
                continue
            if start and e["event_time"] < start:
                continue
            if end and e["event_time"] > end:
                continue
            out.append(dict(e, fake=True))
        return out

    def snapshot(self, snapshot_id):
        for i in IDEAS:
            for c in i["checks"]:
                if c["evidence_snapshot_id"] == snapshot_id:
                    return {"snapshot_id": snapshot_id, "idea_id": i["idea_id"], "frozen_at": i["label"]["labelled_at"],
                            "records": [e["record_id"] for e in EVIDENCE if e["entity"] == i["subject"]], "fake": True}
        return None

    def ledger(self, since=None):
        return [e for e in _ledger() if not since or e["recorded_at"] >= since]

    def changes(self, since=None):
        out = []
        for i in IDEAS:
            if not since or i["label"]["labelled_at"] >= since:
                out.append({"kind": "label", "at": i["label"]["labelled_at"], "idea_id": i["idea_id"], "subject": i["subject"],
                            "text": f"{i['subject']} labelled {i['label']['value'].replace('_', ' ')}", "fake": True})
        for f in FEEDS:
            if f["status"] in ("gap", "silent"):
                out.append({"kind": "feed", "at": f["last_record_at"], "feed_id": f["id"],
                            "text": f"{f['name']}: {f['status']} for {f['gap_hours']} h", "fake": True})
        return sorted(out, key=lambda c: c["at"], reverse=True)

    def snapshot_for(self, subject):
        for i in IDEAS:
            if i["subject"] == subject.upper():
                return i["checks"][0]["evidence_snapshot_id"]
        return None
