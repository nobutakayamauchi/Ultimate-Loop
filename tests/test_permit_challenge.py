"""Offline replay controls only. No grant, remote result or promotion."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import permit_challenge as exercise
from scripts.trials import Ledger

PIN = "41a1fedea0dbd38dd2b43db35d67af580eb9ed89baf50fa50b0c3d31fb5faa5c"
EXAMPLES = dict(counter=[2, None, None], rebuttal=[1, None, "DONE"],
                conflict=[None, True, "CONFLICT"], control=[1, True, "DONE"])


def report(**changes):
    return json.dumps(dict(challenge=PIN, answer=dict(EXAMPLES, **changes))).encode()


class Exercise(unittest.TestCase):
    def setUp(self):
        self.db = Ledger(":memory:")
        self.addCleanup(self.db.close)

    def test_public_bytes_and_changed_source(self):
        prompt = exercise.prompt()
        self.assertEqual(sha256(prompt).hexdigest(), PIN)
        self.assertEqual(len(prompt), 2732)
        with patch.object(Path, "read_bytes", return_value=prompt + b"secret"):
            with self.assertRaises(ValueError):
                exercise.prompt()

    def test_reproduce_and_hold(self):
        def read(limit):
            self.assertEqual(self.db.rows()[0]["status"], "UNRESOLVED")
            return report()
        result = exercise.check(self.db, read)
        self.assertEqual((result["state"], result["model_run"], result["examples"]),
                         ("HOLD", "UNVERIFIED", "RETAINED"))
        row, = self.db.rows()
        self.assertEqual(row["origin"], "RETROSPECTIVE")
        self.assertEqual(row["evidence"], sha256(report()).hexdigest())
        with self.assertRaises(ValueError):
            exercise.check(self.db, read)

    def test_other_valid_examples(self):
        raw = report(counter=[2, True, None], rebuttal=[None, True, None],
                     conflict=[1, None, "CONFLICT"])
        self.assertEqual(exercise.replay(raw, PIN), [])

    def test_matching_status_alone_does_not_establish_a_witness(self):
        raw = report(counter=[0, None, None], rebuttal=[1, True, "UNKNOWN"],
                     conflict=[1, True, "CONFLICT"], control=[1, None, "DONE"])
        result = exercise.check(self.db, BytesIO(raw).read)
        self.assertEqual(result["examples"], "REJECTED")
        self.assertEqual(result["reason"], "missed counter,rebuttal,conflict,control")
        self.assertEqual(self.db.rows()[0]["status"], "REJECTED")

    def test_wrong_scope_or_malformed_is_not_a_measured_rejection(self):
        for raw in (report().replace(PIN.encode(), b"other"), report(counter=[True, None, None]),
                    report(counter=[3, None, None]), report(control=[1, 1, "DONE"]),
                    report(conflict=[1, None]), report(extra="PASS"), b"null",
                    report().replace(b'"answer":', b'"answer":{}, "answer":'),
                    report().replace(b'"control":', b'"control":null, "control":'),
                    report() + b" " * 2049):
            with self.subTest(raw=raw[:32]), self.assertRaises(ValueError):
                exercise.replay(raw, PIN)
        with self.assertRaises(ValueError):
            exercise.check(self.db, BytesIO(b'{"secret":"do not record"}').read)
        self.assertEqual(self.db.rows()[0]["status"], "FAILED")
        self.assertNotIn("do not record", str(self.db.rows()))

    def test_cli_cannot_override_an_existing_run(self):
        cmd = [sys.executable, "-B", "-m", "scripts.permit_challenge"]
        self.assertEqual(subprocess.check_output(cmd + ["--prompt"]), exercise.prompt())
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "run"
            cmd += ["--check", str(dest)]
            result = subprocess.run(cmd, input=report(), capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["state"], "HOLD")
            self.assertEqual(subprocess.run(cmd, input=report(), capture_output=True).returncode, 2)
