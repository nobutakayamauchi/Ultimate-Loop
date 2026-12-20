import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.trials import Ledger


class TrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "audit.db"
        self.log = Ledger(self.path)
        self.addCleanup(self.log.close)

    def plan(self, i="a", **kwargs):
        self.log.plan(i, "same candidate", "v1", "x > 0", **kwargs)

    def test_mixed_workload(self):
        # Artificial fixtures. Unequal measures stay outside the return ranking.
        manifest = [f"T{i:02}" for i in range(1, 15)]
        for key in manifest[:12]:
            self.log.plan(key, key, "toy series v1", "change > 0", origin="SYNTHETIC")
        self.log.plan("T13", "filter", "toy v1", "one match", origin="SYNTHETIC")
        self.log.plan("T14", "execution", "toy v1", "cost required", origin="SYNTHETIC")
        for key, x in zip(manifest, range(-5, 7)):
            status = "RETAINED" if x > 0 else "REJECTED"
            self.log.run(key, lambda: (status, f"{x} compared with 0", f"fixture/{key}"))
        self.log.run("T13", lambda: ("REJECTED", "no match", "fixture/filter"))
        self.log.run("T14", lambda: ("BLOCKED", "missing cost", "fixture/schema"))
        self.assertFalse(any(self.log.check(manifest).values()))
        rows = self.log.rows()
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(r["status"] == "REJECTED" for r in rows), 7)
        self.assertEqual(rows[-1]["status"], "BLOCKED")

    def test_failure_and_retry(self):
        self.plan()
        with self.assertRaisesRegex(RuntimeError, "secret"):
            self.log.run("a", lambda: self.fail_check())
        self.plan("b", parent="a")
        self.log.run("b", lambda: ("RETAINED", "retest", "report/b"))
        rows = self.log.rows()
        self.assertNotIn("secret", str(rows))
        self.assertEqual(rows[0]["status"], "FAILED")
        self.assertEqual(rows[1]["parent"], "a")

    @staticmethod
    def fail_check():
        raise RuntimeError("secret")

    def test_crash_and_manifest(self):
        self.plan()
        self.plan("b")
        self.log.start("a")
        other = Ledger(self.path)
        self.addCleanup(other.close)
        self.assertEqual([r["status"] for r in other.rows()], ["UNRESOLVED", "PLANNED"])
        self.assertEqual(other.check(["a", "c"]), dict(missing=["c"], unexpected=["b"],
                                                       unfinished=["a", "b"]))
        for invalid in ([], ["a", "a"]):
            with self.assertRaises(ValueError):
                other.check(invalid)

    def test_handoff_preserves_interrupted_trial_and_linked_retry(self):
        manifest = ["A1", "B1"]
        for trial in manifest:
            self.log.plan(trial, trial[0], "fixture v1", "x > 0", origin="SYNTHETIC")
        self.log.run("A1", lambda: ("RETAINED", "x = 1", "fixture/A1"))
        self.log.start("B1")
        self.log.close()

        successor = Ledger(self.path)
        self.addCleanup(successor.close)
        self.assertEqual(successor.check(manifest)["unfinished"], ["B1"])
        self.assertEqual(successor.rows()[1]["status"], "UNRESOLVED")
        successor.finish("B1", "UNKNOWN", "runner stopped before output", "log/B1")
        manifest.append("B2")
        self.assertEqual(successor.check(manifest)["missing"], ["B2"])
        successor.plan("B2", "B", "fixture v1", "x > 0", origin="SYNTHETIC", parent="B1")
        successor.run("B2", lambda: ("RETAINED", "x = 2", "fixture/B2"))
        self.assertFalse(any(successor.check(manifest).values()))
        self.assertEqual([(r["id"], r["status"], r["parent"], r["evidence"])
                          for r in successor.rows()], [
            ("A1", "RETAINED", None, "fixture/A1"),
            ("B1", "UNKNOWN", None, "log/B1"),
            ("B2", "RETAINED", "B1", "fixture/B2"),
        ])

    def test_reason_evidence_and_state(self):
        self.plan()
        self.log.start("a")
        for args in [("REJECTED", " ", "test"), ("FAILED", "bug", ""),
                     ("APPROVED", "ok", "test")]:
            with self.assertRaises(ValueError):
                self.log.finish("a", *args)
        self.assertEqual(self.log.rows()[0]["status"], "UNRESOLVED")

    def test_append_only(self):
        self.plan(origin="RETROSPECTIVE")
        self.log.start("a")
        self.log.finish("a", "REJECTED", "x = 0", "table 1")
        for operation in [self.plan, lambda: self.log.start("a"),
                          lambda: self.log.finish("a", "RETAINED", "x = 1", "table 2"),
                          lambda: self.plan("c", parent="unknown")]:
            with self.assertRaises(sqlite3.IntegrityError):
                operation()
        for table in ("plan", "started", "result"):
            for query in [f"DELETE FROM {table}", f"UPDATE {table} SET id='other'"]:
                with self.assertRaises(sqlite3.IntegrityError):
                    self.log.db.execute(query)
        self.assertEqual(self.log.rows()[0]["origin"], "RETROSPECTIVE")

    def test_broken_evaluator_and_early_finish(self):
        self.plan()
        with self.assertRaises(sqlite3.IntegrityError):
            self.log.finish("a", "RETAINED", "too early", "fixture")
        with self.assertRaises(ValueError):
            self.log.run("a", lambda: ("REJECTED", " ", "fixture"))
        self.assertEqual(self.log.rows()[0]["status"], "FAILED")

    def test_no_survivor(self):
        for key in ["a", "b"]:
            self.plan(key)
            self.log.run(key, lambda: ("REJECTED", "zero", "fixture"))
        self.assertFalse(any(self.log.check(["a", "b"]).values()))
        self.assertTrue(all(r["status"] == "REJECTED" for r in self.log.rows()))

    def test_distinct_dispositions(self):
        for state in ("NOT_RUN", "NOT_APPLICABLE", "CONFLICT", "UNKNOWN"):
            self.plan(state)
            self.log.run(state, lambda: (state, "boundary", "fixture"))
        self.assertEqual(len({r["status"] for r in self.log.rows()}), 4)
