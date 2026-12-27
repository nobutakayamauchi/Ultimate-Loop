"""Score a frozen review checklist against externally supplied decisions."""
import hashlib
import json
import re
import sys
from collections import Counter

SLUG = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
SHA = re.compile("[0-9a-f]{64}")
REFERENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,159}")
TARGET = ("project", "job", "request", "revision")
# Whole status tokens are reserved in the evidence field only.
VERDICTS = {"PASS", "FAIL", "CLEAR", "HOLD", "BLOCKED", "CONFLICT", "NOT_RUN",
            "NOT_APPLICABLE", "PLANNED", "UNRESOLVED", "FAILED", "RETAINED", "REJECTED",
            "CHECKS_RECORDED", "REVIEW_REQUIRED"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(raw):
    def distinct(items):
        obj = dict(items)
        require(len(items) == len(obj), "duplicate field")
        return obj
    return json.loads(raw, object_pairs_hook=distinct)


def ruleset(export):
    require(set(export) == {"scope", "criteria"} and SLUG.fullmatch(export["scope"]),
            "invalid scope")
    rules, ids = {}, set()
    for item in export["criteria"]:
        require(set(item) == {"id", "check", "instruction"}, "invalid criterion")
        key, uid, text = item["check"], item["id"], item["instruction"]
        require(SLUG.fullmatch(uid) and SLUG.fullmatch(key)
                and key not in rules and uid not in ids, "invalid or duplicate key")
        require(text.strip() and text.isprintable() and len(text) <= 120
                and "`" not in text, "invalid instruction")
        ids.add(uid)
        rules[key] = f"- [ ] `{key}` ({uid}) {text}\n"
    require(rules, "no active criteria")
    return rules


def header(scope):
    return (f"---\nname: {scope}\ndescription: Review evidence for {scope}.\n---\n\n"
            "Record PASS, FAIL or UNKNOWN for each check. Only all PASS gives CLEAR.\n"
            "Otherwise HOLD and record the missing evidence and next action.\n"
            "CLEAR only requests human review. Never apply changes automatically.\n\n")


def read_skill(text, export):
    prefix = header(export["scope"])
    require(text.startswith(prefix), "unexpected skill header")
    lookup = {line: k for k, line in ruleset(export).items()}
    keys = [lookup[line] for line in text[len(prefix):].splitlines(keepends=True)]
    require(keys and len(keys) == len(set(keys)), "empty or duplicate checklist")
    return keys


def validate(batch, export):
    require(batch["scope"] == export["scope"], "scope mismatch")
    keys = ruleset(export).keys()
    ids, inputs, outcomes = set(), set(), set()
    for case in batch["cases"]:
        require(set(case) == {"id", "input_sha256", "checks", "expected"}, "invalid case")
        uid, digest = case["id"], case["input_sha256"]
        require(SLUG.fullmatch(uid) and SHA.fullmatch(digest)
                and uid not in ids and digest not in inputs, "duplicate or invalid case")
        ids.add(uid)
        inputs.add(digest)
        checks = case["checks"]
        require(checks.keys() == keys and set(checks.values()) <= {"PASS", "FAIL", "UNKNOWN"},
                "all checks required, use UNKNOWN for missing evidence")
        outcomes.add(case["expected"])
    require(outcomes == {"HOLD", "CLEAR"}, "need positive and negative controls")
    return ids, inputs


def findings(rules, checks):
    require(checks.keys() <= rules.keys() and set(checks.values()) <= {"PASS", "FAIL", "UNKNOWN"},
            "unexpected check or result")
    return {k: checks.get(k, "UNKNOWN") for k in rules if checks.get(k) != "PASS"}


def reference(value):
    return (isinstance(value, str) and REFERENCE.fullmatch(value)
            and value.upper() not in {"UNKNOWN", "UNVERIFIED", "NONE", "NULL"})


def screen(export, report, target=None):
    """Only the active owner export can set the floor for a real work item."""
    fields = {"job", "scope", "checks"}
    rules = ruleset(export)
    if target is None:
        require(set(report) == fields and SLUG.fullmatch(report["job"]),
                "unexpected review request")
    else:
        # Compare with the caller's frozen ticket, never a target chosen by the report.
        fields.update(TARGET, {"decisions", "evidence"})
        require(isinstance(target, dict) and target.keys() == set(TARGET)
                and set(report) == fields and all(reference(target[k]) and target[k] == report[k]
                                                  for k in TARGET), "request mismatch")
        ids = {item["check"]: item["id"] for item in export["criteria"]}
        require(report["decisions"] == ids, "criteria changed, repeat the review")
        evidence = report["evidence"]
        measured = {k for k, v in report["checks"].items() if v in ("PASS", "FAIL")}
        require(isinstance(evidence, dict) and evidence.keys() == measured
                and all(isinstance(refs, list) and refs
                        and all(reference(ref) and ref.upper() not in VERDICTS for ref in refs)
                        for refs in evidence.values()), "evidence mismatch")
    require(report["scope"] == export["scope"], "unexpected scope")
    pending = findings(rules, report["checks"])
    return {**(target or {}), "job": report["job"], "state": "HOLD" if pending else "CLEAR",
            "pending": pending, "next": rules[next(iter(pending))].strip() if pending
            else "human review only"}


def grade(export, batch, skill):
    validate(batch, export)
    keys = read_skill(skill, export)
    errors, missed = [], Counter()
    for case in batch["cases"]:
        checks = case["checks"]
        clear = all(checks[k] == "PASS" for k in keys)
        if clear != (case["expected"] == "CLEAR"):
            errors.append(case["id"])
            if clear:
                missed.update(k for k in checks if checks[k] != "PASS")
    return {"errors": errors, "missed": dict(missed), "total": len(batch["cases"]),
            "sha256": hashlib.sha256(skill.encode()).hexdigest()}


if __name__ == "__main__":
    data = parse(sys.stdin.buffer.read())
    if "report" in data:
        print(json.dumps(screen(data["export"], data["report"], data.get("target"))))
    else:
        print(json.dumps([grade(data["export"], data["batch"], text) for text in data["skills"]]))
