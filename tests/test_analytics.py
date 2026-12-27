import math

import pytest

from contrastia.analytics import dcf
from contrastia.analytics import returns as R


def approx(a, b, tol=1e-9):
    return abs(a - b) <= tol * max(1.0, abs(b))


def test_dcf_worked_example():
    inp = dcf.DcfInputs(base_revenue=100, growth=[0.10, 0.10], margin=[0.2, 0.2], tax_rate=0.25,
                        reinvestment=[0.4, 0.4], wacc=0.10, terminal_growth=0.02, net_debt=10, shares=10, price=10)
    out = dcf.run(inp)
    assert approx(out.years[0].fcff, 9.9) and approx(out.years[1].fcff, 10.89)
    assert approx(out.pv_explicit, 18.0)
    assert approx(out.terminal_value, 138.8475)
    assert approx(out.pv_terminal, 114.75)
    assert approx(out.enterprise_value, 132.75)
    assert approx(out.per_share, 12.275)
    assert approx(out.upside, 0.2275)
    assert out.warnings  # terminal value is 86% of EV


def test_reverse_dcf_recovers_growth():
    inp = dcf.DcfInputs(base_revenue=100, growth=[0.07] * 5, margin=[0.2] * 5, tax_rate=0.25,
                        reinvestment=[0.3] * 5, wacc=0.09, terminal_growth=0.02, net_debt=0, shares=10)
    price = dcf.run(inp).per_share
    inp.price = price
    g = dcf.implied_growth(inp)
    assert g is not None and abs(g - 0.07) < 1e-5


def test_dcf_rejects_bad_inputs():
    with pytest.raises(ValueError):
        dcf.run(dcf.DcfInputs(100, [0.1], [0.2], 0.25, [0.4], 0.02, 0.03, 0, 10))
    grid = dcf.sensitivity(dcf.DcfInputs(100, [0.1], [0.2], 0.25, [0.4], 0.08, 0.02, 0, 10), [0.03, 0.08], [0.02, 0.04])
    assert grid[0][1] is None and grid[1][0] is not None


def test_returns_and_drawdown():
    v = [100, 110, 99, 120]
    d = ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]
    r = R.simple_returns(v)
    assert approx(r[1], -0.1)
    dd = R.max_drawdown(v, d)
    assert approx(dd.depth, -0.1) and dd.peak == d[1] and dd.trough == d[2] and dd.recovery == d[3]
    dd2 = R.max_drawdown([100, 90, 95], d[:3])
    assert dd2.recovery is None


def test_twr_ignores_cash_flows():
    assert approx(R.twr([(100, 110, 50), (160, 144, 0)]), -0.01)


def test_volatility_and_downside():
    rets = [0.01, -0.02, 0.03, -0.01]
    m = sum(rets) / 4
    sd = math.sqrt(sum((x - m) ** 2 for x in rets) / 3)
    assert approx(R.volatility(rets), sd * math.sqrt(252))
    assert approx(R.downside_deviation(rets), math.sqrt((0.02**2 + 0.01**2) / 4) * math.sqrt(252))


def test_risk_contributions_add_to_one():
    rc = R.risk_contributions([0.5, 0.5], [[0.04, 0.0], [0.0, 0.01]])
    assert approx(rc[0], 0.8) and approx(rc[1], 0.2)


def test_real_return_and_cagr():
    assert approx(R.real_return(0.5, 0.25), 0.2)
    assert approx(R.cagr(0.21, 365.25 * 2), 0.1)
    assert R.sample_warning(5) and R.sample_warning(100) is None
