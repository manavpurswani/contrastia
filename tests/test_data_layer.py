"""Store, provenance and connectors, with invented payloads shaped like each provider's."""
import json

import httpx
import pytest

from contrastia.connectors.ar import BcraConnector, BluelyticsConnector, DatosGobArConnector, DolarApiConnector
from contrastia.connectors.us import AlphaVantageConnector, FredConnector, MassiveConnector, SecConnector
from contrastia.provenance import Record, Status, derived, redact
from contrastia.vault import Vault


def rec(value, period="2026-01-02", known="2026-01-02T00:00:00Z", provider="fred", status=Status.FRESH):
    return Record("FRED:TEST", "value", period, value, "Percent", provider, "test", "GET x?api_key=SECRET1", known, known, status)


def test_redaction_and_ids():
    r = rec(1.0)
    assert "SECRET1" not in r.request and "REDACTED" in r.request
    assert r.id == rec(1.0).id and r.id != rec(2.0).id
    assert "abc" not in redact("https://x/y?series=1&apiKey=abc&apikey=def")


def test_store_confirms_restates_and_time_travels(store):
    store.add_records([rec(1.0, known="2026-01-02T00:00:00Z")])
    c = store.add_records([rec(1.0, known="2026-01-03T00:00:00Z")])
    assert c["confirmed"] == 1 and store.count() == 1
    c = store.add_records([rec(1.5, known="2026-01-05T00:00:00Z")])
    assert c["restated"] == 1
    assert store.latest("FRED:TEST").value == 1.5
    assert store.latest("FRED:TEST").status == Status.RESTATED
    assert store.latest("FRED:TEST", as_of="2026-01-04").value == 1.0
    assert store.latest("FRED:TEST", as_of="2026-01-01") is None
    assert len(store.versions("FRED:TEST", "value", "2026-01-02")) == 2


def test_raw_is_written_once(store):
    h = store.put_raw("fred", "req", b'{"a":1}')
    assert store.put_raw("fred", "req", b'{"a":1}') == h
    assert store.get_raw(h) == b'{"a":1}'


def test_derived_carries_inputs_and_worst_status():
    a, b = rec(1.0), rec(2.0, status=Status.STALE)
    d = derived("X", "spread", "2026-01-02", 1.0, "pp", "spread@1", [a, b])
    assert d.inputs == (a.id, b.id) and d.status == Status.STALE and d.provider == "derived"


def client_for(routes):
    def handler(request: httpx.Request):
        for frag, (code, body) in routes.items():
            if frag in str(request.url):
                return httpx.Response(code, content=body if isinstance(body, bytes) else json.dumps(body).encode())
        return httpx.Response(404, content=b"{}")
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_bcra_parse_and_quarantine(store):
    body = {"status": 200, "results": [{"idVariable": 5, "detalle": [{"fecha": "2026-01-02", "valor": 1000.5}, {"fecha": "2026-01-05", "valor": 1001.0}]}]}
    c = BcraConnector(store, client=client_for({"Monetarias/5": (200, body)}))
    out = c.run("AR:USD_WHOLESALE")
    assert out["ok"] and out["records"] == 2
    r = store.latest("AR:USD_WHOLESALE")
    assert r.value == 1001.0 and r.provider == "bcra" and r.raw_ref
    bad = BcraConnector(store, client=client_for({"Monetarias/5": (200, {"weird": True})}))
    out = bad.run("AR:USD_WHOLESALE")
    assert out["kind"] == "quarantined" and "bcra" in store.quarantined()
    assert bad.run("AR:USD_WHOLESALE")["kind"] == "Quarantined"  # not called again
    assert store.latest("AR:USD_WHOLESALE").value == 1001.0  # cache still serves


