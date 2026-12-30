"""Offline, GEPA-inspired PR evidence replay. No model, execution or promotion."""
from contextlib import closing
import json

from . import route_cost
from .skill_grade import SHA, SLUG, VERDICTS, parse, reference, require
from .skill_review import decision, sha
from .trials import Ledger

# A hint can change extraction, never the owner's required checks or their labels.
HINTS = {"revision": "対象コミットと証拠のコミット",
         "check": "依頼された検査と実施した検査",
         "runtime": "指定環境と実行環境"}
ALL = tuple(HINTS)
STATES = {"PASS", "FAIL", "UNKNOWN"}


def instruction(axes):
    hint = "、".join(HINTS[k] for k in axes)
    return ("各項目の証拠から PASS / FAIL / UNKNOWN を報告。根拠不足は UNKNOWN。"
            + (f"{hint}を照合し、一致しない証拠を流用しない。" if hint else ""))


def dataset(raw):
    """One frozen evidence claim per row. A validator, not a candidate, owns expected."""
    data = parse(raw)
    require(type(data) is dict and data, "empty cases")
    inputs = set()
    for key, row in data.items():
        require(SLUG.fullmatch(key) and type(row) is dict and
                set(row) == {"target", "observed", "result", "expected"}, "invalid case")
        for name in ("target", "observed"):
            obj = row[name]
            require(type(obj) is dict and obj.keys() == HINTS.keys() and
                    all(reference(v) and v.upper() not in VERDICTS for v in obj.values()),
                    "invalid evidence identity")
        require(row["result"] in STATES and row["expected"] in STATES, "invalid verdict")
        identity = tuple(row[s][k] for s in ("target", "observed") for k in ALL)
        require(identity not in inputs, "duplicate input")
        inputs.add(identity)
    require({r["expected"] for r in data.values()} >= {"PASS", "UNKNOWN"},
            "need positive and insufficient-evidence controls")
    return data, inputs


def predict(cases, axes):
    """Symbolic proxy for the prompt, never used as a source of gold labels."""
    return {key: row["result"] if all(row["target"][k] == row["observed"][k] for k in axes)
            else "UNKNOWN" for key, row in cases.items()}


def score(cases, answers):
    require(answers.keys() == cases.keys() and set(answers.values()) <= STATES,
            "incomplete or invalid answers")
    errors = [k for k, v in answers.items() if v != cases[k]["expected"]]
    return dict(errors=errors, misses=[k for k in errors if answers[k] == "PASS"],
                false_alarms=[k for k in errors if cases[k]["expected"] == "PASS"],
                wrong_status=[k for k in errors if "PASS" not in (cases[k]["expected"], answers[k])])


def probe(db, training, holdout_sha256, read_holdout, *, origin):
    """Three single edits at most, then one union of complementary edits. No retries."""
    train, inputs = dataset(training)
    require(SHA.fullmatch(holdout_sha256), "invalid holdout pin")
    require(not db.rows(), "use a new ledger")
    frozen = json.dumps([sha(training), holdout_sha256, "review-probe-v1"])
    roster = ("base", *ALL, "merge", "holdout")
    for key in roster:
        db.plan(key, key, frozen, "fewer misses, no new errors", origin=origin,
                parent=None if key == "base" else "merge" if key == "holdout" else "base")

    def run(key, axes, before=None):
        def evaluate():
            result = score(train, predict(train, axes))
            state, reason = decision(before, result) if before else ("RETAINED", "baseline")
            return state, reason, json.dumps(dict(axes=axes, score=result))
        db.run(key, evaluate)
        return parse(db.rows()[roster.index(key)]["evidence"])["score"]

    base = run("base", ())
    # Reflect only on training misses. Never interpolate PR content in a prompt.
    edits = {}
    for axis in ALL:
        if any(train[k]["target"][axis] != train[k]["observed"][axis] for k in base["misses"]):
            result = run(axis, (axis,), base)
            if decision(base, result)[0] == "RETAINED":
                edits[axis] = set(result["errors"])
        else:
            db.run(axis, lambda: ("NOT_RUN", "no supporting miss", sha(training)))

    # Keep incomparable per-example successes. Tie break by frozen axis order.
    parents = tuple(k for k, errors in edits.items() if not any(
        other < errors or (other == errors and ALL.index(j) < ALL.index(k))
        for j, other in edits.items()))
    merged = run("merge", parents, base)
    output = dict(origin=origin, authority="NONE", axes=parents, prompt=instruction(parents))
    if not parents or merged["errors"]:
        db.run("holdout", lambda: ("NOT_RUN", "no complete training gain", sha(training)))
        output.update(state="UNKNOWN", reason="keep baseline, holdout unopened")
    else:
        def verify():
            raw = read_holdout()
            require(sha(raw) == holdout_sha256, "changed holdout")
            test, test_inputs = dataset(raw)
            require(not (train.keys() & test.keys() or inputs & test_inputs), "holdout overlap")
            scores = {name: score(test, predict(test, axes))
                      for name, axes in (("base", ()), ("candidate", parents), ("fixed", ALL))}
            state, reason = decision(scores["base"], scores["candidate"])
            if scores["candidate"]["errors"]:
                state, reason = "REJECTED", "residual errors"
            elif not scores["base"]["misses"]:
                state, reason = "REJECTED", "no missed pass corrected"
            output.update(state=state, reason=reason, scores=scores, count=len(test))
            return state, reason, json.dumps(output)
        db.run("holdout", verify)
    require(not any(db.check(roster).values()), "incomplete trial roster")
    return output


