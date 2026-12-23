"""Synthetic, already cash-adjusted net returns."""
import unittest

from scripts.deflated_sharpe import deflated_sharpe


DAYS = [f"2024-01-{i:02}" for i in range(1, 9)]
IDS = ["A", "B", "C"]
DATA = {
    "A": dict(zip(DAYS, [-.01, .02, -.03, .05, .01, -.02, .04, 0])),
    "B": dict(zip(DAYS, [.01, -.04, -.01, .03, .02, .01, -.08, 0])),
    "C": dict(zip(DAYS, [.02, .01, .03, 0, -.04, .01, 0, 0])),
}


class DeflatedSharpeTests(unittest.TestCase):
    def test_aligned_family_includes_loser(self):
        # Reference: NumPy std(ddof=1) for both dispersions, scipy.stats
        # skew, kurtosis(fisher=False), norm.ppf and norm.cdf in eq. (2).
        rows = deflated_sharpe(IDS, DATA, independent_trials=3)
        self.assertEqual(list(rows), IDS)
        self.assertAlmostEqual(rows["A"]["sharpe"], .26635680195171657)
        self.assertAlmostEqual(rows["A"]["benchmark"], .2154568000437632)
        self.assertAlmostEqual(rows["B"]["skew"], -1.068841247511366)
        self.assertAlmostEqual(rows["B"]["kurtosis"], 3.0084206754456684)
        for key, ref in zip(IDS, [.5548530140302297, .10545858926667018, .46753648026686045]):
            self.assertAlmostEqual(rows[key]["dsr"], ref, places=12)
            self.assertEqual(rows[key]["n"], 8)
            self.assertEqual(rows[key]["family_size"], 3)

    def test_fixed_spread_sensitivity_includes_psr_control(self):
        psr, corr, full, wide = [deflated_sharpe(IDS, DATA, independent_trials=n)["A"]
                                 for n in (1, 2, 3, 100)]
        self.assertEqual(psr["benchmark"], 0)
        self.assertTrue(psr["dsr"] > corr["dsr"] > full["dsr"] > wide["dsr"])
        self.assertAlmostEqual(wide["dsr"], .15606895076270116)
        self.assertTrue(wide["extrapolated"])
        self.assertFalse(full["extrapolated"])

    def test_missing_extra_duplicate_or_constant(self):
        for ids, data in ((IDS, {"A": DATA["A"], "C": DATA["C"]}),
                          (IDS[:-1], DATA), (IDS + ["B"], DATA),
                          (IDS, dict(DATA, B=dict.fromkeys(DAYS, 0))),
                          (IDS, dict.fromkeys(IDS, DATA["C"]))):
            with self.assertRaises(ValueError):
                deflated_sharpe(ids, data, independent_trials=3)

    def test_reject_bad_observations_and_calendar(self):
        invalid = [dict(reversed(DATA["A"].items())), dict.fromkeys(DAYS[:3], 1),
                   dict(DATA["A"], **{"2024-01-09": 1}),
                   {**DATA["A"], "2024-02-31": 1}]
        for value in [True, "0", float("nan"), float("inf")]:
            invalid.append({**DATA["A"], DAYS[2]: value})
        for series in invalid:
            with self.assertRaises(ValueError):
                deflated_sharpe(IDS, dict(DATA, A=series), independent_trials=3)
        for n in (True, 0, -1, 2.5, None):
            with self.assertRaises(ValueError):
                deflated_sharpe(IDS, DATA, independent_trials=n)

    def test_one_trial_is_psr_only(self):
        single = {"A": DATA["A"]}
        self.assertEqual(deflated_sharpe(["A"], single, independent_trials=1)["A"]["benchmark"], 0)
        with self.assertRaisesRegex(ValueError, "multiple"):
            deflated_sharpe(["A"], single, independent_trials=2)
