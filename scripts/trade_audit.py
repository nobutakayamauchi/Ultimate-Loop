"""Audit realized closes in a complete, initially flat fill journal."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
import re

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


def audit_best(fills, *, tolerance=1e-6, fee_rate=None, quantity_digits=None,
               closing_gross=None):
    """Find all top positive closing fills by average-cost P&L after direct fees.

    Supply fills in execution order, including all entries and final liquidation.
    Check every leg, so a bad opening or inflated loser cannot hide behind ranking.
    Use ISO session dates throughout or timestamps with explicit offsets throughout.
    Fix the currency tolerance and optionally a proportional fee rate before running.
    Carry, dividends, taxes and intraday paths within a bar are outside this check.
    Missing independent evidence stays UNKNOWN. For rounded journals only,
    supply the original significant digits and a separate end-of-book gross
    exposure. Neither changes the executed quantities or gain calculation.
    """
    tolerance = _number(tolerance)
    if tolerance < 0:
        raise ValueError("negative tolerance")
    if fee_rate is not None and _number(fee_rate) < 0:
        raise ValueError("negative fee rate")
    if (quantity_digits is None) != (closing_gross is None):
        raise ValueError("need both quantity precision and closing gross exposure")
    if quantity_digits is not None:
        if type(quantity_digits) is not int or not 1 <= quantity_digits <= 17:
            raise ValueError("invalid significant digits")
        if _number(closing_gross) < 0:
            raise ValueError("invalid gross exposure")
    seen, positions, gains = set(), {}, {}
    rounding, marks = {}, {}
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

        # Exact decimal quantities keep a flat book flat after 0.1 + 0.2 - 0.3.
        # Never use a currency tolerance to discard a genuine open position.
        qty = Fraction(str(f.qty))
        if quantity_digits is not None:
            exp = Decimal(str(f.qty)).adjusted() + 1 - quantity_digits
            quantum = Fraction(10) ** exp
            if qty % quantum:
                raise ValueError("quantity inconsistent with declared precision")
            rounding[f.ticker] = rounding.get(f.ticker, 0) + quantum / 2
            marks[f.ticker] = price
        # Signed unit cost allocates the fee pro rata across both sides of a flip.
        unit = Fraction(str(price)) + Fraction(str(fee)) / qty
        held, basis = positions.get(f.ticker, (0, 0))
        after = held + qty
        gain = 0.
        if not held or (qty > 0) == (held > 0):
            basis = (held * basis + qty * unit) / after
        else:
            closed = min(abs(held), abs(qty)) * (1 if held > 0 else -1)
            gain = _number(closed * (unit - basis))
            if gain > tolerance:
                gains[f.id] = gain
            if f.reported is None:
                missing.append(f.id + ": realized gain")
            if (after > 0) != (held > 0):
                basis = unit
        if f.reported is not None and abs(_number(f.reported) - gain) > tolerance:
            issues.append(f.id + ": gain mismatch")
        positions[f.ticker] = after, basis

    residual = {k: q for k, (q, _) in positions.items() if q}
    rounding_only = (quantity_digits is not None and closing_gross == 0
                     and all(abs(q) <= rounding[k] for k, q in residual.items())
                     and sum(abs(q) * marks[k] for k, q in residual.items()) <= tolerance)
    if closing_gross or (residual and not rounding_only):
        missing.append("unliquidated inventory")
    pnl = max(gains.values(), default=None)
    if pnl is None:
        missing.append("no positive close")
    best = [key for key, gain in gains.items() if pnl - gain <= tolerance]
    status = "REJECTED" if issues else "UNKNOWN" if missing else "RETAINED"
    result = dict(status=status, best=best, pnl=pnl, issues=issues, missing=missing)
    if quantity_digits is not None:
        result["residual_qty"] = {k: float(q) for k, q in residual.items()}
    return result