def compare_reviews(db, raw, *, plan, expected_pin, records):
    """Score independently supplied per-round answers before #41 meters the attempts."""
    cases, _ = dataset(raw)
    require(plan["verifier"] == sha(raw) and set(plan["checks"]) == cases.keys(),
            "different assessment")
    rows, scores = {}, {}
    for trial, row in records.items():
        if row is None:
            rows[trial] = None
            continue
        require("checks" not in row, "do not supply self-grades")
        obs = dict(row)
        answers = obs.pop("answers")
        scores[trial] = score(cases, answers)
        errors = set(scores[trial]["errors"])
        obs["checks"] = {k: "FAIL" if k in errors else "PASS" for k in cases}
        rows[trial] = obs
    usage = route_cost.compare_usage(db, plan=plan, expected_pin=expected_pin, records=rows)
    first = {role: scores.get(plan[role]["attempts"][0]) for role in ("base", "candidate")}
    # The same wrong case ID can hide a change from safe abstention to an unsafe pass.
    if usage["state"] == "RETAINED" and (
            set(first["candidate"]["misses"]) - set(first["base"]["misses"])):
        usage.update(state="REJECTED", reason="new first-pass false clearance")
    return dict(usage, first_pass=first)


def example():
    # Independent expected verdicts. Multiple mismatches, negative result, normal, absent.
    def batch(rows):
        data = {}
        for key, head, kind, env, rev, check, runtime, result, expected in rows:
            data[key] = dict(target=dict(revision=head, check=kind, runtime=env),
                             observed=dict(revision=rev, check=check, runtime=runtime),
                             result=result, expected=expected)
        return json.dumps(data, sort_keys=True).encode()

    train = batch([
        ("clean", "v1", "test", "linux", "v1", "test", "linux", "PASS", "PASS"),
        ("old", "v2", "test", "linux", "v1", "test", "linux", "PASS", "UNKNOWN"),
        ("other", "v3", "deploy", "mac", "v3", "build", "mac", "PASS", "UNKNOWN"),
        ("host", "v4", "boot", "jail", "v4", "boot", "host", "PASS", "UNKNOWN"),
        ("broken", "v5", "boot", "jail", "v5", "boot", "jail", "FAIL", "FAIL")])
    test = batch([
        ("ok", "r1", "lint", "win", "r1", "lint", "win", "PASS", "PASS"),
        ("red", "r2", "test", "arm", "r2", "test", "arm", "FAIL", "FAIL"),
        ("prior", "r3", "review", "bot", "r2", "review", "bot", "PASS", "UNKNOWN"),
        ("ci", "r4", "publish", "ci", "r4", "test", "ci", "PASS", "UNKNOWN"),
        ("sim", "r5", "open", "device", "r5", "open", "sim", "PASS", "UNKNOWN"),
        ("both", "r6", "boot", "arm", "r1", "boot", "x86", "PASS", "UNKNOWN"),
        ("gap", "r7", "lint", "web", "r7", "lint", "web", "UNKNOWN", "UNKNOWN"),
        ("valid", "r8", "review", "bot", "r8", "review", "bot", "PASS", "PASS")])
    return train, test


def replay(search_tokens=200):
    """Explicit assumptions, not model telemetry. Charge all exploration to B once."""
    require(search_tokens is None or (type(search_tokens) is int and search_tokens >= 0),
            "invalid exploration meter")
    train, test = example()
    with closing(Ledger(":memory:")) as db:
        review = probe(db, train, sha(test), lambda: test, origin="SYNTHETIC")
    require(review["state"] == "RETAINED", "expected synthetic improvement")
    cases, _ = dataset(test)
    # Bind the baseline's repair procedure and the exploration assumption up front.
    conditions = json.dumps(["example-v1", search_tokens, sha(train), sha(test)]).encode()
    baseline = sha(json.dumps([instruction(()), instruction(ALL)]).encode())
    plan = dict(basis=sha(conditions), origin="SYNTHETIC", meter="example-v1",
                verifier=sha(test), checks=list(cases), budget_microusd=0,
                base=dict(adapter="summary", pin=baseline, attempts=["A", "A2"]),
                candidate=dict(adapter="hints", pin=sha(review["prompt"].encode()), attempts=["B"]))
    pin = route_cost.usage_pin(plan)

    def round_data(trial, role, axes, inputs):
        return dict(trial=trial, basis=plan["basis"], origin=plan["origin"], meter=plan["meter"],
                    verifier=plan["verifier"], pin=plan[role]["pin"], reference="fixture-" + trial,
                    answers=predict(cases, axes), input_tokens=inputs, cached_tokens=100,
                    output_tokens=100, cost_microusd=0, review_seconds=0)

    # A second, explicit all-fields pass repairs the weak baseline. No label is copied.
    records = {"A": round_data("A", "base", (), 600),
               "A2": round_data("A2", "base", ALL, 400),
               "B": round_data("B", "candidate", review["axes"],
                               None if search_tokens is None else 700 + search_tokens)}
    with closing(Ledger(":memory:")) as db:
        usage = compare_reviews(db, test, plan=plan, expected_pin=pin, records=records)
    return dict(review=review, synthetic_search_tokens=search_tokens, usage=usage)


if __name__ == "__main__":
    report = replay()
    require(report["usage"]["state"] == "RETAINED" and
            replay(500)["usage"]["state"] == "REJECTED" and
            replay(None)["usage"]["state"] == "UNKNOWN", "unexpected usage")
    require(report["review"]["scores"]["candidate"] == report["review"]["scores"]["fixed"]
            and len(report["review"]["scores"]["base"]["misses"]) == 4
            and [report["usage"]["totals"][k]["tokens"] for k in ("base", "candidate")]
            == [1200, 1000], "unexpected controls")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
