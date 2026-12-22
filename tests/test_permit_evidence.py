"""Synthetic HIKARI control records. No rendering, permission grant or external call."""
from itertools import product
import unittest

from scripts.permit_evidence import assess
from scripts.trials import Ledger


def score(control, count, spent, outcome):
    return assess(expected=control, starts=count, consumed=spent, state=outcome)


class PermitEvidenceTests(unittest.TestCase):
    def test_hikari_controls_keep_incomplete_outcomes_visible(self):
        # A new trial observes a complete scenario, including any repeated submissions.
        controls = [
            ("preview", "ONCE", 1, True, "DONE"),
            ("publish", "DENIED", 0, False, "BLOCKED"),
            ("pause", "BEFORE_START", 0, True, "UNKNOWN"),
            ("lost", "INTERRUPTED", 1, True, "UNKNOWN"),
            ("mismatch", "CONFLICT", 1, True, "CONFLICT"),
        ]
        db = Ledger(":memory:")
        self.addCleanup(db.close)
        for name, control, *_ in controls:
            db.plan(name, "HIKARI", "synthetic-v1", control, origin="SYNTHETIC")
        for name, *args in controls:
            db.run(name, lambda: (*score(*args), "toy/" + name))
        self.assertFalse(any(db.check(row[0] for row in controls).values()))
        rows = db.rows()
        self.assertEqual([r["status"] for r in rows],
                         ["RETAINED", "RETAINED", "UNKNOWN", "UNKNOWN", "CONFLICT"])
        self.assertEqual([r["reason"] for r in rows[2:]], ["expected hold"] * 3)

    def test_only_two_complete_observations_can_be_retained(self):
        good = {("ONCE", 1, True, "DONE"), ("DENIED", 0, False, "BLOCKED")}
        controls = ["ONCE", "DENIED", "BEFORE_START", "INTERRUPTED", "CONFLICT"]
        states = ["DONE", "BLOCKED", "UNKNOWN", "CONFLICT", None]
        for row in product(controls, [0, 1, 2, None], [True, False, None], states):
            self.assertEqual(score(*row)[0] == "RETAINED", row in good, row)

    def test_repeated_start_remains_a_violation_even_if_last_attempt_was_blocked(self):
        for state in ("DONE", "BLOCKED", "UNKNOWN", "CONFLICT", None):
            for spent in (True, False, None):
                self.assertEqual(score("ONCE", 2, spent, state)[0], "REJECTED")
        self.assertEqual(score("ONCE", 1, True, "BLOCKED")[0], "REJECTED")

    def test_cannot_erase_a_consumed_permit_or_hide_a_start(self):
        for row in (("ONCE", 1, False, "DONE"), ("DENIED", 0, True, "BLOCKED"),
                    ("DENIED", 1, False, None), ("BEFORE_START", 1, True, "UNKNOWN"),
                    ("INTERRUPTED", 0, True, "UNKNOWN"), ("INTERRUPTED", 1, False, None),
                    ("CONFLICT", 1, True, "DONE")):
            self.assertEqual(score(*row)[0], "REJECTED", row)

    def test_no_observation_cannot_certify_a_refusal(self):
        for row in ((None, False, "BLOCKED"), (0, None, "BLOCKED"), (0, False, None)):
            self.assertEqual(score("DENIED", *row), ("UNKNOWN", "missing observation"))
        self.assertEqual(score("ONCE", 1, True, "UNKNOWN"), ("UNKNOWN", "unexpected hold"))
        self.assertEqual(score("ONCE", 1, True, "CONFLICT"), ("CONFLICT", "unexpected hold"))
        self.assertEqual(score("ONCE", None, True, "CONFLICT")[0], "CONFLICT")

    def test_invalid_control_or_observation(self):
        for row in (("OTHER", 1, True, "DONE"), ([], 1, True, "DONE"),
                    ("ONCE", True, True, "DONE"), ("ONCE", 1.0, True, "DONE"),
                    ("DENIED", -1, False, "BLOCKED"), ("ONCE", 1, 1, "DONE"),
                    ("DENIED", 0, 0, "BLOCKED"), ("ONCE", 1, True, "OK")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                score(*row)


if __name__ == "__main__":
    unittest.main()