def test_offline_degrades_to_labelled_cache(store):
    body = [{"date": "2026-01-02", "source": "Blue", "value_sell": 1200.0, "value_buy": 1180.0}]
    BluelyticsConnector(store, client=client_for({"evolution": (200, body)})).run("AR:USD_BLUE")

    def boom(request):
        raise httpx.ConnectError("offline")
    off = BluelyticsConnector(store, client=httpx.Client(transport=httpx.MockTransport(boom)))
    out = off.run("AR:USD_BLUE")
    assert not out["ok"] and "offline" in out["error"]
    assert store.latest("AR:USD_BLUE", "sell").value == 1200.0
    assert store.last_fetch("bluelytics")["ok"] == 0


def test_dolarapi_flags_wide_spread(store):
    body = [{"casa": "bolsa", "compra": 1000, "venta": 1500, "fechaActualizacion": "2026-01-02T15:00:00.000Z"},
            {"casa": "blue", "compra": 1190, "venta": 1210, "fechaActualizacion": "2026-01-02T15:00:00.000Z"}]
    DolarApiConnector(store, client=client_for({"dolares": (200, body)})).run("AR:USD_ALL")
    assert store.latest("AR:USD_MEP", "sell").status == Status.SUSPECT
    assert store.latest("AR:USD_BLUE", "sell").status == Status.FRESH


def test_datosgobar_records_licence(store):
    body = {"data": [["2026-01-01", 100.0], ["2026-02-01", 102.0]], "meta": [{}, {"dataset": {"license": "Creative Commons Attribution 4.0", "source": "INDEC"}}]}
    DatosGobArConnector(store, client=client_for({"series": (200, body)})).run("AR:CPI")
    assert "Creative Commons" in store.latest("AR:CPI").note


