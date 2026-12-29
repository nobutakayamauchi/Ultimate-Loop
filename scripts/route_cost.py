"""Offline estimates per frozen workload. No dispatch, reservation or authority."""
from datetime import date
from hashlib import sha256
import json
import re


def _number(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("expected a nonnegative integer or None")


def _identity(adapter, basis):
    if (type(adapter) is not str or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}", adapter)
            or adapter.upper() in {"UNKNOWN", "NONE", "NULL", "UNVERIFIED"}
            or type(basis) is not str or not re.fullmatch("[a-f0-9]{64}", basis)):
        raise ValueError("invalid adapter or workload reference")


def assess(*, adapter, basis, units, cost_microusd, budget_microusd, permitted,
           equivalent, fresh, quota_ok):
    """Screen one trusted estimate. None represents an unobserved condition."""
    _identity(adapter, basis)
    for value in (units, cost_microusd, budget_microusd):
        _number(value)
    checks = (permitted, equivalent, fresh, quota_ok)
    if any(value is not None and type(value) is not bool for value in checks):
        raise ValueError("expected a boolean or None")
    known_price = cost_microusd is not None and budget_microusd is not None
    if False in checks or (known_price and cost_microusd > budget_microusd):
        state = "BLOCKED"
    elif None in checks or not known_price or units is None:
        state = "UNKNOWN"
    else:
        state = "FIT"
    return dict(adapter=adapter, basis=basis, state=state, units=units, cost_microusd=cost_microusd)


# Public schedule checked 2026-12-28. Only the read operations in cases/route-cost.md.
# (daily units per call, micro-USD per successful unit before discounts)
_MCP = {
    "gmail": {"search_threads": (10, 500), "list_drafts": (10, 200), "get_thread": (1, 500),
              "get_message": (1, 200), "list_labels": (1, 100)},
    "calendar": {"list_events": (1, 250)},
    "drive": {"get_file_metadata": (1, 100), "search_files": (1, 250),
              "read_file_content": (1, 500)},
}


def _meter(day, tier, product, calls, used):
    _number(used)
    if (type(day) is not str or date.fromisoformat(day).isoformat() != day
            or type(tier) is not str or type(product) is not str
            or type(calls) is not dict or not calls or any(
                type(k) is not str or type(n) is not int or n <= 0 for k, n in calls.items())):
        raise ValueError("invalid Workspace usage projection")
    prices = _MCP.get(product, {})
    if day < "2027-04-01" or tier not in ("standard", "scaled") or not calls.keys() <= prices.keys():
        return dict(units=None, cost_microusd=None, quota_ok=None)
    units = sum(n * prices[k][0] for k, n in calls.items())
    if tier == "standard":
        fits = units <= 5000 and (None if used is None else used + units <= 5000)
        return dict(units=units, cost_microusd=0, quota_ok=fits)
    gross = sum(n * prices[k][0] * prices[k][1] for k, n in calls.items())
    return dict(units=units, cost_microusd=gross, quota_ok=True)


def workspace_mcp(*, adapter, basis, day, tier, product, calls, used, budget_microusd,
                  permitted, equivalent, fresh):
    """Forecast one product/project/Pacific day, assuming every planned call succeeds.

    Only the default Standard daily limit or Scaled list prices are modeled.
    The observer must check rate limits, scopes and data handling separately.
    """
    return assess(adapter=adapter, basis=basis, budget_microusd=budget_microusd,
                  permitted=permitted, equivalent=equivalent, fresh=fresh,
                  **_meter(day, tier, product, calls, used))


