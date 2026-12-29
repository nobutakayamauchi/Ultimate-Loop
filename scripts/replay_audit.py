"""Offline report comparisons and small UNIQUE decision tables for replay checks."""
from dataclasses import asdict, dataclass
import hashlib
import json
import math

from .price_evidence import _tolerance
from .trial_evidence import index_rows
from .trials import required


def _report(rows):
    table = index_rows(rows)
    for row in table.values():
        required(*row)
        for value in row.values():
            if value is None or type(value) in (str, int, bool):
                continue
            if type(value) is not float or not math.isfinite(value):
                raise ValueError("expected finite scalar report cells")
    return table


def report_diff(roster, expected, actual, *, tolerance=None):
    """Compare flat, ID-keyed rows to a separate baseline; never update it."""
    if not isinstance(roster, (tuple, list)) or not roster:
        raise ValueError("expected an independent list of report IDs")
    required(*roster)
    base, new = _report(expected), _report(actual)
    if len(set(roster)) != len(roster) or set(roster) != base.keys():
        raise ValueError("incomplete or duplicate baseline roster")
    fields = set(base[roster[0]]) - {"id"}
    if not fields or any(row.keys() - {"id"} != fields for row in base.values()):
        raise ValueError("expected a rectangular baseline with data columns")
    limits = {} if tolerance is None else tolerance
    if not isinstance(limits, dict) or not limits.keys() <= fields:
        raise ValueError("unknown tolerance column")
    for name, limit in limits.items():
        _tolerance(limit)
        if not all(type(row[name]) is float for row in base.values()):
            raise ValueError("tolerances apply only to floating-point columns")

    changes = []
    for key in sorted(base.keys() | new.keys()):
        if key not in base or key not in new:
            changes.append(dict(id=key, kind="added_row" if key in new else "missing_row"))
            continue
        left, right = base[key], new[key]
        for name in sorted(left.keys() | right.keys()):
            before, after = left.get(name), right.get(name)
            if name not in left:
                kind = "added_column"
            elif name not in right:
                kind = "missing_column"
            elif type(before) is not type(after):
                kind = "type"
            elif name in limits:
                if math.isclose(before, after, abs_tol=limits[name], rel_tol=0):
                    continue
                kind = "value"
            elif before != after:
                kind = "value"
            else:
                continue
            changes.append(dict(id=key, column=name, kind=kind, expected=before, actual=after))
    return changes


@dataclass(frozen=True)
class Rule:
    id: str
    when: tuple[bool | None, ...]  # None matches either known boolean.
    status: str
    reason: str


@dataclass(frozen=True)
class DecisionTable:
    version: str
    inputs: tuple[str, ...]
    rules: tuple[Rule, ...]

    def __post_init__(self):
        required(self.version)
        if not isinstance(self.inputs, tuple) or not self.inputs or not isinstance(
                self.rules, tuple) or not self.rules:
            raise ValueError("expected nonempty tuples of inputs and rules")
        required(*self.inputs)
        if len(set(self.inputs)) != len(self.inputs):
            raise ValueError("duplicate input")
        seen = set()
        for rule in self.rules:
            if not isinstance(rule, Rule):
                raise ValueError("expected a Rule")
            required(rule.id, rule.reason)
            if rule.id in seen or rule.status not in ("RETAINED", "REJECTED", "UNKNOWN"):
                raise ValueError("invalid rule ID or status")
            seen.add(rule.id)
            if (not isinstance(rule.when, tuple) or len(rule.when) != len(self.inputs)
                    or any(v is not None and type(v) is not bool for v in rule.when)):
                raise ValueError("expected a boolean or wildcard for each input")

    @property
    def fingerprint(self):
        content = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(content.encode()).hexdigest()

    def evaluate(self, facts, *, expected_fingerprint):
        """Return a trace, never execute expressions or use order to break ties."""
        required(expected_fingerprint)
        if (not isinstance(facts, dict) or facts.keys() - set(self.inputs)
                or any(v is not None and type(v) is not bool for v in facts.values())):
            raise ValueError("unknown input or non-boolean evidence")
        values = {name: facts.get(name) for name in self.inputs}
        trace = dict(version=self.version, fingerprint=self.fingerprint, inputs=values)
        if trace["fingerprint"] != expected_fingerprint:
            return dict(trace, status="CONFLICT", matched=[], reason="decision table changed")
        missing = [name for name, value in values.items() if value is None]
        if missing:
            return dict(trace, status="UNKNOWN", matched=[], reason="missing: " + ", ".join(missing))
        hits = [rule for rule in self.rules
                if all(want is None or want is got
                       for want, got in zip(rule.when, values.values(), strict=True))]
        trace["matched"] = sorted(r.id for r in hits)
        if not hits:
            return dict(trace, status="UNKNOWN", reason="no matching rule")
        if len(hits) != 1:
            return dict(trace, status="CONFLICT", reason="overlapping rules")
        return dict(trace, status=hits[0].status, reason=hits[0].reason)
