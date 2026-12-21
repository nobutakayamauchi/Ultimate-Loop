"""Optional NumPy helper for a retrospective screen of paired mean differences.

Each row is one common, ordered observation, each column one comparison.
The caller must align timestamps and handle gaps before taking differences.
"""
import numpy as np


def paired_blocks(differences, *, length, draws, seed):
    """One-sided circular block test of positive means, with a basic 95% CI.

    Fixed-length blocks wrap at the end. The final block is truncated to keep
    the original sample size. All comparisons use the same sampled indices.
    The maximum compares *unscaled* means, so only group comparable effects.
    The returned p-values are approximate. Dependence must be short relative
    to the sample and the series approximately stationary.
    """
    data = np.asarray(differences, dtype=float)
    if data.ndim != 2 or min(data.shape) == 0 or not np.isfinite(data).all():
        raise ValueError("expected a finite nonempty observation-by-comparison matrix")
    n, width = data.shape
    if type(length) is not int or not 1 <= length <= n // 2:
        raise ValueError("need at least two full blocks")
    if type(draws) is not int or draws < 1 or type(seed) is not int or seed < 0:
        raise ValueError("expected positive draw count and nonnegative seed")
    if (np.ptp(data, axis=0) == 0).any():
        raise ValueError("constant column: no variation for resampling")
    rng = np.random.default_rng(seed)
    mean = data.mean(axis=0)
    centered = data - mean
    prefix = np.vstack([np.zeros(width), centered, centered[:length]]).cumsum(axis=0)
    blocks, extra = divmod(n, length)
    sums = prefix[length:length+n] - prefix[:n]
    if (np.ptp(sums, axis=0) <= 1e-12 * np.ptp(data, axis=0)).any():
        raise ValueError("degenerate block sums: change the design")
    null = np.empty((draws, width))
    # Limit transient memory even with many columns.
    batch = max(1, min(2048, 2_000_000 // (width * blocks)))
    for first in range(0, draws, batch):
        chunk = null[first:first+batch]
        starts = rng.integers(0, n, (len(chunk), blocks + bool(extra)))
        chunk[:] = sums[starts[:, :blocks]].sum(axis=1)
        if extra:
            last = starts[:, -1]
            chunk += prefix[last + extra] - prefix[last]
        chunk /= n
    if not np.isfinite(null).all():
        raise ValueError("non-finite bootstrap outcome")
    # Count numerical ties in the upper tail despite summation order.
    tol = 16 * n * np.finfo(float).eps * np.abs(data).max(axis=0)
    tail = (1 + (null >= mean - tol).sum(axis=0)) / (draws + 1)
    best = (1 + ((null + tol).max(axis=1) >= mean.max()).sum()) / (draws + 1)
    low, high = np.quantile(null, [.025, .975], axis=0)
    return dict(mean=mean, p=tail, lo=mean-high, hi=mean-low, p_max=float(best))
