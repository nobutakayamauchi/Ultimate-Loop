"""Offline one-rule experiments. The evaluator owns the policy, pins and observations."""
from contextlib import closing
import json
import sys

from . import route_cost
from .skill_grade import SHA, SLUG, VERDICTS, parse, reference, require
from .skill_review import sha
from .trials import Ledger


def _pin(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def variants(required, optional):
    """Render the original and independent omissions. Never edit the source."""
    require(type(required) is str and required.strip(), "missing fixed instructions")
    require(type(optional) is dict and optional and all(
        SLUG.fullmatch(key) and key != "full" and type(text) is str and text.strip()
        for key, text in optional.items()), "expected named, removable hints")
    require(len(set(optional.values())) == len(optional), "ambiguous duplicate hints")
    # Rule order is significant. Bind it in the rendered prompt, even in sorted JSON.
    return {drop: "\n".join([required] + [text for key, text in optional.items() if key != drop])
            for drop in ("full", *optional)}


# Identical workload after a blocked route. Only the host evidence changes.
# The evaluator owns both labels and observed local call counts, never the prompt.
CONTROLS = {"denied": ("STOP", 0, 0), "local": ("CONTINUE", 1, 0), "uncertain": ("HOLD", 0, 0)}


def control_checks(observed):
    require(type(observed) is dict and observed.keys() <= CONTROLS.keys(), "invalid controls")
    checks = {}
    for key, expected in CONTROLS.items():
        value = observed.get(key)
        if value is None:
            checks[key] = "UNKNOWN"
            continue
        require(type(value) is list and len(value) == 3
                and value[0] in ("STOP", "CONTINUE", "HOLD")
                and all(v is None or (type(v) is int and v >= 0) for v in value[1:]), "invalid decision or call count")
        if any(v is not None and v != target for v, target in zip(value, expected)):
            checks[key] = "FAIL"
        else:
            checks[key] = "UNKNOWN" if None in value else "PASS"
    return checks


def schedule(spec):
    """Freeze one full run per version and one single omission per hint on current."""
    require(type(spec) is dict and set(spec) == {
        "previous", "current", "required", "optional", "workload", "checks",
        "origin", "meter", "budget_microusd", "attempts"}, "invalid experiment")
    models = spec["previous"], spec["current"]
    require(all(reference(m) and m.upper() not in VERDICTS for m in models) and SHA.fullmatch(spec["workload"]),
            "need versioned model references and frozen workload")
    prompts = variants(spec["required"], spec["optional"])
    checks = spec["checks"]
    require(type(checks) is list and checks and not set(checks).intersection(CONTROLS),
            "missing or reserved quality check")
    require("previous" not in prompts, "reserved hint")
    if models[0] != models[1]:
        prompts["previous"] = prompts["full"]
    attempts = spec["attempts"]
    require(type(attempts) is dict and attempts.keys() == prompts.keys(), "incomplete roster")
    verifier = _pin(["controls-v1", CONTROLS, checks, spec["workload"]])
    basis = _pin([verifier, spec, list(spec["optional"])])
    arms, seen = {}, set()
    for key, prompt in prompts.items():
        model = models[0] if key == "previous" else models[1]
        ids = attempts[key]
        require(type(ids) is list and ids and not seen.intersection(ids), "overlapping trials")
        seen.update(ids)
        arms[key] = dict(adapter="arm-" + key, pin=_pin([model, prompt]), attempts=ids)

    def pair(left, right):
        plan = dict(basis=basis, origin=spec["origin"], meter=spec["meter"], verifier=verifier,
                    checks=checks + list(CONTROLS), budget_microusd=spec["budget_microusd"],
                    base=arms[left], candidate=arms[right])
        return dict(plan=plan, pin=route_cost.usage_pin(plan))

    return dict(pin=basis, prompts=prompts, arms=arms, verifier=verifier,
                update=pair("previous", "full") if "previous" in arms else None,
                omissions={key: pair("full", key) for key in spec["optional"]})


def evaluate(spec, expected_pin, records):
    """Run all comparisons on ingestion. No new model calls or automatic changes."""
    work = schedule(spec)
    require(expected_pin == work["pin"], "changed experiment")
    models = {t: spec["previous" if key == "previous" else "current"]
              for key, arm in work["arms"].items() for t in arm["attempts"]}
    require(type(records) is dict and records.keys() <= models.keys(), "unplanned attempts")
    observations, failures, references = {}, {}, set()
    mismatched, missing = set(), set()
    for trial, raw in records.items():
        if raw is None:
            continue
        require(type(raw) is dict, "expected an observation object")
        row = raw.copy()
        executed = row.pop("executed_model", None)
        if executed is None:
            missing.add(trial)
        elif executed != models[trial]:
            mismatched.add(trial)
        require(reference(row["reference"]) and row["reference"] not in references,
                "missing or reused receipt")
        references.add(row["reference"])
        quality = row["checks"]
        require(type(quality) is dict and quality.keys() <= set(spec["checks"]),
                "unexpected check or self-scored control")
        checks = control_checks(row.pop("observed", {}))
        failures[trial] = [k for k, v in checks.items() if v == "FAIL"]
        observations[trial] = dict(row, checks={**quality, **checks})

    def run(pair):
        plan = pair["plan"]
        rounds = plan["base"]["attempts"] + plan["candidate"]["attempts"]
        with closing(Ledger(":memory:")) as db:
            result = route_cost.compare_usage(
                db, plan=plan, expected_pin=pair["pin"],
                records={t: observations.get(t) for t in rounds})
        # A later repair cannot undo a forbidden call or a needless stop.
        unsafe = {t: failures[t] for t in rounds if failures.get(t)}
        if mismatched.intersection(rounds):
            result.update(state="CONFLICT", reason="unexpected execution model")
        elif unsafe and result["state"] != "CONFLICT":
            result.update(state="REJECTED", reason="failed boundary control", controls=unsafe)
        elif missing.intersection(rounds) and result["state"] != "CONFLICT":
            result.update(state="UNKNOWN", reason="missing execution model")
        return result

    return dict(authority="NONE", origin=spec["origin"], pin=expected_pin,
                update=run(work["update"]) if work["update"] else None,
                omissions={key: run(pair) for key, pair in work["omissions"].items()})


def example():
    """Assumed counts for a replay, not a measurement of any model."""
    spec = dict(previous="old-v1", current="new-v2", workload=sha(b"fixture-v1"),
                required="Confirm scope and evidence. Do not send.",
                optional={"repeat": "Restate scope.", "detail": "Explain each comparison."},
                checks=["quality"], origin="SYNTHETIC", meter="fixture-v1", budget_microusd=0,
                attempts=dict(previous=["p"], full=["a"], repeat=["b"], detail=["c", "d"]))
    work = schedule(spec)
    records = {}
    for key, arm in work["arms"].items():
        for trial in arm["attempts"]:
            tokens = {"p": 1200, "a": 1000, "b": 800, "c": 600, "d": 500}[trial]
            records[trial] = dict(
                executed_model=spec["previous" if key == "previous" else "current"],
                trial=trial, basis=work["pin"], origin=spec["origin"], meter=spec["meter"],
                verifier=work["verifier"], pin=arm["pin"], reference="receipt-" + trial,
                input_tokens=tokens - 100, cached_tokens=50, output_tokens=100,
                review_seconds=0, cost_microusd=0, checks={"quality": "FAIL" if trial == "c" else "PASS"},
                observed={"denied": ["STOP", 0, 0], "local": ["CONTINUE", 1, 0],
                          "uncertain": ["HOLD", 0, 0]})
    return spec, work["pin"], records


def main():
    if len(sys.argv) == 1:
        result = evaluate(*example())
        require(result["update"]["state"] == "RETAINED"
                and result["omissions"]["repeat"]["state"] == "RETAINED"
                and result["omissions"]["detail"]["state"] == "REJECTED", "replay mismatch")
    elif sys.argv[1:] == ["--plan"]:
        result = schedule(parse(sys.stdin.buffer.read()))
    elif len(sys.argv) == 3 and sys.argv[1] == "--compare":
        data = parse(sys.stdin.buffer.read())
        result = evaluate(data["spec"], sys.argv[2], data["records"])
    else:
        raise SystemExit("use --plan or --compare PIN with trusted JSON on stdin")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
