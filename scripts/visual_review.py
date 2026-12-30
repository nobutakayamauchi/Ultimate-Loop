"""Replay a small visual review history. No jobs, external calls or approvals."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .skill_grade import SHA, SLUG, findings, parse, require
from .skill_review import decision, sha
from .trials import Ledger, ORIGINS


def fingerprint(value):
    """visual-v1 uses ASCII keys, UTF-8 text and integer budgets."""
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode())


def fields(obj, *keys):
    require(isinstance(obj, dict) and obj.keys() == set(keys), "unexpected fields")


def label(value):
    return isinstance(value, str) and bool(SLUG.fullmatch(value))


def text(value):
    return (isinstance(value, str) and 0 < len(value) <= 1000
            and value == value.strip() and value.isprintable()
            and value.upper() not in {"UNKNOWN", "UNVERIFIED", "NULL", "NONE"})


def scope_id(plan):
    fields(plan, "schema", "job", "medium", "maker", "origin", "conditions",
           "reference", "budget", "checks")
    rules = plan["checks"]
    require(plan["schema"] == "visual-v1" and plan["medium"] in ("video", "web", "3d")
            and label(plan["job"]) and label(plan["maker"]) and plan["origin"] in ORIGINS
            and text(plan["conditions"]) and text(plan["reference"])
            and type(plan["budget"]) is int and 1 <= plan["budget"] <= 20
            and isinstance(rules, dict) and 1 <= len(rules) <= 64
            and all(label(k) and text(v) for k, v in rules.items()), "invalid review plan")
    return fingerprint(plan)


def inspect(plan, attempt, review):
    rules = plan["checks"]
    measured = attempt["measurements"]
    require(isinstance(measured, dict), "expected measurements")
    for row in measured.values():
        fields(row, "status", "evidence")
        require(text(row["evidence"]) and row["status"] in ("PASS", "FAIL", "UNKNOWN"),
                "invalid measurement")
    pending = findings(rules, {k: v["status"] for k, v in measured.items()})
    probe_status = ("UNKNOWN" if "UNKNOWN" in pending.values()
                    else "REJECTED" if pending else "RETAINED")
    if review is not None:
        fields(review, "target", "reviewer", "verdict", "targets", "evidence")
        keys, verdict = review["targets"], review["verdict"]
        require(label(review["reviewer"]) and review["reviewer"].casefold() != plan["maker"].casefold()
                and text(review["evidence"]) and verdict in ("PASS", "FAIL", "UNKNOWN")
                and isinstance(keys, list) and all(label(k) and k in rules for k in keys)
                and len(set(keys)) == len(keys) and bool(keys) == (verdict != "PASS"),
                "invalid critique, target or reviewer")
        # A critique can add findings. It cannot clear a failed or missing probe.
        for key in keys:
            pending["review/" + key] = verdict
    return pending, probe_status


def assess(packet, *, expected_scope=None, ledger=None):
    """Evaluate observations only. A supervisor verifies bytes, provenance and reviewers."""
    fields(packet, "plan", "attempts", "reviews")
    plan, attempts, reviews = (packet[k] for k in ("plan", "attempts", "reviews"))
    scope = scope_id(plan)
    require(expected_scope is None or expected_scope == scope, "changed plan")
    budget = plan["budget"]
    require(isinstance(attempts, list) and 1 <= len(attempts) <= budget + 1
            and isinstance(reviews, list) and len(reviews) <= len(attempts), "invalid roster")
    by_target = {}
    for review in reviews:
        require(isinstance(review, dict) and isinstance(review.get("target"), str)
                and review["target"] not in by_target, "duplicate or missing review target")
        by_target[review["target"]] = review

    history, events = [], []
    seen, artifacts = set(), set()
    best = parent = state = preview_reviewer = None
    for index, attempt in enumerate(attempts):
        fields(attempt, "id", "scope", "parent", "phase", "artifact", "measurements")
        uid, artifact = attempt["id"], attempt["artifact"]
        require(label(uid) and uid not in seen and attempt["parent"] == parent
                and attempt["scope"] == scope and isinstance(artifact, str)
                and SHA.fullmatch(artifact) and artifact not in artifacts,
                "mismatched scope, lineage or reused artifact")
        seen.add(uid)
        artifacts.add(artifact)
        final = attempt["phase"] == "final"
        if final:
            require(state == "DEFER_FINAL" and index == len(attempts)-1,
                    "final requires reviewed live preview and must be last")
        else:
            require(attempt["phase"] == "preview" and index < budget
                    and state in (None, "REVISE", "RETRY"), "unexpected or excess preview")

        target = fingerprint(attempt)
        review = by_target.pop(target, None)
        pending, probe_status = inspect(plan, attempt, review)
        if review and not final:
            require(preview_reviewer in (None, review["reviewer"]),
                    "preview reviewer changed, compare both versions again")
            preview_reviewer = review["reviewer"]
        if best and not final and review is None:
            # A new automated failure must not silently erase the earlier critique.
            for key in best["errors"]:
                if key.startswith("review/"):
                    pending[key] = "UNKNOWN"
        unknown = "UNKNOWN" in pending.values()
        failed = sorted(k for k, v in pending.items() if v == "FAIL")
        score = {"errors": failed}
        status, reason = "UNKNOWN", "incomplete evidence"
        if probe_status == "UNKNOWN" or (unknown and review):
            state = "NEED_EVIDENCE"
        elif (not failed or unknown) and review is None:
            state, reason = "REQUEST_REVIEW", "independent inspection required"
        elif final:
            status = "REJECTED" if failed else "RETAINED"
            state = "FINAL_FAILED" if failed else "HUMAN_REVIEW"
            reason = "final issues" if failed else "final checked, human judgment pending"
        else:
            # Rejected edits consume budget but do not lower the next comparison bar.
            status, reason = decision(best, score) if best else ("RETAINED", "baseline")
            if status == "RETAINED":
                best = dict(score, id=uid)
            if failed:
                state = "REVISE" if status == "RETAINED" else "RETRY"
                if index + 1 == budget:
                    state = "BUDGET_EXHAUSTED"
            elif plan["origin"] != "LIVE":
                state = "NEED_LIVE"
            else:
                state = "DEFER_FINAL"

        history.append(dict(id=uid, state=state, status=status, reason=reason,
                            target=target, pending=pending))
        # Store observation and critique separately so a later review can append
        # to a recorded preview without replacing its measurements.
        events.append((uid, target, "measurement", probe_status))
        if review:
            verdict = {"PASS": "RETAINED", "FAIL": "REJECTED", "UNKNOWN": "UNKNOWN"}
            events.append((uid + "/review", fingerprint(review), "critique", verdict[review["verdict"]]))
        parent = uid

    require(not by_target, "unmatched review")
    if ledger is not None:
        record(ledger, plan, scope, events)
    request = None
    if state == "REQUEST_REVIEW":
        # Give a fresh reviewer the target and rubric, without telling them the score.
        request = dict(target=target, artifact=artifact, phase=attempt["phase"],
                       medium=plan["medium"], origin=plan["origin"], reference=plan["reference"],
                       reviewer=None if final else preview_reviewer,
                       conditions=plan["conditions"], checks=plan["checks"])
    return dict(job=plan["job"], medium=plan["medium"], origin=plan["origin"], scope=scope,
                state=state, authority="NONE", comparison_base=best and best["id"],
                remaining=budget - sum(a["phase"] == "preview" for a in attempts),
                history=history, replay={k: plan["checks"][k.split("/")[-1]] for k in pending},
                review_request=request, critique=review and review["evidence"])


def record(ledger, plan, scope, events):
    """Import a validated prefix into one private Ledger. Never change a past result."""
    rows = ledger.rows()
    # Measurements have a fixed revision order. A critique of an older failed
    # preview can arrive later. The journal's parent chain preserves arrival,
    # while the critique ID and target fingerprint identify the reviewed item.
    pending = {uid: (digest, kind, status) for uid, digest, kind, status in events}
    measured = [uid for uid, _, kind, _ in events if kind == "measurement"]
    recorded = [r["id"] for r in rows if r["criterion"] == "measurement"]
    require(recorded == measured[:len(recorded)], "changed measurement order")
    parent = None
    for row in rows:
        uid = row["id"]
        require(uid in pending, "removed event")
        digest, kind, status = pending.pop(uid)
        require((row["candidate"], row["conditions"], row["criterion"], row["origin"],
                 row["parent"], row["status"], row["evidence"]) ==
                (plan["job"], scope, kind, plan["origin"], parent, status, digest),
                "changed or interrupted history")
        parent = uid
    for uid, (digest, kind, status) in pending.items():
        ledger.plan(uid, plan["job"], scope, kind, origin=plan["origin"], parent=parent)
        ledger.run(uid, lambda: (status, "imported " + kind, digest))
        parent = uid


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("packet", nargs="?", type=Path, help="JSON, default stdin")
    cli.add_argument("--expect", help="scope fingerprint frozen by the operator")
    cli.add_argument("--ledger", type=Path, help="optional local journal for this history only")
    args = cli.parse_args()
    ledger = None
    try:
        packet = parse(args.packet.read_bytes() if args.packet else sys.stdin.buffer.read())
        result = assess(packet, expected_scope=args.expect)
        if args.ledger:
            if args.ledger.exists():
                # Do not initialize tables in an unrelated existing database.
                existing = Ledger(args.ledger, read_only=True)
                try:
                    require(existing.rows(), "expected a nonempty review journal")
                finally:
                    existing.close()
            ledger = Ledger(args.ledger)
            assess(packet, expected_scope=args.expect, ledger=ledger)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        cli.error(str(exc))
    finally:
        if ledger:
            ledger.close()


if __name__ == "__main__":
    main()
