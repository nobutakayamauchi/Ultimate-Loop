"""Cross-check net returns on a frozen calendar. No quotes or account access."""

import math
from statistics import fmean, stdev

from .falsify import _day, _number


def check_returns(sessions, net, cash):
    """Compare peak loss and per-period Sharpe to QuantStats.

    net and cash are dated simple returns in one currency. The peak starts
    at initial wealth. Subtract the matching cash return only for Sharpe.
    No annualization, multiple-testing correction or statistical inference.
    """
    days = [_day(day) for day in sessions]
    if len(days) < 2 or days != sorted(set(days)):
        raise ValueError("need distinct increasing sessions")
    if any(not isinstance(m, dict) or list(m) != days for m in (net, cash)):
        raise ValueError("complete common calendar required")
    returns = [_number(net[d]) for d in days]
    rates = [_number(cash[d]) for d in days]
    if min(returns + rates) <= -1:
        raise ValueError("need positive wealth")
    excess = [_number(r - c) for r, c in zip(returns, rates)]
    wealth = peak = 1.
    loss = 0.
    for r in returns:
        wealth = _number(wealth * (1 + r))
        if wealth <= 0:
            raise ValueError("wealth underflow")
        peak = max(peak, wealth)
        loss = max(loss, 1 - wealth / peak)
    sd = stdev(excess)
    ratio = _number(fmean(excess) / sd) if sd else None

    import pandas as pd
    from quantstats import stats

    # Avoid implicit price/return detection. Supply an explicit price path
    # including the initial mark. Sharpe is invariant to positive scaling.
    index = pd.to_datetime(days)
    moves = pd.Series(returns, index=index)
    initial = pd.Series([1.], index=[index[0] - pd.Timedelta(days=1)])
    prices = pd.concat([initial, 1 + moves]).cumprod()
    checked_loss = -_number(stats.max_drawdown(prices))
    checked_ratio = None
    if sd:
        scaled = pd.Series(excess, index=index) / max(1., max(excess))
        checked_ratio = _number(stats.sharpe(scaled, rf=0., annualize=False, smart=False))
    for name, a, b in (("max_drawdown", loss, checked_loss), ("sharpe", ratio, checked_ratio)):
        if a is not None and not math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-12):
            raise ValueError(name + " disagreement with QuantStats")
    return dict(n=len(days), max_drawdown=loss, sharpe=ratio,
                quantstats=dict(max_drawdown=checked_loss, sharpe=checked_ratio))
