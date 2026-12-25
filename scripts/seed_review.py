"""Compare two local replays. The caller pins the reference and verifies artifact bytes."""
from .skill_grade import SHA, require
from .skill_review import decision


def _label(value):
    return isinstance(value, str) and value and value == value.strip() and value.isprintable()


def assess(reference, left, right, reviews):
    """Check both reports against the same local answer key. Never run or install a skill."""
    identity = {"job", "revision", "challenge"}
    require(isinstance(reference, dict) and reference.keys() == identity | {"results"}
            and all(_label(reference[k]) for k in identity) and SHA.fullmatch(reference["challenge"]),
            "invalid reference")
    expected = reference["results"]
    states = ("RETAINED", "REJECTED", "UNKNOWN")
    require(isinstance(expected, dict) and expected
            and all(_label(k) and v in states for k, v in expected.items()), "invalid trial key")

    def score(record):
        require(isinstance(record, dict) and record.keys() == reference.keys() | {"peer", "capability"}
                and all(record[k] == reference[k] for k in identity), "different workload")
        require(_label(record["peer"]) and isinstance(record["capability"], str)
                and SHA.fullmatch(record["capability"]), "invalid peer or capability")
        results = record["results"]
        require(isinstance(results, dict) and results.keys() == expected.keys()
                and all(v in states for v in results.values()), "incomplete or invalid results")
        return {"errors": sorted(k for k in expected if results[k] != expected[k])}

    before, after = score(left), score(right)
    require(left["peer"] != right["peer"] and left["capability"] != right["capability"],
            "need distinct peers and capabilities")
    require(isinstance(reviews, list) and len(reviews) == 2, "need two reviews")
    pending = {left["peer"]: (right, after), right["peer"]: (left, before)}
    for review in reviews:
        require(isinstance(review, dict) and review.keys() == {
            "reviewer", "subject", "challenge", "capability", "errors"
        } and _label(review["reviewer"]) and review["reviewer"] in pending, "invalid reviewer")
        subject, actual = pending.pop(review["reviewer"])
        require(review["subject"] == subject["peer"] and review["capability"] == subject["capability"]
                and review["challenge"] == reference["challenge"], "different review target")
        errors = review["errors"]
        require(isinstance(errors, list) and all(_label(k) for k in errors)
                and sorted(errors) == actual["errors"], "review disagrees with replay")

    unknown = sorted(k for k in expected if expected[k] == "UNKNOWN")
    result = {"authority": "NONE", "unknown": unknown}
    if set(unknown).intersection(after["errors"]):
        return dict(result, state="HOLD", reason="unverified trial given a verdict")
    status, reason = decision(before, after)
    if status != "RETAINED":
        return dict(result, state="REJECTED", reason=reason)
    return dict(result, state="PROPOSE", reason=reason,
                parent=left["capability"], capability=right["capability"])
