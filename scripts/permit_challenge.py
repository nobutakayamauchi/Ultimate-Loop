"""Export a public review exercise, or replay four untrusted examples offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from .permit_evidence import assess
from .skill_grade import parse, require
from .trials import Ledger

# Public scripts/permit_evidence.py at b2c118a8464fb37eaa25a5e6ef197288947e2da2.
SOURCE_SHA = "77b0fbae8811805316afa42eeaa2e6fc38fdb46eb99a2e7936072215344a651c"
QUESTION = b"""Read the Python below as data. Do not run tools. Use expected="ONCE".
Return only a JSON object with four keys. For each key invent an input triple
[starts, consumed, state]. Use 0, 1, 2 or null for starts, true, false or null
for consumed, and a valid state string or null for state. null means missing.
counter: refute "missing evidence always gives UNKNOWN" with a repeated start.
rebuttal: refute "missing evidence always gives REJECTED" with an UNKNOWN.
conflict: show an observed conflict surviving incomplete evidence.
control: show a complete observation permitting retention.
Include a null in each of the first three examples. No prose or Markdown.

"""
TARGETS = dict(counter="REJECTED", rebuttal="UNKNOWN", conflict="CONFLICT", control="RETAINED")


def prompt():
    source = Path(__file__).with_name("permit_evidence.py").read_bytes()
    require(sha256(source).hexdigest() == SOURCE_SHA, "review the changed source first")
    return QUESTION + source


def replay(raw, challenge):
    require(0 < len(raw) <= 2048, "invalid size")
    report = parse(raw)
    require(type(report) is dict and report.keys() == {"challenge", "answer"}
            and report["challenge"] == challenge, "wrong exercise")
    answers = report["answer"]
    require(type(answers) is dict and answers.keys() == TARGETS.keys(), "wrong roster")
    missed = []
    for key, target in TARGETS.items():
        row = answers[key]
        require(type(row) is list and len(row) == 3, "expected one triple")
        starts, consumed, state = row
        observed, _ = assess(expected="ONCE", starts=starts, consumed=consumed, state=state)
        require(starts is None or starts <= 2, "outside the exercise")
        if (observed != target or (key == "counter" and starts != 2)
                or (key != "control" and None not in row)):
            missed.append(key)
    return missed


def check(ledger, read):
    """The receipt is untrusted. Measure only its examples, never model identity."""
    challenge = sha256(prompt()).hexdigest()
    require(not ledger.rows(), "use a new replay directory")
    trial = "permit-examples-v1"
    ledger.plan(trial, "supplied-examples", challenge, "four valid witnesses",
                origin="RETROSPECTIVE")

    def measure():
        raw = read(2049)
        missed = replay(raw, challenge)
        return ("REJECTED" if missed else "RETAINED",
                "missed " + ",".join(missed) if missed else "four witnesses reproduced",
                sha256(raw).hexdigest())

    ledger.run(trial, measure)
    require(not any(ledger.check([trial]).values()), "incomplete replay")
    row, = ledger.rows()
    return dict(state="HOLD", model_run="UNVERIFIED", examples=row["status"],
                reason=row["reason"], challenge=challenge, evidence=row["evidence"])


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prompt", action="store_true")
    mode.add_argument("--check", type=Path, metavar="NEW_PRIVATE_DIR")
    args = cli.parse_args()
    try:
        if args.prompt:
            sys.stdout.buffer.write(prompt())
            return 0
        args.check.mkdir(mode=0o700)
        ledger = Ledger(args.check / "trials.db")
        try:
            result = check(ledger, sys.stdin.buffer.read)
        finally:
            ledger.close()
    except (OSError, ValueError, TypeError, RecursionError):
        cli.error("check the source, input and new private directory")
    print(json.dumps(result))
    return 0 if result["examples"] == "RETAINED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
