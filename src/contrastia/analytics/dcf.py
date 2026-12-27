"""Discounted cash flow workbench (formula dcf@1).

Free cash flow to the firm each year t = 1..N:
    revenue_t   = revenue_(t-1) * (1 + growth_t)
    ebit_t      = revenue_t * margin_t
    nopat_t     = ebit_t * (1 - tax)
    reinvest_t  = nopat_t * reinvestment_t
    fcff_t      = nopat_t - reinvest_t
    pv_t        = fcff_t / (1 + wacc)^t
Terminal value at N (Gordon): TV = fcff_N * (1 + g) / (wacc - g), discounted by (1 + wacc)^N.
Enterprise value = sum(pv_t) + pv(TV). Equity = EV - net debt. Value per share = equity / shares.

Reverse DCF: the single constant growth rate (other inputs unchanged) whose value per share
equals the market price, found by bisection.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

FORMULA = "dcf@1"


@dataclass
class DcfInputs:
    base_revenue: float
    growth: list[float]  # per year
    margin: list[float]  # EBIT margin per year
    tax_rate: float
    reinvestment: list[float]  # share of NOPAT reinvested per year
    wacc: float
    terminal_growth: float
    net_debt: float
    shares: float
    price: float | None = None

    def years(self) -> int:
        return len(self.growth)

    def validate(self) -> None:
        n = self.years()
        if n < 1 or n > 30:
            raise ValueError("between 1 and 30 forecast years")
        if len(self.margin) != n or len(self.reinvestment) != n:
            raise ValueError("growth, margin and reinvestment need one value per year")
        if self.wacc <= self.terminal_growth:
            raise ValueError("discount rate must be above terminal growth")
        if self.shares <= 0:
            raise ValueError("share count must be positive")
        if self.base_revenue <= 0:
            raise ValueError("base revenue must be positive")


@dataclass
class DcfYear:
    year: int
    revenue: float
    ebit: float
    nopat: float
    reinvestment: float
    fcff: float
    discount_factor: float
    pv: float


@dataclass
class DcfResult:
    years: list[DcfYear]
    pv_explicit: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    per_share: float
    terminal_share: float  # share of EV that comes from the terminal value
    upside: float | None
    formula: str = FORMULA
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def run(inp: DcfInputs) -> DcfResult:
    inp.validate()
    rev = inp.base_revenue
    rows: list[DcfYear] = []
    pv_sum = 0.0
    for t in range(1, inp.years() + 1):
        rev = rev * (1 + inp.growth[t - 1])
        ebit = rev * inp.margin[t - 1]
        nopat = ebit * (1 - inp.tax_rate)
        reinv = nopat * inp.reinvestment[t - 1]
        fcff = nopat - reinv
        df = 1 / (1 + inp.wacc) ** t
        pv = fcff * df
        pv_sum += pv
        rows.append(DcfYear(t, rev, ebit, nopat, reinv, fcff, df, pv))
    last = rows[-1]
    tv = last.fcff * (1 + inp.terminal_growth) / (inp.wacc - inp.terminal_growth)
    pv_tv = tv * last.discount_factor
    ev = pv_sum + pv_tv
    equity = ev - inp.net_debt
    per_share = equity / inp.shares
    warnings = []
    share_tv = pv_tv / ev if ev else float("nan")
    if ev > 0 and share_tv > 0.75:
        warnings.append(f"{share_tv:.0%} of the value comes from the terminal value.")
    if equity <= 0:
        warnings.append("Net debt exceeds enterprise value: equity value is zero or negative.")
    upside = (per_share / inp.price - 1) if inp.price else None
    return DcfResult(rows, pv_sum, tv, pv_tv, ev, equity, per_share, share_tv, upside, warnings=warnings)


def _with_growth(inp: DcfInputs, g: float) -> DcfInputs:
    d = asdict(inp)
    d["growth"] = [g] * inp.years()
    return DcfInputs(**d)


def implied_growth(inp: DcfInputs, lo: float = -0.5, hi: float = 1.0, tol: float = 1e-7) -> float | None:
    """Constant yearly growth that makes value per share equal the price. None if not bracketed."""
    if not inp.price:
        return None

    def f(g: float) -> float:
        return run(_with_growth(inp, g)).per_share - inp.price

    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        fm = f(mid)
        if abs(fm) < tol or hi - lo < tol:
            return mid
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def sensitivity(inp: DcfInputs, waccs: list[float], terminal_growths: list[float]) -> list[list[float | None]]:
    """Value per share for each discount rate (rows) and terminal growth (columns)."""
    grid: list[list[float | None]] = []
    for w in waccs:
        row: list[float | None] = []
        for g in terminal_growths:
            d = asdict(inp)
            d["wacc"], d["terminal_growth"] = w, g
            try:
                row.append(run(DcfInputs(**d)).per_share)
            except ValueError:
                row.append(None)
        grid.append(row)
    return grid
