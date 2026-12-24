"""Paired block scenarios for path-dependent maximum drawdown. Optional NumPy."""
import numpy as np

from .falsify import _day, _number
from .trials import required


def _loss(log_returns):
    # Track distance below the running log peak, including initial wealth.
    gap = np.zeros(log_returns.shape[:-1])
    worst = np.zeros_like(gap)
    for move in np.moveaxis(log_returns, -1, 0):
        gap = np.minimum(gap + move, 0.)
        worst = np.minimum(worst, gap)
    return -np.expm1(worst)


def _indices(n, length, count, stationary, starts, resets):
    if not stationary:
        blocks = (n + length - 1) // length
        head = starts.integers(n, size=(count, blocks))
        return ((head[:, :, None] + np.arange(length)).reshape(count, -1)[:, :n] % n)
    # Repeat a uniformly chosen start until a geometric restart, wrapping at n.
    idx = starts.integers(n, size=(count, n))
    restart = resets.random((count, n - 1)) < 1 / length
    for t in range(1, n):
        idx[:, t] = np.where(restart[:, t-1], idx[:, t], (idx[:, t-1] + 1) % n)
    return idx


def drawdown_episode(sessions, nav, *, initial):
    """Measure the first deepest decline on dated wealth levels.

    A None peak with a loss denotes initial wealth. A missing recovery after
    a loss is right-censored at the last session. Durations exclude the peak.
    """
    days = [_day(d) for d in sessions]
    if not days or days != sorted(set(days)) or not isinstance(nav, dict) or list(nav) != days:
        raise ValueError("complete increasing calendar required")
    values = [_number(initial)] + [_number(nav[d]) for d in days]
    if min(values) <= 0:
        raise ValueError("need positive wealth")
    peak = high = trough = 0
    loss = 0.
    for i, value in enumerate(values):
        if value >= values[high]:
            high = i
        gap = 1 - value / values[high]
        if gap > loss:
            peak, trough, loss = high, i, gap
    if not loss:
        return dict(loss=0., peak=None, trough=None, recovery=None,
                    observed_sessions=0, censored=False)
    recovery = next((i for i in range(trough + 1, len(values))
                     if values[i] >= values[peak]), None)
    return dict(loss=loss, peak=days[peak - 1] if peak else None, trough=days[trough - 1],
                recovery=days[recovery - 1] if recovery is not None else None,
                observed_sessions=(len(days) if recovery is None else recovery) - peak,
                censored=recovery is None)


def paired_drawdown(sessions, benchmark, candidates, *, length, draws, seed, stationary,
                    fixed_edges=False):
    """Compare dated simple net returns. Positive delta means a smaller loss.

    All columns share the same sampled dates. Length is fixed for circular
    blocks or the expected length for stationary blocks. Returned fractions
    and quantiles describe resampled paths, not p-values or confidence bounds.
    fixed_edges keeps the first and last return once, outside the sampling
    pool, e.g. to preserve opening and liquidation costs on their own days.
    """
    days = [_day(d) for d in sessions]
    n = len(days)
    if n < 2 or days != sorted(set(days)):
        raise ValueError("need distinct increasing sessions")
    if not isinstance(candidates, dict) or not candidates:
        raise ValueError("missing candidates")
    required(*candidates)
    series = [benchmark, *candidates.values()]
    if any(not isinstance(row, dict) or list(row) != days for row in series):
        raise ValueError("complete common calendar required")
    if type(fixed_edges) is not bool:
        raise ValueError("expected boolean fixed_edges")
    pool = n - 2 if fixed_edges else n
    if type(length) is not int or not 1 <= length <= pool // 2:
        raise ValueError("need at least two nominal blocks")
    if (type(draws) is not int or draws < 1 or type(seed) is not int or seed < 0
            or type(stationary) is not bool):
        raise ValueError("invalid resampling settings")
    r = np.array([[_number(row[d]) for d in days] for row in series])
    if np.any(r <= -1):
        raise ValueError("need positive wealth")
    moves = np.log1p(r)
    losses = _loss(moves)
    starts, resets = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(2)]
    delta = np.empty((draws, len(candidates)))
    batch = max(1, min(2048, 2_000_000 // (len(series) * n)))
    for first in range(0, draws, batch):
        part = delta[first:first+batch]
        dates = _indices(pool, length, len(part), stationary, starts, resets)
        if fixed_edges:
            dates = np.column_stack((np.zeros(len(part), dtype=int), dates + 1,
                                     np.full(len(part), n - 1)))
        sample = _loss(moves[:, dates])
        part[:] = (sample[0] - sample[1:]).T
    q = np.quantile(delta, [.025, .05, .5, .95, .975], axis=0)
    # Avoid calling numerical near-ties an improvement.
    tol = 1e-12
    return {
        name: dict(benchmark=float(losses[0]), candidate=float(losses[j+1]),
                   delta=float(losses[0] - losses[j+1]),
                   q025=float(q[0, j]), q05=float(q[1, j]), median=float(q[2, j]),
                   q95=float(q[3, j]), q975=float(q[4, j]),
                   improved=float(np.mean(delta[:, j] > tol)),
                   tied=float(np.mean(np.abs(delta[:, j]) <= tol)))
        for j, name in enumerate(candidates)
    }
