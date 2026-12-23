"""Read already-frozen, single-instrument day bars without a data service."""

from math import isfinite

from .falsify import _day


def bars(sessions, rows, *, kind):
    """Normalize unadjusted OHLC fields on a separately specified calendar."""
    from openbb_core.provider.standard_models.equity_historical import EquityHistoricalData
    from openbb_core.provider.standard_models.etf_historical import EtfHistoricalData

    models = {"etf": EtfHistoricalData, "equity": EquityHistoricalData}
    if kind not in models:
        raise ValueError("expected equity or etf")
    days = [_day(d) for d in sessions]
    if not days or sorted(set(days)) != days:
        raise ValueError("need distinct increasing sessions")
    out = {}
    for d, row in zip(days, rows, strict=True):
        if row.get("date") != d:
            raise ValueError("bar date differs from calendar")
        fields = {k: row.get(k) for k in ("open", "high", "low", "close")}
        if any(isinstance(v, bool) for v in fields.values()):
            raise ValueError("invalid price")
        bar = models[kind](date=d, volume=None, **fields)
        values = bar.open, bar.high, bar.low, bar.close
        if (not all(isfinite(v) for v in values) or bar.low <= 0
                or min(values) != bar.low or max(values) != bar.high):
            raise ValueError("invalid OHLC range at " + d)
        out[d] = values
    return out
