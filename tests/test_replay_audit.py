"""Synthetic archives, independent baselines and fixed screening criteria."""
from dataclasses import replace
from importlib.util import find_spec
from itertools import product
import unittest

from scripts.price_evidence import PriceRevision, price_as_of
from scripts.replay_audit import DecisionTable, Rule, report_diff
from scripts.trials import Ledger


class Reports(unittest.TestCase):
    ids = ("a", "b")
    rows = (dict(id="a", loss=.125, days=4, censored=True, recovery=None),
            dict(id="b", loss=.25, days=4, censored=False, recovery="2024-03-07"))

    def diff(self, *rows, **kw):
        return report_diff(self.ids, self.rows, rows, **kw)

    def test_reordering_and_absolute_limits(self):
        a, b = self.rows
        self.assertEqual(self.diff(b, a), [])
        for delta, n in ((.0625, 0), (.062501, 1)):
            changes = self.diff(b, dict(a, loss=a["loss"] + delta), tolerance={"loss": .0625})
            self.assertEqual(len(changes), n)
        self.assertEqual(self.diff(b, dict(a, loss=.25)), [
            dict(id="a", column="loss", kind="value", expected=.125, actual=.25)])

    def test_absent_is_not_null_and_booleans_are_not_counts(self):
        a, b = self.rows
        edited = dict(a, days=True, censored=1, extra=None)
        del edited["recovery"]
        diff = self.diff(edited, dict(b, id="c"))
        self.assertEqual([(d["id"], d.get("column"), d["kind"]) for d in diff], [
            ("a", "censored", "type"), ("a", "days", "type"),
            ("a", "extra", "added_column"), ("a", "recovery", "missing_column"),
            ("b", None, "missing_row"), ("c", None, "added_row")])
        self.assertEqual(len(self.diff()), 2)

    def test_stream_cannot_rewrite_a_previous_observation(self):
        def stream():
            row = dict(self.rows[0], loss=.15)
            yield row
            row.update(self.rows[0])
            yield self.rows[1]

        self.assertEqual(report_diff(self.ids, self.rows, stream()), [
            dict(id="a", column="loss", kind="value", expected=.125, actual=.15)])

    def test_both_sides_missing_same_row_and_duplicate_ids(self):
        a, b = self.rows
        for rows in ([], [a], [b, b], [a, dict(b, extra=True)]):
            with self.assertRaises(ValueError):
                report_diff(self.ids, rows, rows)
        with self.assertRaises(ValueError):
            self.diff(a, a)
        with self.assertRaises(ValueError):
            report_diff(["a", "a"], [a], [a])

    def test_malformed_cells_and_limits(self):
        a, b = self.rows
        for value in (float("inf"), float("nan"), [], {}):
            with self.assertRaises(ValueError):
                self.diff(a, dict(b, loss=value))
        for tol in ({"loss": -1}, {"days": 1}, {"unknown": 0}, {"loss": True},
                    {"loss": float("nan")}, {"loss": float("inf")}):
            with self.assertRaises(ValueError):
                self.diff(a, b, tolerance=tol)


# Synthetic research screen. An unchanged report alone is not a positive result.
SCREEN = DecisionTable("toy-1", ("unchanged", "shallower", "no_slower"), (
    Rule("drift", (False, None, None), "REJECTED", "report differs"),
    Rule("loss", (True, False, None), "REJECTED", "no smaller drawdown"),
    Rule("duration", (True, True, False), "REJECTED", "recovery took longer"),
    Rule("review", (True, True, True), "RETAINED", "eligible for further review"),
))
PIN = "afb20572565981c130ff6ad88d8f5e78548306bee01d93825b7c6113a3a11ad3"


class Decisions(unittest.TestCase):
    def test_all_boolean_combinations_and_no_truthy_placeholders(self):
        for flags in product((False, True), repeat=3):
            trace = SCREEN.evaluate(dict(zip(SCREEN.inputs, flags)), expected_fingerprint=PIN)
            self.assertEqual(trace["status"], "RETAINED" if all(flags) else "REJECTED")
            self.assertEqual(len(trace["matched"]), 1)
        for missing in ({}, dict(unchanged=True, shallower=True, no_slower=None)):
            self.assertEqual(SCREEN.evaluate(missing, expected_fingerprint=PIN)["status"], "UNKNOWN")
        for bad in (dict(unchanged=1), dict(no_slower="False"), dict(typo=True)):
            with self.assertRaises(ValueError):
                SCREEN.evaluate(bad, expected_fingerprint=PIN)

    def test_gaps_overlaps_and_rule_drift(self):
        facts = dict.fromkeys(SCREEN.inputs, True)
        gap = replace(SCREEN, rules=SCREEN.rules[:-1])
        self.assertEqual(gap.evaluate(facts, expected_fingerprint=gap.fingerprint)["status"], "UNKNOWN")
        extra = Rule("other", (True, None, None), "REJECTED", "second match")
        for rules in ((extra, *SCREEN.rules), (*SCREEN.rules, extra)):
            table = replace(SCREEN, rules=rules)
            result = table.evaluate(facts, expected_fingerprint=table.fingerprint)
            self.assertEqual((result["status"], result["matched"]), ("CONFLICT", ["other", "review"]))
        edited = replace(SCREEN, rules=(*gap.rules, replace(SCREEN.rules[-1], reason="edited")))
        changed = edited.evaluate(facts, expected_fingerprint=PIN)
        self.assertEqual((changed["status"], changed["matched"]), ("CONFLICT", []))
        self.assertEqual(SCREEN.evaluate(facts, expected_fingerprint=PIN)["matched"], ["review"])

    def test_bad_rules_cannot_create_a_screen(self):
        rule = SCREEN.rules[0]
        for changes in (dict(inputs=("x",) * 3), dict(rules=(rule, rule)), dict(version=" "),
                        dict(rules=(replace(rule, when=(True,)),)),
                        dict(rules=(replace(rule, when=(1, None, None)),)),
                        dict(rules=(replace(rule, status="APPROVED"),))):
            with self.assertRaises(ValueError):
                replace(SCREEN, **changes)


