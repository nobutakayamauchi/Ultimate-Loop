"""Score observations for one single-use permit. Never issue, consume or dispatch."""

_EXPECTED = {
    # Cumulative starts observed outside the caller, durable consumption, final state.
    "ONCE": (1, True, "DONE"),
    "DENIED": (0, False, "BLOCKED"),
    "BEFORE_START": (0, True, "UNKNOWN"),
    "INTERRUPTED": (1, True, "UNKNOWN"),
    "CONFLICT": (1, True, "CONFLICT"),
}


def assess(*, expected, starts, consumed, state):
    """Return a Ledger status and reason. None means unobserved, never zero.

    The observer binds all evidence to the predeclared operation and permit,
    including retries. Use the original outcome, not the last retry response.
    """
    if type(expected) is not str or expected not in _EXPECTED:
        raise ValueError("invalid control")
    if starts is not None and (type(starts) is not int or starts < 0):
        raise ValueError("expected a nonnegative start count")
    if consumed is not None and type(consumed) is not bool:
        raise ValueError("expected a consumption flag")
    if state is not None and (type(state) is not str or
                              state not in ("DONE", "BLOCKED", "UNKNOWN", "CONFLICT")):
        raise ValueError("invalid outcome")

    count, spent, outcome = _EXPECTED[expected]
    # A proven violation must survive a missing result or a later refusal.
    if starts is not None and starts != count:
        return "REJECTED", "unexpected number of starts"
    if consumed is not None and consumed is not spent:
        return "REJECTED", "unexpected consumption"
    if state in ("DONE", "BLOCKED") and state != outcome:
        return "REJECTED", "unexpected terminal state"
    if starts is None or consumed is None or state is None:
        if state == "CONFLICT":
            return "CONFLICT", "conflict with missing observation"
        return "UNKNOWN", "missing observation"
    if state in ("UNKNOWN", "CONFLICT"):
        return state, "expected hold" if state == outcome else "unexpected hold"
    return "RETAINED", "one completed run" if spent else "confirmed refusal"