def test_sec_facts_restatement_and_filings(store, secrets):
    tickers = {"0": {"cik_str": 1234, "ticker": "EXMP", "title": "Example Corp"}}
    facts = {"entityName": "Example Corp", "cik": 1234, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2025-01-01", "end": "2025-12-31", "val": 1000, "form": "10-K", "filed": "2026-02-10", "accn": "a1"},
        {"start": "2025-01-01", "end": "2025-12-31", "val": 1050, "form": "10-K/A", "filed": "2026-05-01", "accn": "a2"},
        {"start": "2025-07-01", "end": "2025-12-31", "val": 600, "form": "10-K", "filed": "2026-02-10", "accn": "a1"},
    ]}}}, "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2026-01-31", "val": -5, "form": "10-K", "filed": "2026-02-10"}]}}}}}
    subs = {"cik": 1234, "name": "Example Corp", "filings": {"recent": {"form": ["10-K", "4"], "accessionNumber": ["0001-26-1", "0001-26-2"], "filingDate": ["2026-02-10", "2026-02-11"], "reportDate": ["2025-12-31", ""], "primaryDocument": ["x.htm", "y.xml"]}}}
    seen_ua = []

    def handler(request):
        seen_ua.append(request.headers.get("user-agent"))
        u = str(request.url)
        body = tickers if "company_tickers" in u else facts if "companyfacts" in u else subs
        return httpx.Response(200, content=json.dumps(body).encode())
    c = SecConnector(store, secrets, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert c.run("EXMP")["ok"]
    assert set(seen_ua) == {"Example Research you@example.com"}
    latest = store.latest("EXMP", "revenue:12m")
    assert latest.value == 1050 and latest.status == Status.RESTATED
    assert store.latest("EXMP", "revenue:12m", as_of="2026-03-01").value == 1000
    assert store.latest("EXMP", "revenue:3m") is None  # 6-month span skipped
    assert store.series("EXMP", "shares_outstanding")[0].status == Status.SUSPECT
    c.run("EXMP", kind="filings")
    f = store.kv_get("filings:EXMP")
    assert [r["form"] for r in f["rows"]] == ["10-K"]


def test_needs_key_and_price_sanity(store):
    out = MassiveConnector(store, None).run("EXMP")
    assert out["kind"] == "NeedsKey"
    body = {"status": "OK", "results": [{"t": 1767571200000, "o": 10, "h": 11, "l": 9, "c": 10, "v": 100},
                                         {"t": 1767657600000, "o": 10, "h": 200, "l": 9, "c": 150, "v": 100}]}
    from tests.conftest import FakeSecrets
    c = MassiveConnector(store, FakeSecrets(MASSIVE_API_KEY="x"), client=client_for({"aggs": (200, body)}))
    assert c.run("EXMP")["ok"]
    closes = store.series("EXMP", "close")
    assert closes[-1].status == Status.SUSPECT and "split" in closes[-1].note


def test_alphavantage_limit_message_is_not_quarantine(store):
    from tests.conftest import FakeSecrets
    c = AlphaVantageConnector(store, FakeSecrets(ALPHAVANTAGE_API_KEY="x"), client=client_for({"query": (200, {"Information": "rate limit"})}))
    out = c.run("EXMP")
    assert not out["ok"] and out["kind"] == "unavailable" and "alphavantage" not in store.quarantined()


def test_fred_parse_marks_copyright(store):
    raw = json.dumps([{"SP500": {"title": "S&P 500", "units": "Index", "frequency": "Daily", "notes": "Copyright 2026 S&P", "data": {"2026-01-02": 6000.0}}}]).encode()
    c = FredConnector(store, None)
    recs = c.parse("FRED:SP500", raw, "req", "2026-01-03T00:00:00Z", "h")
    assert recs[0].note.startswith("third-party") and recs[0].connector.startswith("openbb-fred")


def test_rate_guard(store):
    for _ in range(5):
        store.log_fetch("massive", "X", True)
    from tests.conftest import FakeSecrets
    out = MassiveConnector(store, FakeSecrets(MASSIVE_API_KEY="x"), client=client_for({})).run("X")
    assert out["kind"] == "RateLimited"


def test_vault_roundtrip_and_ciphertext(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTRASTIA_VAULT_BACKEND", "file")
    env = tmp_path / ".env"
    env.write_text("FRED_API_KEY=abc123secret\nSEC_USER_AGENT=Example you@example.com\n")
    v = Vault(tmp_path / "vault.enc", tmp_path / "keys" / "vault.key")
    assert sorted(v.import_env(env)) == ["FRED_API_KEY", "SEC_USER_AGENT"]
    assert b"abc123secret" not in (tmp_path / "vault.enc").read_bytes()
    assert Vault(tmp_path / "vault.enc", tmp_path / "keys" / "vault.key").get("FRED_API_KEY") == "abc123secret"
    assert oct((tmp_path / "keys" / "vault.key").stat().st_mode & 0o777) == "0o600"
    assert {d["name"]: d["present"] for d in v.describe()}["MASSIVE_API_KEY"] is False
    from contrastia.vault import VaultError
    with pytest.raises(VaultError):
        Vault(tmp_path / "vault.enc", tmp_path / "other.key").get("FRED_API_KEY")


def test_vault_key_lives_in_the_keychain_not_a_file(tmp_path, fake_keychain):
    from contrastia.vault import KEYRING_SERVICE

    key_file = tmp_path / "keys" / "vault.key"
    v = Vault(tmp_path / "vault.enc", key_file)
    v.set("FRED_API_KEY", "abc123secret")
    assert v.backend == "keyring"
    assert not key_file.exists()
    assert list(fake_keychain.items) == [(KEYRING_SERVICE, v.keyring_account)]
    assert Vault(tmp_path / "vault.enc", key_file).get("FRED_API_KEY") == "abc123secret"
    # a second data folder gets its own item
    other = Vault(tmp_path / "b" / "vault.enc", key_file)
    assert other.keyring_account != v.keyring_account


def test_old_key_file_moves_into_the_keychain(tmp_path, monkeypatch, fake_keychain):
    key_file = tmp_path / "keys" / "vault.key"
    monkeypatch.setenv("CONTRASTIA_VAULT_BACKEND", "file")
    Vault(tmp_path / "vault.enc", key_file).set("MASSIVE_API_KEY", "m-secret")
    assert key_file.exists()
    monkeypatch.delenv("CONTRASTIA_VAULT_BACKEND")
    v = Vault(tmp_path / "vault.enc", key_file)
    assert v.backend == "keyring" and not key_file.exists()
    assert v.get("MASSIVE_API_KEY") == "m-secret"


def test_wrong_key_file_is_not_moved(tmp_path, monkeypatch, fake_keychain):
    from cryptography.fernet import Fernet

    from contrastia.vault import VaultError

    monkeypatch.setenv("CONTRASTIA_VAULT_BACKEND", "file")
    Vault(tmp_path / "vault.enc", tmp_path / "a.key").set("FRED_API_KEY", "x")
    wrong = tmp_path / "b.key"
    wrong.write_bytes(Fernet.generate_key())
    monkeypatch.delenv("CONTRASTIA_VAULT_BACKEND")
    with pytest.raises(VaultError):
        Vault(tmp_path / "vault.enc", wrong)
    assert wrong.exists() and fake_keychain.items == {}


def test_no_keychain_falls_back_to_the_file(tmp_path, monkeypatch):
    import keyring
    from keyring.backends import fail

    from contrastia.vault import VaultError

    keyring.set_keyring(fail.Keyring())
    v = Vault(tmp_path / "vault.enc", tmp_path / "vault.key")
    assert v.backend == "file" and (tmp_path / "vault.key").exists()
    monkeypatch.setenv("CONTRASTIA_VAULT_BACKEND", "keyring")
    with pytest.raises(VaultError):
        Vault(tmp_path / "vault2.enc", tmp_path / "vault2.key")


def test_vault_without_its_key_says_so(tmp_path, fake_keychain):
    from contrastia.vault import VaultError

    v = Vault(tmp_path / "vault.enc", tmp_path / "vault.key")
    v.set("FRED_API_KEY", "x")
    fake_keychain.items.clear()
    with pytest.raises(VaultError, match="neither the keychain nor the key file"):
        Vault(tmp_path / "vault.enc", tmp_path / "vault.key")


def test_old_env_names_still_work_with_a_warning(tmp_path, monkeypatch):
    from contrastia.config import load_settings

    monkeypatch.delenv("CONTRASTIA_ENGINE_URL", raising=False)
    monkeypatch.setenv("MERIDIAN_ENGINE_URL", "http://127.0.0.1:4489")
    with pytest.warns(FutureWarning, match="CONTRASTIA_ENGINE_URL"):
        s = load_settings("sample", tmp_path)
    assert s.engine_url == "http://127.0.0.1:4489"
    monkeypatch.setenv("CONTRASTIA_ENGINE_URL", "http://127.0.0.1:4488")
    assert load_settings("sample", tmp_path).engine_url == "http://127.0.0.1:4488"


def test_old_database_file_is_moved_once(tmp_path):
    from contrastia.config import load_settings

    ws = tmp_path / "live"
    ws.mkdir()
    (ws / "meridian.db").write_bytes(b"old")
    (ws / "meridian.db-wal").write_bytes(b"wal")
    s = load_settings("live", tmp_path)
    assert s.db_path.read_bytes() == b"old" and (ws / "contrastia.db-wal").exists()
    assert not (ws / "meridian.db").exists()


def pink_sheet(rows, extra_part=None):
    """A tiny invented workbook shaped like the World Bank monthly Pink Sheet."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    strings: list[str] = []

    def s(text):
        if text not in strings:
            strings.append(text)
        return strings.index(text)

    xml_rows = []
    for n, cells in enumerate(rows, start=1):
        cs = []
        for col, v in cells.items():
            if isinstance(v, str):
                cs.append(f'<c r="{col}{n}" t="s"><v>{s(v)}</v></c>')
            else:
                cs.append(f'<c r="{col}{n}"><v>{v}</v></c>')
        xml_rows.append(f'<row r="{n}">{"".join(cs)}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
                   f'<sheet name="Description" sheetId="1" r:id="rId1"/><sheet name="Monthly Prices" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><sheetData/></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", extra_part or f'<worksheet xmlns="{main}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(f"<si><t>{escape(t)}</t></si>" for t in strings) + "</sst>")
    return buf.getvalue()


PINK_ROWS = [
    {"A": "World Bank Commodity Price Data (The Pink Sheet)"},
    {"A": "Updated on January 05, 2026"},
    {"B": "Crude oil, average", "C": "Gold", "D": "Silver", "E": "Copper"},
    {"B": "($/bbl)", "C": "($/troy oz)", "D": "($/troy oz)", "E": "($/mt)"},
    {"A": "2025M10", "B": 60.1, "C": 2000.5, "D": 30.25, "E": 9000},
    {"A": "2025M11", "B": 61.0, "C": 2050.0, "D": "…", "E": 9100},
]
LANDING_HTML = b'<a href="https://thedocs.worldbank.org/en/doc/abc-0050012026/related/CMO-Historical-Data-Monthly.xlsx">Monthly prices</a>'


def test_worldbank_reads_gold_from_the_monthly_workbook(store):
    from contrastia.connectors.world import WorldBankConnector

    seen = []

    def handler(request):
        seen.append(str(request.url))
        if "commodity-markets" in str(request.url):
            return httpx.Response(200, content=LANDING_HTML)
        if request.url.host == "thedocs.worldbank.org":
            return httpx.Response(200, content=pink_sheet(PINK_ROWS))
        return httpx.Response(404)

    out = WorldBankConnector(store, client=httpx.Client(transport=httpx.MockTransport(handler))).run("WB:PINK")
    assert out["ok"], out
    gold = store.latest("WB:GOLD")
    assert gold.value == 2050.0 and gold.period == "2025-11" and gold.unit == "USD per troy ounce"
    assert "monthly average" in gold.note and "january 05, 2026" in gold.note.lower()
    assert gold.request.endswith("/abc-0050012026/related/CMO-Historical-Data-Monthly.xlsx")
    assert store.latest("WB:SILVER").period == "2025-10"  # "…" means no price that month, never filled
    assert store.latest("WB:COPPER").unit == "USD per metric ton"
    assert store.kv_get("worldbank:workbook_url")["url"] == gold.request


def test_worldbank_refuses_changed_units_and_dtds(store):
    from contrastia.connectors.world import WorldBankConnector

    rows = [dict(r) for r in PINK_ROWS]
    rows[3]["C"] = "($/kg)"
    c = WorldBankConnector(store, client=client_for({"commodity-markets": (200, LANDING_HTML), "thedocs": (200, pink_sheet(rows))}))
    out = c.run("WB:PINK")
    assert out["kind"] == "quarantined" and "unit" in out["error"]

    store.release("worldbank")
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><worksheet>&a;</worksheet>'
    from contrastia.connectors.world import read_sheet
    with pytest.raises(Exception, match="DTD"):
        read_sheet(pink_sheet(PINK_ROWS, extra_part=bomb), "Monthly Prices")


def test_worldbank_ignores_links_to_other_hosts(store):
    from contrastia.connectors.world import WorldBankConnector

    page = b'<a href="https://evil.example/CMO-Historical-Data-Monthly.xlsx">x</a>'
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if "commodity-markets" in str(request.url):
            return httpx.Response(200, content=page)
        return httpx.Response(200, content=pink_sheet(PINK_ROWS))

    out = WorldBankConnector(store, client=httpx.Client(transport=httpx.MockTransport(handler))).run("WB:PINK")
    assert out["ok"] and "evil.example" not in hosts and "thedocs.worldbank.org" in hosts