ROSTER = ("equal", "ETF14")
DAYS = ("2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07")
ORIGINAL = PriceRevision("USDJPY", "2024-03-05T09:00:00Z", "2024-03-05T09:01:00Z",
                         "2024-03-05T09:02:00Z", 150.)
REVISED = replace(ORIGINAL, released_at="2024-03-05T09:30:00Z",
                  recorded_at="2024-03-05T11:00:00Z", price=100.)
# Independent hand calculations, not regenerated from the code under test.
BASE = (
    dict(id="equal", loss=.19, observed_sessions=4, censored=False, recovery="2024-03-07",
         end=116.64, fx=150., vintage="2024-03-05T09:01:00Z"),
    dict(id="ETF14", loss=.10, observed_sessions=2, censored=False, recovery="2024-03-05",
         end=116.64, fx=150., vintage="2024-03-05T09:01:00Z"),
)


def synthetic_replay(history):
    from scripts.drawdown import drawdown_episode

    quote = price_as_of(history, series="USDJPY", observed_at="2024-03-05T09:00:00Z",
                        decision_at="2024-03-05T10:00:00Z")
    if quote is None:
        return SCREEN.evaluate({}, expected_fingerprint=PIN), None
    rows = []
    for key, second in (("equal", 81.), ("ETF14", 108.)):
        # Only the second session's conversion varies. Both paths finish at 116.64.
        nav = dict(zip(DAYS, (90., second * quote.price / 150., 97.2, 116.64)))
        episode = drawdown_episode(DAYS, nav, initial=100.)
        rows.append(dict(id=key, end=nav[DAYS[-1]], fx=quote.price, vintage=quote.released_at,
                         **{k: episode[k] for k in ("loss", "observed_sessions", "censored", "recovery")}))
    changes = report_diff(ROSTER, BASE, rows, tolerance={"loss": 1e-12})
    equal, etf = rows
    duration = None if equal["censored"] or etf["censored"] else (
        etf["observed_sessions"] <= equal["observed_sessions"])
    facts = dict(unchanged=not changes, shallower=equal["loss"] - etf["loss"] > 1e-12,
                 no_slower=duration)
    return SCREEN.evaluate(facts, expected_fingerprint=PIN), changes


@unittest.skipUnless(find_spec("numpy"), "optional NumPy drawdown helper")
class ETF14Replay(unittest.TestCase):
    def test_revision_changes_path_but_not_terminal_value(self):
        early = replace(REVISED, recorded_at="2024-03-05T09:31:00Z")
        trace, changes = synthetic_replay([ORIGINAL, early])
        self.assertEqual(trace["matched"], ["drift"])
        self.assertTrue(trace["inputs"]["shallower"])
        self.assertEqual({d["id"] for d in changes if d["column"] == "loss"}, set(ROSTER))
        self.assertNotIn("end", {d["column"] for d in changes})
        for archive in ([ORIGINAL], [REVISED, ORIGINAL], [ORIGINAL, REVISED]):
            result, differences = synthetic_replay(archive)
            self.assertEqual((result["status"], differences), ("RETAINED", []))

    def test_missing_and_censored_are_not_fast_recoveries(self):
        missing, changes = synthetic_replay([REVISED])
        self.assertEqual((missing["status"], changes), ("UNKNOWN", None))
        trace, changes = synthetic_replay([replace(ORIGINAL, price=300.)])
        self.assertEqual(trace["status"], "UNKNOWN")
        self.assertIn("censored", {d["column"] for d in changes})

    def test_all_attempts_preserved_in_existing_ledger(self):
        ledger = Ledger(":memory:")
        self.addCleanup(ledger.close)
        attempts = {"original": [ORIGINAL], "missing": [REVISED],
                    "revision": [ORIGINAL, replace(REVISED, recorded_at="2024-03-05T09:31:00Z")],
                    "replay": [REVISED, ORIGINAL]}
        for key in attempts:
            ledger.plan(key, "ETF14", "synthetic-v1/" + key, PIN, origin="SYNTHETIC",
                        parent=None if key == "original" else "original")
        for key, history in attempts.items():
            ledger.start(key)
            trace, _ = synthetic_replay(history)
            ledger.finish(key, trace["status"], trace["reason"], "synthetic_replay/" + key)
        self.assertFalse(any(ledger.check(("original", "missing", "revision", "replay")).values()))
        self.assertEqual([r["status"] for r in ledger.rows()],
                         ["RETAINED", "UNKNOWN", "REJECTED", "RETAINED"])
