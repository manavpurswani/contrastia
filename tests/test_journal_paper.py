"""Journal rules and every paper guardrail, each tried and broken on purpose."""
from datetime import UTC, datetime

import pytest

from contrastia.journal import Journal, JournalError
from contrastia.paper import Books, GuardrailError
from contrastia.provenance import Record, Status


def close(subject, period, value, status=Status.FRESH, provider="massive"):
    return Record(subject, "close", period, value, "USD", provider, "t", "req", period + "T21:00:00Z", period + "T21:00:00Z", status)


@pytest.fixture
def env(store, tmp_path):
    j = Journal(store.conn)
    b = Books(store, j, tmp_path / "books")
    b.create("p", {"starting_notional": 10000, "sectors": {"AAA": "Tech", "BBB": "Tech", "CCC": "Energy"},
                   "limits": {"max_position_pct": 20, "max_sector_pct": 30, "cooling_off_hours": 24, "max_input_age_days": 5,
                              "loss_review_pct": 8, "max_drawdown_pct": 15}})
    days = [f"2026-12-{d:02d}" for d in (14, 15, 16, 17, 18, 21, 22, 23)]
    for i, d in enumerate(days):
        store.add_records([close("AAA", d, 10 + i * 0.1), close("BBB", d, 20.0), close("CCC", d, 5.0)])
    return store, j, b


def at(s):
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def thesis(j, created="2026-12-10T12:00:00Z", subject="AAA"):
    return j.add("thesis", {"claim": "c", "falsifier": "f"}, book="p", subject=subject, created_at=created)


def test_thesis_needs_falsifier_and_entries_are_immutable(store):
    j = Journal(store.conn)
    with pytest.raises(JournalError):
        j.add("thesis", {"claim": "Something"})
    t = j.add("thesis", {"claim": "Something", "falsifier": "Revenue falls", "horizon": "2026-01-01"})
    import sqlite3
    with pytest.raises(sqlite3.DatabaseError):
        store.conn.execute("UPDATE journal SET title='x' WHERE id=?", (t["id"],))
    with pytest.raises(sqlite3.DatabaseError):
        store.conn.execute("DELETE FROM journal WHERE id=?", (t["id"],))
    c = j.add("correction", {"text": "Horizon should be 2027"}, corrects=t["id"])
    assert c["corrects"] == t["id"]
    assert j.list()[1]["corrected"] is True
    assert j.verify_chain()["ok"]
    assert [x["id"] for x in j.due_reviews("2026-06-01")] == [t["id"]]
    j.add("review", {"thesis_id": t["id"], "reason": "luck", "tags": ["sized too big"], "outcome": "x"})
    assert j.due_reviews("2026-06-01") == [] and j.patterns()["tags"] == {"sized too big": 1}
    assert j.search("revenue")[0]["id"] == t["id"]


def test_chain_detects_tampering(store):
    j = Journal(store.conn)
    j.add("note", {"text": "one"})
    j.add("note", {"text": "two"})
    store.conn.execute("DROP TRIGGER journal_no_update")
    store.conn.execute("UPDATE journal SET title='changed' WHERE seq=1")
    assert j.verify_chain()["ok"] is False


def test_buy_needs_thesis_and_cooling_off(env):
    store, j, b = env
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "buy", 10, None, now=at("2026-12-22T15:00:00"))
    assert e.value.rule == "thesis"
    t = thesis(j, created="2026-12-22T10:00:00Z")
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "buy", 10, t["id"], now=at("2026-12-22T15:00:00"))
    assert e.value.rule == "cooling_off"


def test_fill_at_next_close_with_costs(env):
    store, j, b = env
    t = thesis(j)
    tr = b.log_trade("p", "AAA", "buy", 100, t["id"], now=at("2026-12-18T15:00:00"))
    assert tr["status"] == "filled" and tr["fill_period"] == "2026-12-21"
    assert tr["cost"] == pytest.approx(100 * tr["fill_price"] * 10 / 1e4)
    late = b.log_trade("p", "AAA", "buy", 10, t["id"], now=at("2026-12-23T22:00:00"))
    assert late["status"] == "pending"  # no close after the 23rd yet


