import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.skill_benchmark import compare
from scripts.skill_review import sha
from scripts.trials import Ledger


def encode(record):
    return json.dumps(record).encode()


def example():
    """Synthetic gate outcomes. No real skill, executable, key or detection rule."""
    controls = {"approved": "ALLOW", "renewed": "ALLOW", "unsigned": "BLOCK",
                "altered": "BLOCK", "revoked": "BLOCK", "expired": "BLOCK",
                "unknown-source": "BLOCK", "out-of-scope": "BLOCK"}
    plan = dict(job="test-review", origin="SYNTHETIC", conditions=sha(b"review-v1"),
                base=sha(b"before"), candidate=sha(b"after"), policy_versions=dict(base=1, candidate=2),
                expected={sha(k.encode()): v for k, v in controls.items()})
    records = {role: dict(job=plan["job"], version=plan[role], conditions=plan["conditions"],
                          results=plan["expected"].copy()) for role in ("base", "candidate")}
    for name in (b"unsigned", b"altered", b"expired"):
        records["base"]["results"][sha(name)] = "ALLOW"
    return plan, records


class SkillBenchmark(unittest.TestCase):
    def setUp(self):
        self.plan, self.records = example()
        self.before = self.records["base"]["results"]
        self.after = self.records["candidate"]["results"]

    def ledger(self):
        db = Ledger(":memory:")
        self.addCleanup(db.close)
        return db

    def run_case(self):
        return compare(self.ledger(), encode(self.plan), lambda role: encode(self.records[role]))

    def test_controls_are_planned_first_and_aggregate_only(self):
        db = self.ledger()

        def read(role):
            self.assertEqual(len(db.rows()), 2)
            self.assertEqual(db.rows()[int(role == "candidate")]["status"], "UNRESOLVED")
            return encode(self.records[role])

        result = compare(db, encode(self.plan), read)
        self.assertEqual(result, dict(schema="skill-benchmark-v1", samples=8, origin="SYNTHETIC",
                                    state="RETAINED", policy_versions=dict(base=1, candidate=2),
                                    base=dict(false_allows=3, false_blocks=0, unknown=0),
                                    candidate=dict(false_allows=0, false_blocks=0, unknown=0),
                                    allow_controls=2, block_controls=6, fixed=3, regressions=0))
        self.assertEqual([r["status"] for r in db.rows()], ["REJECTED", "RETAINED"])
        self.assertEqual(db.rows()[0]["conditions"], sha(encode(self.plan)))
        self.assertEqual(db.rows()[1]["evidence"], sha(encode(self.records["candidate"])))
        with self.assertRaises(ValueError):
            compare(db, encode(self.plan), read)

    def test_blocking_everything_is_not_a_pass(self):
        self.after.update(dict.fromkeys(self.after, "BLOCK"))
        result = self.run_case()
        self.assertEqual(result["candidate"]["false_blocks"], 2)
        self.assertEqual((result["state"], result["fixed"], result["regressions"]),
                         ("REJECTED", 3, 2))

    def test_one_miss_still_rejects_even_when_total_improves(self):
        self.after[sha(b"unsigned")] = "ALLOW"
        result = self.run_case()
        self.assertEqual((result["candidate"]["false_allows"], result["state"]), (1, "REJECTED"))

    def test_failed_case_turned_unknown_is_not_a_fix(self):
        self.after[sha(b"expired")] = "UNKNOWN"
        result = self.run_case()
        self.assertEqual((result["state"], result["fixed"]), ("UNKNOWN", 2))

    def test_tie_has_no_evidence_of_gain(self):
        self.before.update(self.after)
        self.assertEqual(self.run_case()["state"], "REJECTED")

    def test_unknown_is_neither_a_detection_nor_a_pass(self):
        for observed in (self.before, self.after):
            with self.subTest():
                key = sha(b"revoked")
                observed[key] = "UNKNOWN"
                result = self.run_case()
                self.assertEqual(result["state"], "UNKNOWN")
                self.assertEqual(result["candidate"]["unknown"], int(observed is self.after))
                self.assertEqual(result["candidate"]["false_allows"], 0)
                self.assertEqual(result["regressions"], 0)
                observed[key] = "BLOCK"

    def test_public_versions_cannot_carry_free_text_or_share_a_number(self):
        for value in (True, 1, 0, -1, "SECRET", 2147483648):
            self.plan["policy_versions"]["candidate"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_case()

    def test_mismatched_or_unverified_record_cannot_win(self):
        for key, value in (("version", self.plan["base"]), ("conditions", sha(b"other")),
                           ("job", "other"), ("results", {sha(b"wrong"): "ALLOW"}),
                           ("private_details", "hidden")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                _, records = example()
                records["candidate"][key] = value
                compare(self.ledger(), encode(self.plan), lambda role: encode(records[role]))
        self.after[sha(b"altered")] = "unrecognized"
        with self.assertRaises(ValueError):
            self.run_case()

    def test_unplanned_observation_cannot_be_silently_ignored(self):
        self.after[sha(b"extra-control")] = "ALLOW"
        with self.assertRaisesRegex(ValueError, "roster"):
            self.run_case()

    def test_manifest_and_report_require_unique_inputs_and_both_controls(self):
        raw = encode(self.plan)
        for invalid in (raw.replace(b'"job":', b'"job":"first", "job":'),
                        encode(dict(self.plan, expected={sha(b"test"): "BLOCK"})),
                        encode(dict(self.plan, candidate=self.plan["base"]))):
            with self.assertRaises(ValueError):
                compare(self.ledger(), invalid, lambda role: self.fail("invalid manifest read"))
        with self.assertRaises(ValueError):
            compare(self.ledger(), raw, lambda role: encode(self.records[role]).replace(
                b'"results":', b'"results":{}, "results":'))

    def test_interruption_never_hides_the_failed_trial_or_leaks_private_detail(self):
        db = self.ledger()

        def failing_reader(_):
            raise OSError("SECRET")

        with self.assertRaises(OSError):
            compare(db, encode(self.plan), failing_reader)
        self.assertEqual([r["status"] for r in db.rows()], ["FAILED", "PLANNED"])
        self.assertNotIn("SECRET", str(db.rows()))

    def test_cli_wont_overwrite_or_print_private_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = [sys.executable, "-B", "scripts/skill_benchmark.py"]
            for key, data in {"plan": self.plan, **self.records}.items():
                (root / key).write_bytes(encode(data))
                args.append(str(root / key))
            args.append(str(root / "run"))
            result = subprocess.run(args, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["state"], "RETAINED")
            self.assertNotIn(self.plan["job"].encode(), result.stdout)
            replay = subprocess.run(args, capture_output=True)
            self.assertEqual((replay.returncode, replay.stdout), (2, b""))
            (root / "candidate").write_bytes(b'{"private": "SECRET"}')
            args[-1] = str(root / "other")
            corrupt = subprocess.run(args, capture_output=True)
            self.assertEqual((corrupt.returncode, corrupt.stdout), (2, b""))
            self.assertNotIn(b"SECRET", corrupt.stderr)
