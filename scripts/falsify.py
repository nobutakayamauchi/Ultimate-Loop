"""Optional replay checks for dated strategies. The caller owns the simulator and data."""
from dataclasses import asdict, dataclass
from datetime import date
import json
import math
from numbers import Real


@dataclass(frozen=True)
class Change:
    """Exactly one departure from baseline. periods counts visible sessions."""
    periods: int
    delay: int = 0
    costs: int = 1
    exclude: str | None = None
    parameter: str | None = None
    factor: float = 1.0


@dataclass(frozen=True)
class Replay:
    applied: Change
    sessions: tuple[str, ...]
    decisions: tuple[dict[str, float], ...]  # one row per session, {} on idle days
    score: float                             # higher is better, same units as floor
    contributions: dict[str, float]          # additive P&L by market, before common costs


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD session")
    return value


def _number(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError("finite number required")
    return float(value)


def _row(data):
    if not isinstance(data, dict) or any(not isinstance(k, str) or not k.strip() for k in data):
        raise ValueError("expected named observations")
    return {k: _number(v) for k, v in data.items()}


def _validate(run, change, sessions):
    if run.applied != change or run.sessions != sessions[:change.periods]:
        raise ValueError("condition or calendar mismatch")
    if len(run.decisions) != change.periods:
        raise ValueError("incomplete decision history")
    rows = tuple(_row(d) for d in run.decisions)
    pnl = _row(run.contributions)
    if change.exclude and (change.exclude in pnl or any(change.exclude in d for d in rows)):
        raise ValueError("excluded market still present")
    # Snapshot nested containers before the next call can mutate them.
    return Replay(change, run.sessions, rows, _number(run.score), pnl)


def _prefix(full, short):
    if not any(short.decisions) and not any(full.decisions[:len(short.sessions)]):
        return "UNKNOWN", "no decisions in prefix"
    for day, a, b in zip(short.sessions, full.decisions, short.decisions):
        if a.keys() != b.keys() or any(not math.isclose(a[k], b[k], abs_tol=1e-10,
                                                       rel_tol=1e-8) for k in a):
            return "REJECTED", f"decision changed at {day}"
    return "RETAINED", f"unchanged through {short.sessions[-1]}"


def _schedule(sessions, cuts, parameters):
    n = len(sessions)
    if (n < 2 or any(not isinstance(d, str) or not d.strip() for d in sessions)
            or tuple(sorted(set(sessions))) != sessions):
        raise ValueError("expected distinct increasing session labels")
    if not cuts or any(type(c) is not int or not 0 < c < n for c in cuts) or len(set(cuts)) != len(cuts):
        raise ValueError("choose distinct interior cuts")
    if (any(not isinstance(p, str) or not p.isidentifier() for p in parameters)
            or len(set(parameters)) != len(parameters)):
        raise ValueError("use distinct parameter names")
    yield "base", Change(n)
    for c in cuts:
        yield f"cut{c}", Change(c)
    yield "lag", Change(n, delay=1)
    yield "cost", Change(n, costs=2)
    yield "drop", None  # bind the winner only after observing baseline
    if not parameters:
        yield "parameters", None
    for p in parameters:
        for label, factor in (("low", 0.5), ("high", 1.5)):
            yield f"{p}-{label}", Change(n, parameter=p, factor=factor)


def challenge(ledger, replay, *, run_id, candidate, version, origin, sessions, cuts,
              parameters, floor, parent=None):
    """Plan first, then rerun even rejected cases. Returns the validated observations.

    replay(trial_id, change) must recompute from the requested inputs, save private
    evidence under that ID and return a Replay. Errors are recorded by Ledger.run.
    """
    if any(not isinstance(s, str) or not s.strip() for s in (version, run_id)):
        raise ValueError("specify run ID and frozen input and simulator version")
    if any(isinstance(seq, str) for seq in (sessions, cuts, parameters)):
        raise ValueError("expected a sequence of labels, cuts or parameters")
    sessions = tuple(sessions)
    floor = _number(floor)
    schedule = dict(_schedule(sessions, tuple(cuts), tuple(parameters)))
    ids = {tag: f"{run_id}-{tag}" for tag in schedule}
    for tag, change in schedule.items():
        rule = f"score > {floor}"
        if change and change.periods < len(sessions):
            rule = "unchanged decisions"
        spec = asdict(change) if change else tag
        conditions = json.dumps([version, spec], sort_keys=True, ensure_ascii=False)
        ledger.plan(ids[tag], candidate, conditions, rule, origin=origin,
                    parent=parent if tag == "base" else ids["base"])

    observed = {}

    def evaluate(tag, change):
        trial = ids[tag]
        if tag == "parameters":
            return "NOT_APPLICABLE", "no tunable parameter declared", ids["base"]
        if tag == "drop":
            pnl = observed["base"].contributions
            if not pnl:
                return "UNKNOWN", "market attribution unavailable", ids["base"]
            winner = min(pnl, key=lambda k: (-pnl[k], k))
            if len(pnl) == 1 or pnl[winner] <= 0:
                return "NOT_APPLICABLE", "single market or no positive contributor", ids["base"]
            change = Change(len(sessions), exclude=winner)
        result = _validate(replay(trial, change), change, sessions)
        observed[tag] = result
        if change.periods < len(sessions):
            return (*_prefix(observed["base"], result), trial)
        if change.exclude and not result.contributions:
            return "UNKNOWN", "missing attribution after exclusion", trial
        reason = f"score={result.score!r}, floor={floor!r}"
        if change.exclude:
            reason += f", excluded={change.exclude}"
        return ("RETAINED" if result.score > floor else "REJECTED", reason, trial)

    for tag, change in schedule.items():
        ledger.run(ids[tag], lambda: evaluate(tag, change))
    return observed
