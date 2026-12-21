import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.trials import Ledger


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.log = Ledger(":memory:")
        self.addCleanup(self.log.close)
        self.scope = dict(candidate="A", conditions="layout@2", origin="SYNTHETIC",
                          criteria=["C1", "C2"], links=[["C1", "T1", "A1"]])
        self.log.plan("A1", "A", "layout@2", "C1", origin="SYNTHETIC")
        self.log.run("A1", lambda: ("RETAINED", "visible", "fixture/1"))

    def test_roster_can_pass_while_a_requirement_is_missing(self):
        self.assertFalse(any(self.log.check(["A1"]).values()))
        audit = self.log.coverage(**self.scope)
        self.assertEqual(audit["unassigned"], ["C2"])
        self.assertEqual(audit["observed"], {"A1": "RETAINED"})

    def test_unregistered_and_unmeasured_are_distinct(self):
        self.scope["links"].append(["C2", "T1", "A2"])
        self.assertEqual(self.log.coverage(**self.scope)["missing"], ["A2"])
        self.log.plan("A2", "A", "layout@2", "C2", origin="SYNTHETIC")
        for status in ("PLANNED", "UNRESOLVED", "NOT_RUN"):
            if status == "UNRESOLVED":
                self.log.start("A2")
            if status == "NOT_RUN":
                self.log.finish("A2", status, "out of time", "budget")
            self.assertEqual(self.log.coverage(**self.scope)["unmeasured"], {"A2": status})

    def test_rejection_counts_as_an_observation_and_history_survives(self):
        self.scope["links"].append(["C2", "T1", "A2"])
        self.log.plan("A2", "A", "layout@2", "C2", origin="SYNTHETIC")
        self.log.run("A2", lambda: ("REJECTED", "button clipped", "fixture/2"))
        before = self.log.rows()
        audit = self.log.coverage(**self.scope)
        self.assertEqual(audit.pop("observed"), {"A1": "RETAINED", "A2": "REJECTED"})
        self.assertFalse(any(audit.values()))
        self.assertEqual(self.log.rows(), before)

    def test_wrong_version_candidate_origin_or_criterion_cannot_cover(self):
        for change in (dict(conditions="layout@3"), dict(candidate="B"),
                       dict(origin="LIVE"), dict(links=[["C2", "T1", "A1"]])):
            audit = self.log.coverage(**{**self.scope, **change})
            self.assertEqual(audit["mismatch"], ["A1"])
            self.assertFalse(audit["observed"])

    def test_invalid_scope_and_links(self):
        for change in (dict(criteria=[]), dict(criteria=["C1", "C1"]),
                       dict(criteria="C1"), dict(links=[["C1", "", "A1"]]),
                       dict(links=[["C3", "T1", "A1"]]), dict(links=["abc"]),
                       dict(links=self.scope["links"] * 2), dict(origin="UNVERIFIED")):
            with self.assertRaises(ValueError):
                self.log.coverage(**{**self.scope, **change})

    def test_cli_fails_closed_and_reports_observations(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, manifest = Path(tmp) / "run.db", Path(tmp) / "scope.json"
            copy = Ledger(db)
            self.log.db.backup(copy.db)
            copy.close()

            def run(data):
                manifest.write_text(data, encoding="utf-8")
                return subprocess.run([sys.executable, "scripts/trials.py", str(db),
                                       "coverage", str(manifest)], capture_output=True, text=True)

            self.assertEqual(run(json.dumps(self.scope)).returncode, 1)
            self.scope["criteria"] = ["C1"]
            scope_json = json.dumps(self.scope)
            result = run(scope_json)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["observed"], {"A1": "RETAINED"})
            duplicate = '{"criteria":["C1","C2"],' + scope_json[1:]
            self.assertEqual(run(duplicate).returncode, 2)
