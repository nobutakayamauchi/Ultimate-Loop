"""Offline checks for modeled prices. No check certifies an execution."""
from dataclasses import dataclass

from .falsify import _day, _number
from .trade_audit import _time
from .trials import required


def _price(value):
    value = _number(value)
    if value <= 0:
        raise ValueError("nonpositive price")
    return value


def _tolerance(value):
    value = _number(value)
    if value < 0:
        raise ValueError("negative absolute tolerance")
    return value


@dataclass(frozen=True)
class PriceRevision:
    series: str
    observed_at: str
    released_at: str
    recorded_at: str
    price: float


def price_as_of(history, *, series, observed_at, decision_at):
    """Latest published version of one observation already recorded before a decision.

    The caller supplies a complete archive for one source per series. No carry,
    interpolation, or inference of release/receipt times from session dates.
    """
    required(series)
    target = _time(observed_at, True)
    cutoff = _time(decision_at, True)
    visible = {}
    for row in history:
        if row.series != series or _time(row.observed_at, True) != target:
            continue
        recorded = _time(row.recorded_at, True)
        if recorded >= cutoff:
            continue
        released = _time(row.released_at, True)
        if not target <= released <= recorded:
            raise ValueError("need observation <= publication <= recording")
        _price(row.price)
        if released in visible:
            raise ValueError("ambiguous publication for one observation")
        visible[released] = row
    # An older publication can arrive after a newer one.
    return visible[max(visible)] if visible else None


def daily_evidence(day, price, ohlc, *, tolerance=0.):
    """Use one symbol's unadjusted price_check.bars output keyed by session."""
    day, price, tol = _day(day), _price(price), _tolerance(tolerance)
    if day not in ohlc:
        return "MISSING_BAR"
    opening, high, low, close = map(_price, ohlc[day])
    if not low <= min(opening, close) <= max(opening, close) <= high:
        raise ValueError("invalid OHLC range")
    if price - high > tol or low - price > tol:
        return "OUTSIDE_RANGE"
    if abs(price - opening) <= tol:
        return "OPEN_PRICE_ONLY"
    return "RANGE_ONLY"


def fx_evidence(day, price, quotes, *, inverse, tolerance=0.):
    """Check a single FX pair against a dated fixing, in the fill's units.

    quotes maps observation day to (rate, publication day or None).
    Require an exact observation date. Explicitly handle any carry upstream.
    Publication dates alone do not resolve intraday availability.
    """
    day, price, tol = _day(day), _price(price), _tolerance(tolerance)
    if type(inverse) is not bool:
        raise ValueError("specify quote direction")
    if day not in quotes:
        return "MISSING_FIXING"
    rate, released = quotes[day]
    rate = _price(rate)
    if released is not None and _day(released) < day:
        raise ValueError("release precedes observation")
    expected = _price(1 / rate) if inverse else rate
    if abs(price - expected) > tol:
        return "PRICE_MISMATCH"
    if released is not None and released > day:
        return "MATCH_LATER_RELEASE"
    return "MATCH_TIMING_UNKNOWN"
