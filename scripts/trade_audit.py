"""Audit realized closes in a complete, initially flat fill journal."""
from dataclasses import dataclass
from datetime import datetime
import re
import math

if __package__:
    from .falsify import _day, _number
    from .trials import required
else:
    from falsify import _day, _number
    from trials import required


@dataclass(frozen=True)
class Fill:
    id: str
    ticker: str
    signal: str | None
    date: str
    qty: float                 # signed, buy positive
    price: float               # per unit in a common currency
    fee: float                 # total direct fee on this fill
    reported: float | None = None  # reported realized gain on the closing part
    quote: float | None = None     # independent expected fill price, before fees


def _time(value, intraday):
    if not intraday:
        return _day(value)
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:[0-5]\d)", value):
        raise ValueError("expected timestamp with offset and at most microsecond precision")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def audit_best(fills, *, tolerance=1e-6, fee_rate=None):
    """Find all top positive closing fills by average-cost P&L after direct fees.

    Supply fills in execution order, including all entries and final liquidation.
    Check every leg, so a bad opening or inflated loser cannot hide behind ranking.
    Use ISO session dates throughout or timestamps with explicit offsets throughout.
    Fix the currency tolerance and optionally a proportional fee rate before running.
    Carry, dividends, taxes and intraday paths within a bar are outside this check.
    Missing independent evidence stays UNKNOWN.
    """
    tolerance = _number(tolerance)
    if tolerance < 0:
        raise ValueError("negative tolerance")
    if fee_rate is not None and _number(fee_rate) < 0:
        raise ValueError("negative fee rate")
    seen, positions, gains = set(), {}, {}
    issues, missing = [], []
    previous = None
    for f in fills:
        required(f.id, f.ticker)
        qty, price, fee = map(_number, (f.qty, f.price, f.fee))
        if f.id in seen or not qty or price <= 0 or fee < 0:
            raise ValueError("duplicate ID or invalid fill")
        seen.add(f.id)
        if previous is None:
            intraday = isinstance(f.date, str) and "T" in f.date
        stamp = _time(f.date, intraday)
        if previous is not None and stamp < previous:
            raise ValueError("fills out of order")
        previous = stamp
        if f.signal is None:
            missing.append(f.id + ": signal")
        elif _time(f.signal, intraday) >= stamp:
            issues.append(f.id + ": signal must precede fill")
        if fee_rate is not None and abs(fee - _number(abs(qty) * price * fee_rate)) > tolerance:
            issues.append(f.id + ": fee mismatch")
        if f.quote is None:
            missing.append(f.id + ": quote")
        elif _number(f.quote) <= 0 or abs(f.quote - price) * abs(qty) > tolerance:
            issues.append(f.id + ": quote mismatch")

        # Signed unit cost allocates the fee pro rata across both sides of a flip.
        unit = _number(price + fee / qty)
        held, basis, _ = positions.get(f.ticker, (0., 0., 0.))
        after = _number(held + qty)
        gain = 0.
        if not held or (qty > 0) == (held > 0):
            basis = _number((held * basis + qty * unit) / after)
        else:
            closed = math.copysign(min(abs(held), abs(qty)), held)
            gain = _number(closed * (unit - basis))
            if gain > tolerance:
                gains[f.id] = gain
            if f.reported is None:
                missing.append(f.id + ": realized gain")
            if (after > 0) != (held > 0):
                basis = unit
        if f.reported is not None and abs(_number(f.reported) - gain) > tolerance:
            issues.append(f.id + ": gain mismatch")
        positions[f.ticker] = after, basis, price

    if sum(abs(q) * max(abs(basis), price) for q, basis, price in positions.values()) > tolerance:
        missing.append("unliquidated inventory")
    pnl = max(gains.values(), default=None)
    if pnl is None:
        missing.append("no positive close")
    best = [key for key, gain in gains.items() if pnl - gain <= tolerance]
    status = "REJECTED" if issues else "UNKNOWN" if missing else "RETAINED"
    return dict(status=status, best=best, pnl=pnl, issues=issues, missing=missing)
