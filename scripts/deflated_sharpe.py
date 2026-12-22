"""Retrospective screen for a frozen family of comparable excess returns.

Bailey & López de Prado (2014), The Deflated Sharpe Ratio, eq. (2).
https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf
"""
import math
from statistics import NormalDist, fmean, stdev

if __package__:
    from .falsify import _day, _number
    from .trials import required
else:
    from falsify import _day, _number
    from trials import required


def _moments(series):
    values = [_number(x) for x in series.values()]
    mean, sd = fmean(values), stdev(values)
    if not sd:
        raise ValueError("constant excess returns")
    # Sample SD for Sharpe. Standardized central moments use divisor T.
    scale = sd * math.sqrt((len(values) - 1) / len(values))
    z = [(x - mean) / scale for x in values]
    return dict(sharpe=mean / sd, skew=fmean(x**3 for x in z),
                kurtosis=fmean(x**4 for x in z))


def deflated_sharpe(ids, excess, *, independent_trials):
    """Map every trial ID to its per-period statistics and DSR in [0, 1].

    Supply complete, increasing ISO date -> net excess return maps by ID,
    including rejected trials. Check gaps, costs and the common cash series
    upstream. N is an explicit independence assumption. N=1 is PSR vs zero.
    N above the roster stresses a wider search at the same estimated spread.
    The maximum approximation is less accurate for small N. No adjustment
    for serial dependence, no promotion decision and no Holm input here.
    """
    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError("expected a frozen trial roster")
    required(*ids)
    if len(set(ids)) != len(ids) or not isinstance(excess, dict) or excess.keys() != set(ids):
        raise ValueError("duplicate trial or incomplete family")
    n = independent_trials
    if type(n) is not int or n < 1:
        raise ValueError("specify a positive independent trial count")

    rows, calendar = {}, None
    for key in ids:
        series = excess[key]
        if not isinstance(series, dict) or len(series) < 4:
            raise ValueError("need at least four dated returns per trial")
        if calendar is None:
            calendar = [_day(d) for d in series]
            if calendar != sorted(calendar):
                raise ValueError("expected increasing YYYY-MM-DD dates")
        if list(series) != calendar:
            raise ValueError("mismatched trading calendars")
        rows[key] = _moments(series)

    normal = NormalDist()
    benchmark = 0.0
    if n > 1:
        if len(rows) < 2:
            raise ValueError("need multiple Sharpe estimates for DSR")
        spread = stdev(r["sharpe"] for r in rows.values())
        if spread == 0:
            raise ValueError("no cross-trial Sharpe dispersion")
        gamma = 0.5772156649015329
        # Lower-tail symmetry avoids subtracting a small probability from 1.
        benchmark = -spread * ((1 - gamma) * normal.inv_cdf(1 / n)
                               + gamma * normal.inv_cdf(math.exp(-1) / n))

    for row in rows.values():
        sr = row["sharpe"]
        variance = 1 - row["skew"] * sr + (row["kurtosis"] - 1) * sr**2 / 4
        if variance <= 0 or not math.isfinite(variance):
            raise ValueError("invalid Sharpe variance")
        score = (sr - benchmark) * math.sqrt((len(calendar) - 1) / variance)
        row.update(n=len(calendar), family_size=len(ids), independent_trials=n,
                   extrapolated=n > len(ids), benchmark=benchmark, dsr=normal.cdf(_number(score)))
    return rows