def test_position_and_sector_limits(env):
    store, j, b = env
    t = thesis(j)
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "BBB", "buy", 150, t["id"], now=at("2026-12-18T15:00:00"))  # 3000 / 10000 = 30% > 20%
    assert e.value.rule == "max_position"
    b.log_trade("p", "BBB", "buy", 90, t["id"], now=at("2026-12-18T15:00:00"))  # 18%
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "buy", 150, thesis(j, subject="AAA")["id"], now=at("2026-12-21T15:00:00"))  # Tech 18% + ~15.6%
    assert e.value.rule == "max_sector"


def test_no_short_and_stale_or_suspect_inputs(env):
    store, j, b = env
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "sell", 5, None, now=at("2026-12-22T15:00:00"))
    assert e.value.rule == "no_short"
    t = thesis(j)
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "buy", 1, t["id"], now=at("2027-01-20T15:00:00"))
    assert e.value.rule == "input_fresh"
    store.add_records([close("CCC", "2026-12-24", 50.0, Status.SUSPECT)])
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "CCC", "buy", 1, t["id"], now=at("2026-12-24T23:00:00"))
    assert e.value.rule == "input_fresh"


def test_loss_review_and_drawdown_pause(env):
    store, j, b = env
    t = thesis(j, subject="CCC")
    b.log_trade("p", "CCC", "buy", 300, t["id"], now=at("2026-12-14T22:00:00"))  # 1500 at 5.0 on the 15th
    store.add_records([close("CCC", "2026-12-24", 4.0), close("AAA", "2026-12-24", 10.8), close("BBB", "2026-12-24", 20.0)])  # -20%
    t2 = thesis(j, subject="AAA")
    with pytest.raises(GuardrailError) as e:
        b.log_trade("p", "AAA", "buy", 10, t2["id"], now=at("2026-12-25T15:00:00"))
    assert e.value.rule == "loss_review"
    j.add("review", {"thesis_id": t["id"], "reason": "missed", "outcome": "fell"}, book="p", subject="CCC")
    b.log_trade("p", "AAA", "buy", 10, t2["id"], now=at("2026-12-25T15:00:00"))


def test_drawdown_pause(env, tmp_path):
    store, j, b = env
    b.create("dd", {"starting_notional": 1000, "limits": {"max_position_pct": 100, "max_sector_pct": 100, "cooling_off_hours": 0,
                                                          "max_drawdown_pct": 15, "loss_review_pct": 100, "max_input_age_days": 5}})
    t = thesis(j, subject="CCC")
    b.log_trade("dd", "CCC", "buy", 190, t["id"], now=at("2026-12-14T22:00:00"))
    store.add_records([close("CCC", "2026-12-24", 3.5), close("AAA", "2026-12-24", 10.8)])
    with pytest.raises(GuardrailError) as e:
        b.log_trade("dd", "AAA", "buy", 1, thesis(j)["id"], now=at("2026-12-25T15:00:00"))
    assert e.value.rule == "drawdown_pause"


def test_notional_fixed_golive_locked_and_mandate_logged(env):
    store, j, b = env
    b.write_golive("p", "30 trades")
    path = b.dir / "p" / "mandate.yaml"
    path.write_text(path.read_text().replace("starting_notional: 10000", "starting_notional: 50000"))
    m = b.mandate("p")
    assert m["starting_notional"] == 10000 and "_notice" in m
    assert len(b.mandate_history("p")) == 2
    b.log_trade("p", "AAA", "buy", 10, thesis(j)["id"], now=at("2026-12-18T15:00:00"))
    with pytest.raises(GuardrailError):
        b.write_golive("p", "changed after the fact")
    import sqlite3
    with pytest.raises(sqlite3.DatabaseError):
        store.conn.execute("DELETE FROM trades")


def test_no_broker_code_paths():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "src" / "contrastia"
    text = " ".join(p.read_text().lower() for p in src.rglob("*.py"))
    for word in ("alpaca", "ibkr", "interactive brokers", "place_order", "submit_order", "send_order"):
        assert word not in text


def test_odd_quantities_are_refused_before_anything_else(env):
    _, _, b = env
    for q in (-1, 0, float("nan"), float("inf"), 2e9):
        checks = b.checks("p", "AAA", "buy", q, None, now=at("2026-12-22T22:00:00"))
        assert checks[0].rule == "quantity" and not checks[0].ok
    assert b.checks("p", "AAA", "short", 1, None, now=at("2026-12-22T22:00:00"))[0].rule == "side"
