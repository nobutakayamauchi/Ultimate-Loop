"""Positive and negative controls. All markets, scores and sessions are synthetic."""
import unittest
from dataclasses import replace

from scripts.falsify import Change, Replay, challenge
from scripts.trials import Ledger


DAYS = tuple("abcdef")


def fixture(change, *, leak=False, fee=.1, path=(2, 2, 2, 2, 2, 2), second=1.5,
            cliff=False):
    # Recompute dated positions and P&L. A delayed trade cannot wrap around.
    n = change.periods
    visible = path[:n]
    assets = {"a": visible, "b": (second,) * n}
    if change.exclude:
        del assets[change.exclude]
    weights = []
    for t in range(n):
        w = -1 if cliff and change.factor > 1 else 1
        if leak:
            w = int(t + 1 < n and visible[t + 1] > 0)
        weights.append({k: w for k in assets})
    pnl = {k: sum(weights[t-change.delay][k] * series[t] - fee * change.costs
                  for t in range(change.delay, n)) for k, series in assets.items()}
    return Replay(change, DAYS[:n], tuple(weights), sum(pnl.values()), pnl)


class FalsificationTests(unittest.TestCase):
    def setUp(self):
        self.db = Ledger(":memory:")
        self.addCleanup(self.db.close)

    def check(self, model=fixture, **options):
        config = dict(run_id="r", candidate="toy", version="fix1", origin="SYNTHETIC",
                      sessions=DAYS, cuts=(2, 4), parameters=("cutoff",), floor=0)
        return challenge(self.db, lambda trial, spec: model(spec), **{**config, **options})

    def results(self):
        return {r["id"]: r["status"] for r in self.db.rows()}

    def test_healthy_with_tied_markets_and_frozen_roster(self):
        expected = ["r-"+k for k in ("base", "cut2", "cut4", "lag", "cost", "drop",
                                     "cutoff-low", "cutoff-high")]

        def healthy(c):
            self.assertEqual([r["id"] for r in self.db.rows()], expected)
            return fixture(c, second=2)

        runs = self.check(healthy)
        self.assertFalse(any(self.db.check(expected).values()))
        self.assertEqual(set(self.results().values()), {"RETAINED"})
        self.assertEqual(runs["drop"].applied.exclude, "a")
        self.assertAlmostEqual(runs["drop"].score, 11.4)
        self.assertTrue(all(r["parent"] == "r-base" for r in self.db.rows()[1:]))

    def test_profitable_cheat_fails_at_both_cutoffs(self):
        self.check(lambda c: fixture(c, leak=True))
        rejected = {i for i, status in self.results().items() if status == "REJECTED"}
        self.assertEqual(rejected, {"r-cut2", "r-cut4"})
        self.assertEqual(self.results()["r-base"], "RETAINED")

    def test_front_loaded_gain_is_lost_after_one_session(self):
        runs = self.check(lambda c: fixture(c, path=(20, -1, -1, -1, -1, -1), second=0))
        self.assertAlmostEqual(runs["lag"].score, -6)
        self.assertEqual(self.results()["r-lag"], "REJECTED")
        self.assertEqual(self.results()["r-base"], "RETAINED")

    def test_double_cost_erases_edge_and_equality_fails(self):
        runs = self.check(lambda c: fixture(c, fee=1, second=2))
        self.assertEqual(runs["cost"].score, 0)
        self.assertEqual(self.results()["r-cost"], "REJECTED")
        self.assertEqual(self.results()["r-base"], "RETAINED")

    def test_concentration_requires_rerun_without_winner(self):
        runs = self.check(lambda c: fixture(c, second=-1))
        self.assertIn("drop", runs)
        self.assertEqual(runs["drop"].contributions.keys(), {"b"})
        self.assertEqual(self.results()["r-drop"], "REJECTED")
        self.assertEqual(self.results()["r-base"], "RETAINED")

    def test_each_parameter_both_directions(self):
        runs = self.check(lambda c: fixture(c, cliff=True), parameters=("cutoff", "days"))
        for p in ("cutoff", "days"):
            for suffix, factor in (("low", .5), ("high", 1.5)):
                tag = p + "-" + suffix
                self.assertEqual(runs[tag].applied, Change(6, parameter=p, factor=factor))
                self.assertEqual(self.results()["r-"+tag], "REJECTED" if factor > 1 else "RETAINED")

    def test_rejections_are_not_filtered_or_overwritten(self):
        self.check(floor=100)
        first = self.db.rows()
        self.assertEqual(len(first), 8)
        self.assertEqual(self.results()["r-base"], "REJECTED")
        self.check(run_id="next", parent="r-base")
        self.assertEqual(first, self.db.rows()[:8])
        self.assertEqual(self.db.rows()[8]["parent"], "r-base")

    def test_missing_evidence_is_not_a_win(self):
        self.check(lambda c: replace(fixture(c), contributions={}, decisions=({},)*c.periods),
                   parameters=())
        statuses = self.results()
        self.assertEqual(statuses["r-cut2"], "UNKNOWN")
        self.assertEqual(statuses["r-drop"], "UNKNOWN")
        self.assertEqual(statuses["r-parameters"], "NOT_APPLICABLE")

    def test_no_meaningful_exclusion(self):
        for i, pnl in enumerate(({"a": 1}, {"a": -1, "b": 0})):
            self.check(lambda c: replace(fixture(c), contributions=pnl), run_id=str(i))
            self.assertEqual(self.results()[str(i)+"-drop"], "NOT_APPLICABLE")

    def test_bad_evidence_fails_and_preserves_unrun_slots(self):
        for i, bad in enumerate((dict(score=float("nan")), dict(score=True),
                                 dict(contributions={"a": float("inf")}),
                                 dict(decisions=({"a": float("nan")},)*2),
                                 dict(decisions=({},)), dict(sessions=("a", "c")),
                                 dict(applied=Change(6)))):
            with self.subTest(i=i), self.assertRaises(ValueError):
                self.check(lambda c: replace(fixture(c), **bad) if c.periods == 2 else fixture(c),
                           run_id=str(i))
            self.assertEqual(self.results()[str(i)+"-cut2"], "FAILED")
            self.assertEqual(self.results()[str(i)+"-lag"], "PLANNED")

    def test_excluded_market_still_present(self):
        with self.assertRaises(ValueError):
            self.check(lambda c: replace(fixture(c), contributions={"a": 2, "b": 1}))
        self.assertEqual(self.results()["r-drop"], "FAILED")

    def test_missing_post_exclusion_attribution_is_unknown(self):
        self.check(lambda c: replace(fixture(c), contributions={}) if c.exclude else fixture(c))
        self.assertEqual(self.results()["r-drop"], "UNKNOWN")

    def test_mutable_history_cannot_erase_leak(self):
        shared = {"a": 0.0}

        def mutating(c):
            shared["a"] = c.periods
            if c.exclude:
                return fixture(c)
            return replace(fixture(c), decisions=(shared,) * c.periods)

        self.check(mutating)
        self.assertEqual(self.results()["r-cut2"], "REJECTED")

    def test_design_errors_before_registration(self):
        for bad in (dict(cuts=()), dict(cuts=(6,)), dict(cuts=(1, 1)), dict(cuts=(True,)),
                    dict(sessions=("b", "a")), dict(parameters=("x", "x")),
                    dict(floor=float("inf")), dict(version=""), dict(run_id=""),
                    dict(parameters="threshold")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check(**bad)
        self.assertFalse(self.db.rows())
