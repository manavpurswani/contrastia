"""API safety, provenance coverage, engine read-only contract, export guard."""
import httpx
import pytest
from fastapi.testclient import TestClient

from contrastia.api import create_app
from contrastia.app import App
from contrastia.config import load_settings
from contrastia.engine.contract import EngineError, HttpEngine
from contrastia.engine.fake import FakeEngine
from contrastia.engine.verify import verify_chain


@pytest.fixture(scope="module")
def sample_app(tmp_path_factory):
    d = tmp_path_factory.mktemp("ws")
    import os
    os.environ["CONTRASTIA_VAULT_KEY_FILE"] = str(d / "vault.key")
    return App(load_settings("sample", d))


@pytest.fixture(scope="module")
def client(sample_app):
    return TestClient(create_app(sample_app, 4480), base_url="http://127.0.0.1:4480")


W = {"X-Contrastia": "1"}


def test_host_origin_and_write_header(client):
    assert client.get("/api/status").status_code == 200
    assert client.get("/api/status", headers={"host": "evil.example"}).status_code == 421
    assert client.post("/api/journal", json={"kind": "note", "body": {"text": "x"}}).status_code == 403
    r = client.post("/api/journal", json={"kind": "note", "body": {"text": "x"}}, headers={**W, "origin": "https://evil.example"})
    assert r.status_code == 403
    assert client.post("/api/journal", json={"kind": "note", "body": {"text": "hello"}}, headers=W).status_code == 200
    assert "frame-ancestors 'none'" in client.get("/api/status").headers["content-security-policy"]


def walk_numbers(obj, path=""):
    """Yield (path, parent) for every number in a payload that is a record value."""
    if isinstance(obj, dict):
        if "value" in obj and isinstance(obj["value"], (int, float)) and not isinstance(obj["value"], bool):
            yield path, obj
        for k, v in obj.items():
            if k in ("spark", "inputs", "limits", "costs", "sensitivity", "years", "series", "volume", "matrix", "quotes_raw"):
                continue
            yield from walk_numbers(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_numbers(v, f"{path}[{i}]")


def test_every_number_has_a_provenance_card(client):
    payloads = [client.get("/api/morning").json(), client.get("/api/fundamentals/ALDR.S").json(),
                client.get("/api/security/ALDR.S").json(), client.get("/api/argentina").json()]
    n = 0
    for p in payloads:
        for path, node in walk_numbers(p):
            if "label_stats" in path or "factors" in path or "checks" in path or "evidence" in path:
                continue  # engine numbers carry the engine's own record ids
            assert node.get("id"), f"number without record id at {path}"
            card = client.get(f"/api/provenance/{node['id']}")
            assert card.status_code == 200, path
            n += 1
    assert n > 50


def test_time_travel_hides_later_records(client):
    now = client.get("/api/fundamentals/ALDR.S").json()
    then = client.get("/api/fundamentals/ALDR.S?as_of=2025-03-01").json()
    rev_now = [r for r in now["rows"] if r["field"] == "revenue:12m"][0]["cells"]["2024-12-31"]
    rev_then = [r for r in then["rows"] if r["field"] == "revenue:12m"][0]["cells"]["2024-12-31"]
    assert rev_now["value"] != rev_then["value"] and rev_now["versions"] == 2
    assert client.get("/api/morning?as_of=not-a-date").status_code == 400


def test_dcf_endpoint_and_bad_inputs(client):
    d = client.get("/api/dcf/ALDR.S").json()
    r = client.post("/api/dcf/ALDR.S", json=d["inputs"], headers=W).json()
    assert r["per_share"] > 0 and len(r["sensitivity"]["per_share"]) == 5
    bad = dict(d["inputs"], wacc=0.01)
    assert client.post("/api/dcf/ALDR.S", json=bad, headers=W).status_code == 400


def test_trade_guardrail_returns_409(client):
    r = client.post("/api/books/personal/trades", json={"subject": "ALDR.S", "side": "buy", "quantity": 5}, headers=W)
    assert r.status_code == 409 and r.json()["detail"]["rule"] == "thesis"


def test_export_asks_before_restricted_and_never_has_keys(sample_app):
    from contrastia.provenance import Record
    r = Record("X", "close", "2026-01-02", 1.0, "USD", "massive", "t", "req", "2026-01-02T00:00:00Z", "2026-01-02T00:00:00Z")
    sample_app.store.add_records([r])
    out = sample_app.export("security", {}, [r.id])
    assert out["needs_confirmation"] and "massive" in out["restricted_providers"]
    assert sample_app.export("security", {}, [r.id], confirm=True)["records"][0]["id"] == r.id
    sample_app.vault.set("FRED_API_KEY", "supersecretvalue")
    leak = Record("Y", "note", "2026-01-02", 1.0, "", "sample", "t", "req", "2026-01-02T00:00:00Z", "2026-01-02T00:00:00Z", note="supersecretvalue")
    sample_app.store.add_records([leak])
    with pytest.raises(ValueError):
        sample_app.export("x", {}, [leak.id], confirm=True)


def test_engine_is_get_only_and_local_only():
    with pytest.raises(EngineError):
        HttpEngine("http://example.com:9000")
    seen = []

    def handler(req):
        seen.append(req.method)
        return httpx.Response(200, json={"contract": "1", "name": "x"} if req.url.path.endswith("health") else [])
    e = HttpEngine("http://127.0.0.1:4484", client=httpx.Client(transport=httpx.MockTransport(handler)))
    e.health(), e.ideas(), e.evidence(entity="X"), e.ledger(), e.changes()
    assert set(seen) == {"GET"}
    public = [m for m in dir(HttpEngine) if not m.startswith("_")]
    assert not any(w in m for m in public for w in ("post", "put", "write", "set_", "delete", "register", "create", "update", "relabel"))
    bad = HttpEngine("http://localhost:4484", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"contract": "2"}))))
    with pytest.raises(EngineError):
        bad.health()


