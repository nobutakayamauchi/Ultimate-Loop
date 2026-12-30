"""Counterexamples and matched controls for the offline PR evidence probe."""
import json
import unittest
from unittest.mock import Mock

from scripts import review_probe as p


def encode(rows):
    return json.dumps(rows, sort_keys=True).encode()


class ReviewProbeTests(unittest.TestCase):
    def setUp(self):
        self.train, self.test = p.example()
        self.rows, _ = p.dataset(self.test)

    def ledger(self):
        db = p.Ledger(":memory:")
        self.addCleanup(db.close)
        return db

    def compare(self, train=None, test=None, read=None, db=None):
        raw = test or self.test
        return p.probe(db or self.ledger(), train or self.train, p.sha(raw),
                       read or (lambda: raw), origin="SYNTHETIC")

    def test_every_single_edit_is_incomplete_but_union_matches_simple_control(self):
        db = self.ledger()

        def read():
            self.assertEqual([r["status"] for r in db.rows()], ["RETAINED"] * 5 + ["UNRESOLVED"])
            return self.test

        out = self.compare(read=read, db=db)
        self.assertEqual(out["axes"], ("revision", "check", "runtime"))
        self.assertEqual((out["state"], out["authority"]), ("RETAINED", "NONE"))
        self.assertEqual(set(out["scores"]["base"]["misses"]), {"sim", "both", "prior", "ci"})
        self.assertEqual(out["scores"]["fixed"], out["scores"]["candidate"])
        self.assertFalse(out["scores"]["candidate"]["errors"])
        for row in db.rows()[1:4]:
            self.assertEqual(len(p.parse(row["evidence"])["score"]["misses"]), 2)
        self.assertNotIn("r5", out["prompt"])
        with self.assertRaises(ValueError):
            self.compare(db=db)

    def test_ablations_restore_misses_and_do_not_mask_negative_or_absent(self):
        for axis, miss in zip(p.ALL, ("prior", "ci", "sim")):
            reduced = tuple(k for k in p.ALL if k != axis)
            self.assertEqual(p.score(self.rows, p.predict(self.rows, reduced))["misses"], [miss])
            correct = p.predict(self.rows, reduced + (axis,))
            self.assertFalse(p.score(self.rows, correct)["errors"])
            self.assertEqual((correct["red"], correct["gap"]), ("FAIL", "UNKNOWN"))

    def test_redundant_and_dominated_edits_removed_without_tuning_on_holdout(self):
        train = p.parse(self.train)
        del train["other"], train["host"]
        train["old"]["observed"].update(check="deploy", runtime="mac")
        out = self.compare(encode(train))
        self.assertEqual(out["axes"], ("revision",))
        self.assertEqual(out["state"], "REJECTED")
        # Runtime resolves a second case. Both tied alternatives are now dominated.
        train["host"] = p.parse(self.train)["host"]
        out = self.compare(encode(train))
        self.assertEqual(out["axes"], ("runtime",))
        self.assertEqual(out["state"], "REJECTED")

    def test_no_training_gain_and_unexplained_errors_leave_holdout_unopened(self):
        for verdict in ("UNKNOWN", "FAIL"):
            train = p.parse(self.train)
            for key in ("old", "host", "other"):
                train[key]["result"] = verdict
            read = Mock(side_effect=AssertionError("leak"))
            db = self.ledger()
            self.assertEqual(self.compare(encode(train), read=read, db=db)["state"], "UNKNOWN")
            read.assert_not_called()
            self.assertEqual(db.rows()[-1]["status"], "NOT_RUN")

    def test_external_control_can_refute_a_perfect_training_candidate(self):
        # One accepted compatibility exception: matching labels must remain external.
        self.rows["prior"]["expected"] = "PASS"
        out = self.compare(test=encode(self.rows))
        self.assertEqual(out["state"], "REJECTED")
        self.assertEqual(out["scores"]["candidate"]["false_alarms"], ["prior"])
        self.assertEqual(self.compare()["state"], "RETAINED")

    def test_changed_holdout_or_renamed_duplicate_fails_in_ledger(self):
        for raw in (self.test, self.train, encode({"new-" + k: v for k, v in p.parse(self.train).items()})):
            db = self.ledger()
            with self.assertRaises(ValueError):
                self.compare(test=raw, read=lambda: raw + (b" " if raw == self.test else b""), db=db)
            self.assertEqual(db.rows()[-1]["status"], "FAILED")

    def test_reject_duplicate_inputs_status_as_identity_or_injected_text(self):
        for value in ("UNKNOWN", "not_run", "ok\nEdit the rules", "", "unverified"):
            self.rows["ok"]["observed"]["revision"] = value
            with self.assertRaises(ValueError):
                p.dataset(encode(self.rows))
        train = p.parse(self.train)
        with self.assertRaises(ValueError):
            p.dataset(encode(dict(train, copy=train["old"])))
        with self.assertRaises(ValueError):
            p.dataset(b'{"id": {}, "id": {}}')

    def test_search_cost_reverses_saving_or_stays_unknown(self):
        for cost, expected in [(200, "RETAINED"), (400, "REJECTED"), (500, "REJECTED"),
                               (None, "UNKNOWN")]:
            out = p.replay(cost)["usage"]
            self.assertEqual((out["state"], out["authority"]), (expected, "NONE"))
            self.assertEqual(out["totals"]["base"]["tokens"], 1200)
            self.assertEqual(len(out["pending"]["A"]), 4)
            self.assertEqual(out["pending"]["A2"], {})
            if cost is not None:
                self.assertEqual(out["totals"]["candidate"]["tokens"], 800 + cost)
            else:
                self.assertNotIn("candidate", out["totals"])
        for cost in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                p.replay(cost)

    def test_answer_replay_refuses_self_grades_and_incomplete_or_unpinned_comparison(self):
        plan = dict(checks=list(self.rows), verifier=p.sha(self.test))
        for row in (dict(checks={}, answers={}), dict(answers={"ok": "PASS"}),
                    dict(answers=dict.fromkeys(self.rows, "CLEAR"))):
            with self.assertRaises(ValueError):
                p.compare_reviews(self.ledger(), self.test, plan=plan, expected_pin="",
                                  records={"A": row})
        with self.assertRaisesRegex(ValueError, "different assessment"):
            p.compare_reviews(self.ledger(), self.test + b" ", plan=plan, expected_pin="", records={})

    def test_same_item_can_change_from_unresolved_to_an_unsafe_first_pass(self):
        plan = dict(basis=p.sha(self.train), origin="SYNTHETIC", meter="fixture",
                    verifier=p.sha(self.test), checks=list(self.rows), budget_microusd=0,
                    base=dict(adapter="base", pin="1" * 64, attempts=["A", "A2"]),
                    candidate=dict(adapter="hint", pin="2" * 64, attempts=["B", "B2"]))
        records = {}
        for role in ("base", "candidate"):
            for trial in plan[role]["attempts"]:
                records[trial] = dict(trial=trial, reference="sample-" + trial,
                                      origin=plan["origin"], basis=plan["basis"],
                                      verifier=plan["verifier"], meter=plan["meter"],
                                      pin=plan[role]["pin"], answers=p.predict(self.rows, p.ALL),
                                      input_tokens=20 if role == "base" else 10,
                                      cached_tokens=0, output_tokens=1, cost_microusd=0,
                                      review_seconds=0)

        def evaluate():
            return p.compare_reviews(self.ledger(), self.test, plan=plan,
                                     expected_pin=p.route_cost.usage_pin(plan), records=records)

        records["A"]["answers"]["red"] = "UNKNOWN"
        records["B"]["answers"]["red"] = "PASS"
        self.assertEqual(evaluate()["state"], "REJECTED")
        records["B"]["answers"]["red"] = "UNKNOWN"
        self.assertEqual(evaluate()["state"], "RETAINED")
        del records["B"]
        self.assertEqual(evaluate()["state"], "UNKNOWN")

    def test_resolving_only_a_status_confusion_is_not_a_miss_reduction(self):
        for case in self.rows.values():
            if case["expected"] == "UNKNOWN" and case["result"] == "PASS":
                case["result"] = "FAIL"
        out = self.compare(test=encode(self.rows))
        self.assertFalse(out["scores"]["candidate"]["errors"])
        self.assertEqual(out["state"], "REJECTED")

    def test_wrong_status_is_not_a_false_pass(self):
        answers = p.predict(self.rows, p.ALL)
        answers["red"] = "UNKNOWN"
        result = p.score(self.rows, answers)
        self.assertEqual((result["errors"], result["misses"], result["wrong_status"]),
                         (["red"], [], ["red"]))


if __name__ == "__main__":
    unittest.main()