def _digest(row):
    return sha256(json.dumps(row, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _snapshot(row):
    if type(row) is not dict:
        raise ValueError("workload mismatch")
    frozen = row.copy()
    # Only the per-operation counts are nested. Keep their original key/value types.
    if type(frozen.get("calls")) is dict:
        frozen["calls"] = frozen["calls"].copy()
    return frozen


def compare(ledger, *, basis, budget_microusd, origin, base, candidate):
    """Register both inputs, reprice them and report incremental cost only for a fit pair.

    Each trusted observation has a separate adapter identifier and the same
    externally frozen basis. Supply a consistent pair at entry. Preserve the
    inputs privately to replay their digests.
    """
    _number(budget_microusd)
    # Use the caller's live rows only to detect drift, never to price a planned trial.
    original = {"base": base, "candidate": candidate}
    base, candidate = _snapshot(base), _snapshot(candidate)
    options = {"base": base, "candidate": candidate}
    for row in options.values():
        if row.get("basis") != basis:
            raise ValueError("workload mismatch")
        _identity(row.get("adapter"), basis)
    if (base.get("kind") == candidate.get("kind") == "workspace-mcp"
            and base.get("day") != candidate.get("day")):
        raise ValueError("quota day mismatch")
    if base["adapter"] == candidate["adapter"] or ledger.rows():
        raise ValueError("need distinct adapter versions and a fresh ledger")

    conditions = _digest([options, budget_microusd])
    for role, row in options.items():
        ledger.plan(role, row["adapter"], conditions, "all checks and remaining budget",
                    origin=origin, parent="base" if role == "candidate" else None)
    quotes = {}

    def evaluate(role):
        inputs = options[role].copy()
        kind = inputs.pop("kind")
        if kind == "workspace-mcp":
            meter = _meter(**{k: inputs.pop(k) for k in ("day", "tier", "product", "calls", "used")})
        elif kind == "estimate":
            meter = {}
        else:
            raise ValueError("unknown estimate type")
        quote = assess(**inputs, **meter, budget_microusd=budget_microusd)
        quotes[role] = quote
        checks = {k: inputs[k] for k in ("permitted", "equivalent", "fresh")}
        reason = dict(**quote, **checks, quota_ok=(meter or inputs)["quota_ok"], budget=budget_microusd)
        status = {"FIT": "RETAINED", "BLOCKED": "REJECTED", "UNKNOWN": "UNKNOWN"}[quote["state"]]
        return status, json.dumps(reason, sort_keys=True), _digest(options[role])

    for role in options:
        ledger.run(role, lambda: evaluate(role))
    if any(ledger.check(options).values()) or _digest([original, budget_microusd]) != conditions:
        raise ValueError("incomplete or changed comparison")
    delta = None
    if all(q["state"] == "FIT" for q in quotes.values()):
        delta = quotes["candidate"]["cost_microusd"] - quotes["base"]["cost_microusd"]
    return dict(origin=origin, delta_microusd=delta, **quotes)


# Observed work is separate from quote units (which may even be API operations).
_USAGE = ("input_tokens", "cached_tokens", "output_tokens", "cost_microusd", "review_seconds")
_ARMS = ("base", "candidate")


def usage_pin(plan):
    """The evaluator stores this separately from the observations and implementation."""
    from .skill_grade import SHA, SLUG, reference, require
    from .trials import ORIGINS

    require(type(plan) is dict and set(plan) == {
        "basis", "origin", "meter", "verifier", "checks", "budget_microusd", *_ARMS
    }, "invalid usage plan")
    require(plan["origin"] in ORIGINS and reference(plan["meter"])
            and SHA.fullmatch(plan["verifier"]), "missing comparison conditions")
    _number(plan["budget_microusd"])
    checks = plan["checks"]
    require(type(checks) is list and checks and all(SLUG.fullmatch(k) for k in checks)
            and len(set(checks)) == len(checks), "expected distinct checks")
    seen = set()
    for role in _ARMS:
        arm = plan[role]
        require(type(arm) is dict and set(arm) == {"adapter", "pin", "attempts"}
                and SHA.fullmatch(arm["pin"]), "expected pinned route")
        _identity(arm["adapter"], plan["basis"])
        attempts = arm["attempts"]
        require(type(attempts) is list and attempts, "missing attempt roster")
        for trial in attempts:
            require(reference(trial) and trial not in seen, "duplicate or invalid trial")
            seen.add(trial)
    a, b = (plan[k] for k in _ARMS)
    require(a["adapter"].lower() != b["adapter"].lower() and a["pin"] != b["pin"],
            "need distinct routes")
    return _digest(plan)


def _observation(row, plan, role, trial, refs):
    from .skill_grade import VERDICTS, findings, reference, require

    if row is None:
        return "UNKNOWN", "missing observation", {}
    require(type(row) is dict and set(row) == {
        "basis", "meter", "verifier", "origin", "trial", "pin", "reference", "checks", *_USAGE
    }, "invalid observation")
    ref = row["reference"]
    if (any(row[k] != plan[k] for k in ("basis", "meter", "verifier", "origin"))
            or row["trial"] != trial or str(ref).upper() in VERDICTS
            or row["pin"] != plan[role]["pin"] or not reference(ref) or ref in refs):
        return "CONFLICT", "conditions, route or evidence mismatch", {}
    refs.add(ref)
    for key in _USAGE:
        _number(row[key])
    if (None not in (row["cached_tokens"], row["input_tokens"])
            and row["cached_tokens"] > row["input_tokens"]):
        raise ValueError("cache exceeds input")
    require(type(row["checks"]) is dict, "expected check results")
    pending = findings(dict.fromkeys(plan["checks"]), row["checks"])
    unknown = "UNKNOWN" in pending.values() or any(row[k] is None for k in _USAGE)
    state = "UNKNOWN" if unknown else "REJECTED" if pending else "RETAINED"
    return state, json.dumps(dict(pending=pending, reference=ref), sort_keys=True), pending


def compare_usage(ledger, *, plan, expected_pin, records):
    """Reconcile a frozen roster against trusted observations. No live calls or approvals.

    Each trial is a full evaluation round. Include all parallel work in its meter.
    A retry has a new ID. A comparison is inconclusive if either side is incomplete.
    """
    from copy import deepcopy

    original = plan, records
    plan, records = deepcopy(original)
    if usage_pin(plan) != expected_pin or ledger.rows() or type(records) is not dict:
        raise ValueError("changed plan, reused ledger or invalid measurements")
    ids = [t for role in _ARMS for t in plan[role]["attempts"]]
    if records.keys() - set(ids):
        raise ValueError("unexpected attempts")
    for role in _ARMS:
        arm = plan[role]
        parent = None
        for trial in arm["attempts"]:
            ledger.plan(trial, arm["adapter"], expected_pin, "all pinned checks and total usage",
                        origin=plan["origin"], parent=parent)
            parent = trial

    totals, gaps, refs, states = {}, {}, set(), {}
    for role in _ARMS:
        rounds = plan[role]["attempts"]
        for trial in rounds:
            row = records.get(trial)

            def evaluate():
                status, reason, gaps[trial] = _observation(row, plan, role, trial, refs)
                states[trial] = status
                return status, reason, _digest(row)

            ledger.run(trial, evaluate)
        if all(states[t] in ("RETAINED", "REJECTED") for t in rounds):
            sums = {k: sum(records[t][k] for t in rounds) for k in _USAGE}
            sums["tokens"] = sums["input_tokens"] + sums["output_tokens"]
            totals[role] = sums

    if any(ledger.check(ids).values()) or _digest(original) != _digest([plan, records]):
        raise ValueError("incomplete or changed comparison")

    def report(state, reason):
        return dict(state=state, reason=reason, origin=plan["origin"], authority="NONE",
                    plan=expected_pin, totals=totals, pending=gaps)

    a, b = (plan[k]["attempts"] for k in _ARMS)
    if "CONFLICT" in states.values():
        return report("CONFLICT", "mismatched observation")
    if states[b[-1]] == "REJECTED":
        return report("REJECTED", "failed final checks")
    if len(totals) != 2 or plan["budget_microusd"] is None or gaps[a[-1]]:
        return report("UNKNOWN", "incomplete pair, baseline or budget")
    old, new = (totals[k] for k in _ARMS)
    if new["cost_microusd"] > plan["budget_microusd"]:
        return report("REJECTED", "over budget")
    if gaps[b[0]].keys() - gaps[a[0]].keys():
        return report("REJECTED", "new first-pass failure")
    for key in ("tokens", "cost_microusd", "review_seconds"):
        if new[key] > old[key]:
            return report("REJECTED", "increased " + key)
    if all(new[k] == old[k] for k in ("tokens", "cost_microusd")):
        return report("REJECTED", "no saving")
    return report("RETAINED", "lower usage with checks preserved")
