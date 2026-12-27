"""Return and risk statistics. Plain Python so every formula is readable and testable.

Each public function documents its formula; FORMULAS maps an id to that text so the interface
can show it on demand. Version numbers change whenever a formula changes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

TRADING_DAYS = 252
MIN_OBS = 20  # below this, statistics are shown with a warning

FORMULAS = {
    "simple_returns@1": "r_t = P_t / P_(t-1) - 1",
    "twr@1": "TWR = prod(1 + r_i) - 1, with each sub-period return r_i = (V_end - CF) / V_start - 1 for an external cash flow CF at the end of the sub-period",
    "cagr@1": "CAGR = (1 + total return)^(1 / years) - 1, years = calendar days / 365.25",
    "volatility@1": "sigma_annual = stdev(r, sample n-1) * sqrt(252)",
    "downside@1": "downside deviation = sqrt(sum(min(r - target, 0)^2) / n) * sqrt(252), target 0",
    "max_drawdown@1": "MDD = min over t of (V_t / max(V_0..V_t) - 1); dates of the peak, trough and recovery",
    "correlation@1": "Pearson correlation of daily simple returns on common dates",
    "risk_contribution@1": "RC_i = w_i * (Sigma w)_i / (w' Sigma w); contributions add to 1",
    "beta@1": "beta = cov(r_asset, r_bench) / var(r_bench)",
    "real_return@1": "real = (1 + nominal) / (1 + inflation) - 1",
}


def simple_returns(values: Sequence[float]) -> list[float]:
    return [values[i] / values[i - 1] - 1 for i in range(1, len(values)) if values[i - 1]]


def total_return(values: Sequence[float]) -> float:
    return values[-1] / values[0] - 1


def twr(sub_periods: Sequence[tuple[float, float, float]]) -> float:
    """sub_periods: (start value, end value before the flow, external cash flow at the end).

    The flow is added after measuring the period, so it does not count as performance.
    """
    g = 1.0
    for start, end, _flow in sub_periods:
        if start <= 0:
            raise ValueError("sub-period start value must be positive")
        g *= end / start
    return g - 1


def cagr(total: float, days: float) -> float:
    years = days / 365.25
    if years <= 0:
        raise ValueError("need a positive span")
    return (1 + total) ** (1 / years) - 1


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def stdev(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return float("nan")
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def volatility(returns: Sequence[float], periods: int = TRADING_DAYS) -> float:
    return stdev(returns) * math.sqrt(periods)


def downside_deviation(returns: Sequence[float], target: float = 0.0, periods: int = TRADING_DAYS) -> float:
    if not returns:
        return float("nan")
    return math.sqrt(sum(min(r - target, 0.0) ** 2 for r in returns) / len(returns)) * math.sqrt(periods)


@dataclass
class Drawdown:
    depth: float
    peak: str | None
    trough: str | None
    recovery: str | None  # None while still under water


def max_drawdown(values: Sequence[float], dates: Sequence[str]) -> Drawdown:
    if not values:
        return Drawdown(0.0, None, None, None)
    peak_v, peak_i = values[0], 0
    worst, w_peak, w_trough = 0.0, 0, 0
    for i, v in enumerate(values):
        if v > peak_v:
            peak_v, peak_i = v, i
        dd = v / peak_v - 1
        if dd < worst:
            worst, w_peak, w_trough = dd, peak_i, i
    recovery = None
    if worst < 0:
        level = values[w_peak]
        for j in range(w_trough + 1, len(values)):
            if values[j] >= level:
                recovery = dates[j]
                break
    return Drawdown(worst, dates[w_peak] if worst < 0 else None, dates[w_trough] if worst < 0 else None, recovery)


def covariance(a: Sequence[float], b: Sequence[float]) -> float:
    n = len(a)
    if n != len(b) or n < 2:
        return float("nan")
    ma, mb = mean(a), mean(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True)) / (n - 1)


def correlation(a: Sequence[float], b: Sequence[float]) -> float:
    sa, sb = stdev(a), stdev(b)
    if not sa or not sb or math.isnan(sa) or math.isnan(sb):
        return float("nan")
    return covariance(a, b) / (sa * sb)


def beta(asset: Sequence[float], bench: Sequence[float]) -> float:
    v = covariance(bench, bench)
    return covariance(asset, bench) / v if v else float("nan")


def cov_matrix(series: Sequence[Sequence[float]]) -> list[list[float]]:
    return [[covariance(a, b) for b in series] for a in series]


def risk_contributions(weights: Sequence[float], cov: Sequence[Sequence[float]]) -> list[float]:
    n = len(weights)
    sw = [sum(cov[i][j] * weights[j] for j in range(n)) for i in range(n)]
    var = sum(weights[i] * sw[i] for i in range(n))
    if var <= 0:
        return [float("nan")] * n
    return [weights[i] * sw[i] / var for i in range(n)]


def real_return(nominal: float, inflation: float) -> float:
    return (1 + nominal) / (1 + inflation) - 1


def align(a: dict[str, float], b: dict[str, float]) -> tuple[list[str], list[float], list[float]]:
    """Common dates only. Nothing is filled."""
    dates = sorted(set(a) & set(b))
    return dates, [a[d] for d in dates], [b[d] for d in dates]


def sample_warning(n: int) -> str | None:
    if n < MIN_OBS:
        return f"Only {n} observations. Too few to rely on this statistic."
    if n < 60:
        return f"{n} observations. Treat this as rough."
    return None