def test_fake_engine_follows_contract():
    f = FakeEngine()
    assert f.health()["contract"] == "1"
    for i in f.ideas():
        assert i["label"]["value"] in ("confirmed", "neutral", "contradicted", "not_evaluated")
        assert i["checks"] and all("registered_at" in c and "quality_flags" in c for c in i["checks"])
        assert i["name"] == i["subject"] and i["subject"].endswith(".S")  # the engine sends the ticker as the name
        assert all("reason" in c for c in i["checks"])
    led = f.ledger()
    assert verify_chain(led) == []
    for i in f.ideas():
        ref = i["label"]["ledger_ref"]
        e = [x for x in led if x["book_id"] == ref["book_id"] and x["seq"] == ref["seq"]][0]
        assert e["body"]["idea_id"] == i["idea_id"]
    tampered = [dict(x) for x in led]
    tampered[0] = dict(tampered[0], body=dict(tampered[0]["body"], label="confirmed" if tampered[0]["body"]["label"] != "confirmed" else "neutral"))
    assert verify_chain(tampered)


def test_label_history_hides_small_samples(sample_app):
    stats = {s["label"]: s for s in sample_app.ideas()["label_stats"]}
    assert stats["contradicted"]["too_small"] and stats["contradicted"]["mean_return"] is None
    assert stats["confirmed"]["mean_return"] is not None
    assert sample_app.ideas()["ledger"]["problems"] == []


def test_terminal_works_without_engine(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    assert a.engine is None and a.ideas()["connected"] is False
    assert a.changes() is not None and a.strip()


def test_parallel_requests_share_the_database_safely(client):
    """The browser loads several panels at once; worker threads must not trip over one connection."""
    from concurrent.futures import ThreadPoolExecutor

    paths = ["/api/morning", "/api/books", "/api/books/personal", "/api/security/ALDR.S", "/api/argentina", "/api/journal"] * 4
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda p: client.get(p).status_code, paths))
    assert set(codes) == {200}


