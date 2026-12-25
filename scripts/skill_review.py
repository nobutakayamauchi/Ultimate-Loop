"""Bounded checklist improvement. A trusted supervisor owns the existing trial ledger."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

if __package__:
    from . import skill_grade as grade
    from .trials import Ledger, ORIGINS
else:
    import skill_grade as grade
    from trials import Ledger, ORIGINS

HERE = Path(__file__).resolve().parent
WORKERS = ("skill_grade.py", "skill_propose.py")
require = grade.require


def sha(data):
    return hashlib.sha256(data).hexdigest()


def worker(name, payload):
    # No checkout, other worker, trial store or holdout path in the worker's mount tree.
    cmd = ["bwrap", "--die-with-parent", "--new-session", "--unshare-pid", "--clearenv",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "lib",
           "--symlink", "usr/lib64", "lib64", "--ro-bind", str(HERE / name), "/worker.py",
           "--remount-ro", "/", "--", "/usr/bin/python3", "-IB", "/worker.py"]
    result = subprocess.run(cmd, input=json.dumps(payload).encode(), check=True,
                            stdout=subprocess.PIPE, timeout=15)
    return grade.parse(result.stdout)


def context(run):
    raw = (run / "plan.json").read_bytes()
    export_raw = (run / "criteria.json").read_bytes()
    plan, export = grade.parse(raw), grade.parse(export_raw)
    require(set(plan) == {"job", "scope", "base", "budget", "holdout_sha256",
                          "cases", "origin"}, "invalid plan")
    require(grade.SLUG.fullmatch(plan["job"]) and plan["origin"] in ORIGINS
            and grade.SHA.fullmatch(plan["holdout_sha256"]), "invalid identity")
    grade.validate(plan, export)
    rules = grade.ruleset(export)
    base = plan["base"]
    require(isinstance(base, list) and base and set(base) < rules.keys()
            and len(base) == len(set(base)), "need incumbent and unused checks")
    limit = plan["budget"]
    require(type(limit) is int and 1 <= limit <= 20, "budget must be 1..20")
    steps = min(limit, len(rules) - len(base))
    roster = ["base"] + [f"edit-{i+1}" for i in range(steps)] + ["holdout"]
    frozen = {"job": plan["job"], "plan": sha(raw), "criteria": sha(export_raw),
              "holdout": plan["holdout_sha256"]}
    for name in WORKERS + ("skill_review.py", "trials.py"):
        frozen[name] = sha((HERE / name).read_bytes())
    return plan, export, roster, json.dumps(frozen, sort_keys=True)


def render(export, keys):
    rules = grade.ruleset(export)
    return grade.header(export["scope"]) + "".join(rules[k] for k in keys)


def initialize(run, criteria, plan_file):
    run.mkdir(mode=0o700)  # Never overwrite or reuse another job.
    (run / "criteria.json").write_bytes(criteria.read_bytes())
    (run / "plan.json").write_bytes(plan_file.read_bytes())
    plan, _, roster, frozen = context(run)
    ledger = Ledger(run / "trials.db")
    try:
        previous = None
        for trial in roster:
            ledger.plan(trial, trial, frozen, "strict gain, zero regressions",
                        origin=plan["origin"], parent=previous)
            previous = trial
    finally:
        ledger.close()


def decision(old, new):
    before, after = set(old["errors"]), set(new["errors"])
    if after - before:
        return "REJECTED", "regression: " + ", ".join(sorted(after - before))
    if before == after:
        return "REJECTED", "no improvement"
    return "RETAINED", f"errors {len(before)} -> {len(after)}"


def score(export, batch, *skills):
    results = worker("skill_grade.py", {"export": export, "batch": batch, "skills": skills})
    require([r["sha256"] for r in results] == [sha(s.encode()) for s in skills],
            "graded different skill")
    return results


def experiment(run, mode, holdout=None):
    plan, export, roster, frozen = context(run)
    require((run / "trials.db").is_file(), "missing ledger")
    ledger = Ledger(run / "trials.db")
    try:
        rows = ledger.rows()
        require([r["id"] for r in rows] == roster and all(r["conditions"] == frozen for r in rows),
                "changed roster, input or implementation")
        base = render(export, plan["base"])
        best, best_id, result = base, "base", None
        remaining = {k: v for k, v in grade.ruleset(export).items() if k not in plan["base"]}

        def unchanged():
            require(context(run)[3] == frozen, "inputs changed during trial")

        def attempt():
            if trial == "base":
                current, key = base, None
            else:
                proposal = worker("skill_propose.py", {"current": best, "remaining": remaining,
                                                       "missed": result["missed"]})
                current, key = proposal["skill"], proposal["key"]
                require(current == best + remaining[key], "only one approved addition allowed")
            measured, = score(export, plan, current)
            unchanged()
            status, reason = decision(result, measured) if result else ("RETAINED", "baseline")
            evidence = {"key": key, "from": best_id, "score": measured}
            return status, reason, json.dumps(evidence)

        def report(state, trial, next_step, **extra):
            return {"job": plan["job"], "run": str(run), "state": state,
                    "trial": trial, "next": next_step, **extra}

        for row in rows[:-1]:
            trial = row["id"]
            if row["status"] == "PLANNED" and mode == "resume":
                ledger.run(trial, attempt)
                row = ledger.rows()[roster.index(trial)]
            if row["status"] == "PLANNED":
                return report("PAUSED", trial, "resume")
            if row["status"] not in ("RETAINED", "REJECTED"):
                return report(row["status"], trial, "inspect trials.db before retry",
                              reason=row["reason"] or "interrupted after start")
            evidence = grade.parse(row["evidence"])
            candidate = base if trial == "base" else best + remaining.pop(evidence["key"])
            require(sha(candidate.encode()) == evidence["score"]["sha256"]
                    and evidence["from"] == best_id, "broken trial lineage")
            if row["status"] == "RETAINED":
                best, best_id, result = candidate, trial, evidence["score"]

        target = run / "SKILL.md"
        final = rows[-1]
        if not target.exists() and mode == "resume" and final["status"] == "PLANNED":
            with target.open("x", encoding="utf-8") as output:
                output.write(best)
        if not target.exists() and mode == "status" and final["status"] == "PLANNED":
            return report("PAUSED", "holdout", "resume")
        require(target.read_bytes() == best.encode(), "candidate changed")

        missing = sorted(set(grade.ruleset(export)) - set(grade.read_skill(best, export)))
        if missing or result["errors"]:
            if final["status"] == "PLANNED" and mode != "status":
                ledger.run("holdout", lambda: ("NOT_RUN", "incomplete training coverage",
                           json.dumps({"missing": missing, "training_errors": result["errors"]})))
            return report("UNKNOWN", "holdout", "review budget and training coverage",
                          missing=missing, training_errors=result["errors"], holdout_opened=False)

        def compare():
            raw = holdout.read_bytes()
            require(sha(raw) == plan["holdout_sha256"], "holdout changed")
            batch = grade.parse(raw)
            require(set(batch) == {"scope", "cases"}, "invalid holdout")
            train_ids, train_inputs = grade.validate(plan, export)
            ids, inputs = grade.validate(batch, export)
            require(not (train_ids & ids or train_inputs & inputs), "holdout overlap")
            incumbent, challenger = score(export, batch, base, best)
            unchanged()
            require(target.read_bytes() == best.encode() and holdout.read_bytes() == raw,
                    "verification input changed")
            status, reason = decision(incumbent, challenger)
            if status == "RETAINED" and challenger["errors"]:
                status, reason = "UNKNOWN", "incomplete coverage or unresolved errors"
            return status, reason, json.dumps({"base": incumbent, "selected": best_id,
                                              "candidate": challenger, "missing": missing})

        if mode == "verify":
            require(ledger.check(roster)["unfinished"] == ["holdout"]
                    and final["status"] == "PLANNED", "holdout unavailable or already opened")
            ledger.run("holdout", compare)
            final = ledger.rows()[-1]
        state = final["status"]
        if state == "PLANNED":
            return report("AWAITING_HOLDOUT", "holdout", "verify", selected=best_id,
                          training_errors=result["errors"])
        if state in ("FAILED", "UNRESOLVED"):
            return report(state, "holdout", "inspect trial, reserve fresh holdout",
                          reason=final["reason"] or "holdout already opened")
        require(not any(ledger.check(roster).values()), "incomplete trial ledger")
        action = {"RETAINED": "human review only", "REJECTED": "keep incumbent",
                  "UNKNOWN": "resolve gaps and reserve fresh holdout"}[state]
        return report(state, "holdout", action, reason=final["reason"],
                      comparison=grade.parse(final["evidence"]))
    finally:
        ledger.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("tune", "resume", "status", "verify"):
        command = sub.add_parser(mode)
        command.add_argument("run", type=Path)
        if mode == "tune":
            command.add_argument("criteria", type=Path)
            command.add_argument("plan", type=Path)
        if mode == "verify":
            command.add_argument("holdout", type=Path)
    command = sub.add_parser("check")
    command.add_argument("criteria", type=Path)
    command.add_argument("report", type=Path)
    command.add_argument("--for-request", nargs=4, metavar=tuple(k.upper() for k in grade.TARGET),
                         help="require a versioned report for this independently selected ticket")
    args = parser.parse_args()
    try:
        if args.mode == "check":
            payload = {"export": grade.parse(args.criteria.read_bytes()),
                       "report": grade.parse(args.report.read_bytes())}
            if args.for_request:
                payload["target"] = dict(zip(grade.TARGET, args.for_request, strict=True))
            result = worker("skill_grade.py", payload)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["state"] == "CLEAR" else 1
        if args.mode == "tune":
            initialize(args.run, args.criteria, args.plan)
            args.mode = "resume"
        result = experiment(args.run, args.mode, getattr(args, "holdout", None))
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            sqlite3.Error, subprocess.SubprocessError) as e:
        detail = str(e) if type(e) is ValueError else type(e).__name__
        print(f"BLOCKED ({detail}). Check inputs, isolation and trial status.",
              file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["state"] in ("RETAINED", "AWAITING_HOLDOUT") else 1


if __name__ == "__main__":
    sys.exit(main())
