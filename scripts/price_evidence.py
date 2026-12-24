"""Offline checks for modeled prices. Neither helper certifies an execution."""
from .falsify import _day, _number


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