def test_status_without_engine_is_an_object(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    assert a.status()["engine"]["connected"] is False


def test_morning_lists_big_moves_with_their_record(client):
    m = client.get("/api/morning").json()
    moves = [c for c in m["changes"] if c["kind"] == "move"]
    assert moves, "the invented crude oil drop should be listed"
    assert all(c["record"]["id"] for c in moves)


def test_ideas_are_normalized_with_company_names_and_pooling(sample_app):
    d = sample_app.ideas()
    by = {i["idea_id"]: i for i in d["ideas"]}
    assert by["I-101"]["display_name"] == "Dune Energy (invented)"  # filled from the terminal's own data
    aldr = by["I-104"]
    assert aldr["pooled"] and {c["result"] for c in aldr["checks"]} == {"neutral", "confirmed"}
    c = aldr["checks"][0]
    assert c["baseline_mean"] == 50.625 and c["threshold_text"] == "z 1.0" and c["window_text"] == "14 days"
    assert "feed ais-demo" in c["rule_summary"] and c["rule"]["measure"] == "count"
    assert d["total"] == 4 and sum(d["counts"].values()) == 4
    assert {f["status"]: f["status_help"] for f in d["health"]["feeds"]}["retired"].startswith("Quarantined by a kill rule")
    assert len(sample_app.ideas(limit=2)["ideas"]) == 2


def test_idea_detail_checks_snapshot_hash_against_the_ledger(client):
    d = client.get("/api/ideas/I-104").json()
    v = d["verification"]
    assert v["ledger_ok"] and all(r["ok"] for r in v["idea"])
    for cid in ("C-4", "C-5"):
        names = {r["check"]: r["ok"] for r in v["checks"][cid]}
        assert names["snapshot hash"] is True and names["record count"] is True and names["rule hash"] is True
    assert {e["feed_id"] for e in d["evidence"]} == {"ais-demo", "adsb-demo"}
    assert client.get("/api/ideas/..%2Fx").status_code in (400, 404)
    assert client.get("/api/ideas/NOPE").status_code == 404


def test_tampered_snapshot_is_flagged():
    from contrastia.engine.fake import FakeEngine
    from contrastia.engine.normalize import normalize_idea, verify_idea

    f = FakeEngine()
    idea = normalize_idea(f.idea("I-101"), lambda s: None)
    snap = dict(f.snapshot("S-881"), content_sha256="0" * 64)
    v = verify_idea(idea, f.ledger(), {"S-881": snap})
    assert {r["check"]: r["ok"] for r in v["checks"]["C-1"]}["snapshot hash"] is False
    wrong = dict(idea, label=dict(idea["label"], value="contradicted"))
    assert verify_idea(wrong, f.ledger(), {"S-881": f.snapshot("S-881")})["idea"][0]["ok"] is False


def test_sample_gold_tile_is_a_monthly_series(tmp_path):
    app = App(load_settings("sample", tmp_path), fake_engine=False)
    gold = next(t for t in app.strip() if t["subject"] == "SAMPLE:GOLD")
    assert gold["record"]["period"][4] == "-" and len(gold["record"]["period"]) == 7
    assert "invented" in gold["label"] and "missing" not in gold


def test_alerts_are_validated_and_report_their_state(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    states = {x["id"]: x for x in a.alert_list()}
    assert set(states) == {"a1", "a2", "a3"} and all("fired" in x and "detail" in x for x in states.values())
    item = a.add_alert({"subject": "aldr.s", "field": "close", "kind": "above", "threshold": "1"})
    assert item["subject"] == "ALDR.S" and item["text"] == "ALDR.S is above 1"
    assert next(x for x in a.alert_list() if x["id"] == item["id"])["fired"] is True
    for bad in (
        {"subject": "ALDR.S", "kind": "above", "threshold": "nan"},
        {"subject": "ALDR.S", "kind": "above", "threshold": "1e400"},
        {"subject": "ALDR.S", "kind": "sideways", "threshold": 1},
        {"subject": "<script>", "kind": "above", "threshold": 1},
        {"subject": "ALDR.S", "kind": "gap_above", "threshold": 5},
        {"subject": "ALDR.S", "kind": "move_pct", "threshold": -2},
        {"subject": "ALDR.S", "field": "__class__", "kind": "above", "threshold": 1},
    ):
        with pytest.raises(ValueError):
            a.add_alert(bad)
    assert a.delete_alert(item["id"]) == 1 and a.delete_alert(item["id"]) == 0
    assert a.add_alert({"subject": "AR:USD_BLUE", "kind": "below", "threshold": 1})["field"] == "sell"
    assert a.add_alert({"subject": "DUNE.S", "kind": "below", "threshold": 1})["field"] == "close"


def test_layouts_save_replace_and_delete(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    a.save_layout({"name": "  Alder   review ", "view": "security", "ticker": "aldr.s", "as_of": "2026-10-01"})
    a.save_layout({"name": "alder review", "view": "valuation", "ticker": "ALDR.S"})
    assert [(x["name"], x["view"]) for x in a.layouts()] == [("alder review", "valuation")]
    for bad in ({"name": "", "view": "morning"}, {"name": "x", "view": "privacy"}, {"name": "x", "view": "macro", "as_of": "yesterday"},
                {"name": "x", "view": "security", "ticker": "../etc"}):
        with pytest.raises(ValueError):
            a.save_layout(bad)
    assert a.delete_layout("ALDER REVIEW") == 1 and a.layouts() == []


def test_screener_rows_are_records_with_sources(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    out = a.screener()
    by = {r["subject"]: r for r in out["rows"]}
    assert "ALDR.S" in by and all(":" not in s for s in by)
    aldr = by["ALDR.S"]
    for key in ("price", "ret_1m", "ret_1y", "market_cap", "pe"):
        cell = aldr["cells"].get(key)
        assert cell and cell["id"] and a.provenance(cell["id"]), key
    ret = a.record(aldr["cells"]["ret_1m"]["id"])
    assert ret.provider == "derived" and len(ret.inputs) == 2
    early = a.screener(as_of="2025-03-01")
    e = {r["subject"]: r for r in early["rows"]}.get("ALDR.S")
    assert e is None or "ret_1y" in e["missing"]


def test_saved_screens_keep_every_version(tmp_path):
    a = App(load_settings("sample", tmp_path), fake_engine=False)
    a.save_screen({"name": "Cheap", "conditions": [{"column": "pe", "op": "<", "value": "15"}]})
    s = a.save_screen({"name": "cheap", "conditions": [{"column": "pe", "op": "<", "value": 12}, {"column": "ret_1y", "op": ">", "value": 0}]})
    assert s["name"] == "Cheap" and [v["version"] for v in s["versions"]] == [1, 2]
    assert s["versions"][0]["conditions"][0]["value"] == 15.0
    for bad in ({"name": "x", "conditions": [{"column": "__proto__", "op": "<", "value": 1}]},
                {"name": "x", "conditions": [{"column": "pe", "op": "=", "value": 1}]},
                {"name": "x", "conditions": [{"column": "pe", "op": "<", "value": "inf"}]}, {"name": "", "conditions": []}):
        with pytest.raises(ValueError):
            a.save_screen(bad)
    assert a.delete_screen("CHEAP") == 1 and a.screens() == []
