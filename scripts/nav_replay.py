"""Optional VectorBT cross-check of one strategy's reported close values."""

from .falsify import _day, _number, _row


def replay_nav(sessions, opens, closes, decisions, reported, *, cash, fee_rate, tolerance=1e-6):
    """Check ordered session maps. Price rows must cover the same assets.

    Signed share changes decided at close fill at next open, sells first.
    Use {} on idle days. Start flat, share cash only within this call and
    mark any remaining holdings to the last close. No external cash flows,
    dividends, splits or slippage. Compare in absolute currency units.
    """
    days = [_day(d) for d in sessions]
    if len(days) < 2 or days != sorted(set(days)):
        raise ValueError("need increasing sessions")
    if not all(isinstance(m, dict) and list(m) == days
               for m in (opens, closes, decisions, reported)):
        raise ValueError("expected matching ordered session maps")
    cash, fee_rate, tolerance = map(_number, (cash, fee_rate, tolerance))
    if cash <= 0 or not 0 <= fee_rate < 1 or tolerance < 0:
        raise ValueError("invalid cash, fee or tolerance")
    assets = _row(opens[days[0]]).keys()

    def prices(table):
        rows = [_row(row) for row in table.values()]
        if not assets or any(r.keys() != assets or min(r.values()) <= 0 for r in rows):
            raise ValueError("need positive prices for every asset")
        return [[r[k] for k in assets] for r in rows]

    entry, marks = prices(opens), prices(closes)
    orders = [_row(row) for row in decisions.values()]
    if any(r.keys() - assets for r in orders) or any(orders[-1].values()):
        raise ValueError("unknown asset or missing next open")
    expected = [_number(x) for x in reported.values()]

    import numpy as np
    import vectorbt as vbt
    from vectorbt.portfolio.enums import RejectedOrderError

    size = np.array([[r.get(k, 0.) for k in assets] for r in [{}] + orders[:-1]])
    # Zero can be treated as a sell on a flat position. NaN skips the order.
    requested = np.where(size == 0., np.nan, size)
    try:
        pf = vbt.Portfolio.from_orders(
            np.array(marks), size=requested, size_type="amount", price=np.array(entry),
            direction="longonly", init_cash=cash, group_by=True, cash_sharing=True,
            call_seq=np.argsort(size, axis=1, kind="stable"),
            fees=fee_rate, fixed_fees=0., slippage=0.,
            allow_partial=False, raise_reject=True)
    except RejectedOrderError as exc:
        raise ValueError("unfillable order") from exc
    if not np.array_equal(pf.asset_flow().to_numpy(), size):
        raise ValueError("incomplete fills")
    nav = dict(zip(days, map(_number, pf.value().to_numpy().ravel()), strict=True))
    differences = {d: _number(nav[d] - x) for d, x in zip(days, expected)
                   if abs(nav[d] - x) > tolerance}
    return dict(nav=nav, differences=differences)
