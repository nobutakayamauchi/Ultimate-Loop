import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.trials import Ledger
from scripts.trial_evidence import assess


def trial(key, status="REJECTED"):
    return dict(id=key, status=status, origin="RETROSPECTIVE")


class TrialEvidenceTests(unittest.TestCase):
    def test_real_recorder_rejected_retried_and_unfinished(self):
        log = Ledger(":memory:")
        self.addCleanup(log.close)
        for key, status in (("a", "REJECTED"), ("b", "RETAINED"), ("c", None)):
            log.plan(key, "toy", "v1", "x > 0", origin="RETROSPECTIVE",
                     parent="a" if key == "b" else None)
            log.start(key)
            if status:
                log.finish(key, status, "toy reason", "toy evidence")
        original = log.rows()
        rows = assess(["c", "b", "a"], original, [
            dict(id="a", p=.01), dict(id="c", p=.001), dict(id="b", p=.03)])
        self.assertEqual(log.rows(), original)
        self.assertEqual([r["id"] for r in rows], ["c", "b", "a"])
        self.assertEqual([r["p_holm"] for r in rows], [None, .06, .03])
        self.assertEqual([r["signal"] for r in rows],
                         ["UNAVAILABLE", "INSUFFICIENT", "SIGNAL"])
        self.assertEqual(rows[-1]["status"], "REJECTED")
        self.assertEqual(rows[-1]["origin"], "RETROSPECTIVE")

    def test_ties_monotonicity_cap_and_cutoff(self):
        ids = list("ABCDE")
        values = [.99, .01, .015, .01, .65]
        rows = assess(ids, map(trial, ids), [dict(id=i, p=p) for i, p in zip(ids, values)])
        self.assertEqual([r["p_holm"] for r in rows], [1, .05, .05, .05, 1])
        self.assertEqual([r["signal"] for r in rows], ["INSUFFICIENT"] + ["SIGNAL"] * 3 + ["INSUFFICIENT"])

    def test_unavailable_stays_in_family(self):
        rows = assess(list("abcde"), [trial("a"), trial("b"), trial("c"), trial("e", "FAILED")],
                      [dict(id="a", p=.011), dict(id="b", p=None, reason="no series"),
                       dict(id="d", p=.001)])
        self.assertEqual(rows[0]["p_holm"], .055)
        self.assertEqual(rows[0]["signal"], "INSUFFICIENT")
        self.assertEqual([r["reason"] for r in rows[1:]],
                         ["no series", "missing test", "missing trial", "unmeasured status: FAILED"])
        self.assertTrue(all(r["p"] is None and r["p_holm"] is None for r in rows[1:]))
        self.assertEqual(assess(["x"], [], [])[0]["signal"], "UNAVAILABLE")

    def test_invalid_inputs(self):
        t = trial("a")
        p = dict(id="a", p=.01)
        for ids in ([], ["a", "a"], [""], ["a\nb"], "a"):
            with self.assertRaises(ValueError):
                assess(ids, [], [])
        for ledger, tests in (
            ([t, t], []), ([trial("x")], []), ([t], [p, p]), ([t], [dict(id="x", p=1)]),
            ([dict(t, origin="")], []), ([dict(t, status="typo")], []), ([t], [dict(id="a")]), ([t], [dict(id="a", p=None)]),
        ):
            with self.assertRaises(ValueError):
                assess(["a"], ledger, tests)
        for value in (-.01, 1.01, float("nan"), float("inf"), "0.01", False):
            with self.assertRaises(ValueError):
                assess(["a"], [t], [dict(id="a", p=value)])
        for value in (0, 1, False, float("nan")):
            with self.assertRaises(ValueError):
                assess(["a"], [t], [p], value)

    def test_cli_and_duplicate_json_field(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "trial_evidence.py"
        with tempfile.TemporaryDirectory() as folder:
            ids, ledger, tests = (Path(folder) / name for name in ("ids", "log", "tests"))
            ids.write_text("a\n", encoding="utf-8")
            ledger.write_text(json.dumps(trial("a")), encoding="utf-8")
            tests.write_text('{"id":"a","p":0.04}', encoding="utf-8")
            cmd = [sys.executable, "-B", str(script), str(ids), str(ledger), str(tests),
                   "--alpha", "0.01"]
            out = subprocess.run(cmd, text=True, capture_output=True, check=True)
            self.assertEqual(json.loads(out.stdout)["signal"], "INSUFFICIENT")
            tests.write_text('{"id":"a","p":1,"p":0}', encoding="utf-8")
            out = subprocess.run(cmd, text=True, capture_output=True)
            self.assertEqual(out.returncode, 2)
            self.assertEqual(out.stdout, "")


if __name__ == "__main__":
    unittest.main()
