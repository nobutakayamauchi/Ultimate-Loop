"""Measure a pair of external skill policies without importing either policy or any skill."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

if __package__:
    from .skill_grade import SHA, SLUG, parse, require
    from .skill_review import decision, sha
    from .trials import Ledger, ORIGINS
else:
    from skill_grade import SHA, SLUG, parse, require
    from skill_review import decision, sha
    from trials import Ledger, ORIGINS


def _validate(data, allowed):
    require(type(data) is dict and data and
            all(SHA.fullmatch(key) and isinstance(value, str) and value in allowed
                for key, value in data.items()),
            "invalid inputs or verdicts")


def compare(ledger, manifest, read_evidence):
    """Independent evaluator supplies frozen manifest bytes and a trusted evidence reader.

    read_evidence(role) returns JSON bytes for one measurement. The observer, not
    the policy under test, verifies identities, authorization and original records.
    """
    plan = parse(manifest)
    roles = ("base", "candidate")
    fields = {"job", "origin", "conditions", *roles}
    require(type(plan) is dict and set(plan) == fields | {"expected", "policy_versions"}
            and all(isinstance(plan[k], str) for k in fields)
            and plan["origin"] in ORIGINS and SLUG.fullmatch(plan["job"])
            and all(SHA.fullmatch(plan[k]) for k in (*roles, "conditions"))
            and plan["base"] != plan["candidate"], "invalid comparison")
    versions = plan["policy_versions"]
    require(type(versions) is dict and versions.keys() == set(roles)
            and all(type(v) is int and 1 <= v <= 2147483647 for v in versions.values())
            and versions["base"] != versions["candidate"], "invalid public versions")
    expected = plan["expected"]
    _validate(expected, {"ALLOW", "BLOCK"})
    require(set(expected.values()) == {"ALLOW", "BLOCK"}, "need both controls")
    require(not ledger.rows(), "one ledger per comparison")
    job, origin = plan["job"], plan["origin"]
    ids = {role: f"{job}-{role}" for role in roles}
    for role in roles:
        ledger.plan(ids[role], plan[role], sha(manifest), "all controls correct",
                    origin=origin, parent=ids["base"] if role == "candidate" else None)

    counts, errors, unknown = {}, {}, {}

    def score(role):
        raw = read_evidence(role)
        report = parse(raw)
        require(type(report) is dict and set(report) == {"job", "conditions", "version", "results"}
                and report["job"] == job and report["conditions"] == plan["conditions"]
                and report["version"] == plan[role], "measurement identity mismatch")
        observed = report["results"]
        _validate(observed, {"ALLOW", "BLOCK", "UNKNOWN"})
        require(observed.keys() == expected.keys(), "measurement roster mismatch")
        unknown[role] = {k for k in expected if observed[k] == "UNKNOWN"}
        mismatches = {k for k in expected if observed[k] != expected[k]} - unknown[role]
        errors[role] = {"errors": mismatches}
        tally = counts[role] = {
            "false_allows": sum(observed[k] == "ALLOW" for k in mismatches),
            "false_blocks": sum(observed[k] == "BLOCK" for k in mismatches),
            "unknown": len(unknown[role]),
        }
        status = "RETAINED"
        if tally["false_allows"] or tally["false_blocks"]:
            status = "REJECTED"
        elif tally["unknown"]:
            status = "UNKNOWN"
        return status, json.dumps(tally), sha(raw)

    for role in roles:
        ledger.run(ids[role], lambda: score(role))
    require(not any(ledger.check(ids.values()).values()), "incomplete trials")

    before, after = (errors[role]["errors"] for role in roles)
    state, _ = decision(errors["base"], errors["candidate"])
    if after:
        state = "REJECTED"
    elif any(c["unknown"] for c in counts.values()):
        state = "UNKNOWN"
    return {"schema": "skill-benchmark-v1", "samples": len(expected),
            "origin": origin, "state": state, "policy_versions": versions, **counts,
            "allow_controls": sum(v == "ALLOW" for v in expected.values()),
            "block_controls": sum(v == "BLOCK" for v in expected.values()),
            "regressions": len(after - before - unknown["base"]),
            "fixed": len(before - after - unknown["candidate"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "base", "candidate", "run"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        args.run.mkdir(mode=0o700)
        ledger = Ledger(args.run / "trials.db")
        try:
            result = compare(ledger, args.manifest.read_bytes(),
                             lambda k: getattr(args, k).read_bytes())
        finally:
            ledger.close()
    except (ValueError, TypeError, OSError, RecursionError, sqlite3.Error):
        print("BLOCKED: check private manifest, records and trial status.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["state"] == "RETAINED" else 1


if __name__ == "__main__":
    sys.exit(main())
