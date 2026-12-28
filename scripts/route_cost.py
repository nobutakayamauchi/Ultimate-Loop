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
