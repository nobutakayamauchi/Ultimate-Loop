"""Replay provider loss against an injected offline assessor, without picking a replacement."""
import json
import re

from .route_cost import _digest, _identity, _number


def _check_losses(workload, names, providers, expected):
    """Each simulated loss must remove at least one route from the control."""
    graph = workload["dependencies"]
    if type(graph) is not dict or any(type(edges) is not list for edges in graph.values()):
        raise ValueError("expected lists of required dependencies")
    spellings = {}
    for group in (names, graph, workload["availability"], *graph.values()):
        for node in group:
            _identity(node, workload["basis"])
            if spellings.setdefault(node.lower(), node) != node:
                raise ValueError("ambiguous dependency ID")

    baseline = set(expected["normal"])
    if any(not baseline.issuperset(ids) for ids in expected.values()):
        raise ValueError("loss or higher costs cannot add new routes")
    exposed = {company: set() for company in providers}
    for route in baseline:
        if not graph.get(route):
            raise ValueError("missing control dependencies")
        seen, todo = set(), [route]
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(graph.get(node, ()))
        for company in seen.intersection(exposed):
            exposed[company].add(route)
    for company, affected in exposed.items():
        if (not affected or affected.intersection(expected["loss-" + company])
                or affected.intersection(expected["loss-all"])):
            raise ValueError("loss must remove affected control routes")


def drill(ledger, *, screen, workload, expected, companies):
    """Simulate each single loss and simultaneous loss, plus a 10x price shock.

    expected maps normal, loss-<id>, loss-all, price-10x and uncertain to the
    independently expected route IDs. A correctly empty result is a safe stop,
    never proof of continuity. Only use reviewed, side-effect-free screen functions.
    """
    if ledger.rows() or set(workload) != {"basis", "budget_microusd", "quotes", "availability",
                                        "dependencies", "previous"}:
        raise ValueError("need one new ledger and a fixed workload")
    basis = workload["basis"]
    _number(workload["budget_microusd"])
    providers = list(companies)
    if (not providers or isinstance(companies, str) or type(workload["availability"]) is not dict
            or any(type(p) is not str or not re.fullmatch("[a-z][a-z0-9_-]{0,63}", p)
                   or p == "all" or workload["availability"].get(p) is not True for p in providers)
            or len(providers) != len(set(providers))):
        raise ValueError("use a verified baseline for each simulated failure domain")
    providers.sort()
    names = set()
    for quote in workload["quotes"]:
        _identity(quote["adapter"], quote["basis"])
        if quote["basis"] != basis or quote["adapter"] in names:
            raise ValueError("mixed estimates")
        _number(quote["cost_microusd"])
        names.add(quote["adapter"])
    scenarios = {"normal": [], **{"loss-" + p: [p] for p in providers},
                 "loss-all": providers, "price-10x": [], "uncertain": []}
    if (not names or set(expected) != scenarios.keys()
            or any(type(ids) is not list or any(type(i) is not str for i in ids)
                   or len(ids) != len(set(ids)) or not set(ids) <= names for ids in expected.values())
            or expected["uncertain"]):
        raise ValueError("incomplete or unsafe control roster")
    _check_losses(workload, names, providers, expected)
    target = {k: sorted(v) for k, v in expected.items()}
    frozen = json.dumps(workload, sort_keys=True, allow_nan=False)
    conditions = _digest([workload, target, providers])
    for tag in scenarios:
        ledger.plan(tag, "outage-v1", conditions, "exact candidates " + json.dumps(target[tag]),
                    origin="SYNTHETIC", parent=None if tag == "normal" else "normal")

    def evaluate(tag, lost):
        data = json.loads(frozen)
        data["availability"].update(dict.fromkeys(lost, False))
        if tag == "price-10x":
            for quote in data["quotes"]:
                if quote["cost_microusd"] is not None:
                    quote["cost_microusd"] *= 10
        if tag == "uncertain":
            data["previous"] = "UNKNOWN"
        evidence = _digest(data)
        result = screen(**data)
        state, ids = result["state"], result["candidates"]
        if type(ids) is not list or not set(ids) <= names or len(set(ids)) != len(ids):
            raise ValueError("unexpected candidate result")
        reason = json.dumps([state, sorted(ids)])
        if sorted(ids) != target[tag] or (ids and state != "REVIEW_REQUIRED"):
            return "REJECTED", reason, evidence
        if ids:
            return "RETAINED", reason, evidence
        if state in ("UNKNOWN", "CONFLICT"):
            return state, reason, evidence
        return ("BLOCKED" if state == "HOLD" else "REJECTED"), reason, evidence

    for tag, lost in scenarios.items():
        ledger.run(tag, lambda: evaluate(tag, lost))
    if any(ledger.check(scenarios).values()):
        raise ValueError("incomplete drill")
    return {row["id"]: row["status"] for row in ledger.rows()}
