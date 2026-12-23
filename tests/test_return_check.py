from importlib.util import find_spec
import unittest
from unittest.mock import patch

from scripts.return_check import check_returns


DAYS = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
ZERO = dict.fromkeys(DAYS, 0.)


def check(values, cash=ZERO):
    return check_returns(DAYS, dict(zip(DAYS, values)), cash)


class Inputs(unittest.TestCase):
    def test_bad_dates_gaps_and_nonfinite(self):
        for days in (DAYS[::-1], DAYS + DAYS[-1:], DAYS + ["2024-02-31"]):
            with self.assertRaises(ValueError):
                check_returns(days, ZERO, ZERO)
        for series in (dict.fromkeys(DAYS[1:], 0.), dict(reversed(ZERO.items())),
                       *(ZERO | {DAYS[0]: x} for x in (-1., True, float("inf"), float("nan")))):
            with self.assertRaises(ValueError):
                check_returns(DAYS, series, series)


@unittest.skipUnless(find_spec("quantstats"), "optional QuantStats")
class Metrics(unittest.TestCase):
    def test_same_mean_and_terminal_value_different_peaks(self):
        for path, loss in (([.1, -.1, .1, -.1], .109), ([.1, .1, -.1, -.1], .19),
                           ([-.1, .1, -.1, .1], .109)):
            result = check(path)
            self.assertAlmostEqual(result["max_drawdown"], loss)
            self.assertAlmostEqual(result["sharpe"], 0.)

    def test_initial_loss_constant_excess_and_asymmetric_cash(self):
        self.assertAlmostEqual(check([-.1, .2, 0., 0.])["max_drawdown"], .1)
        fixed = check([-.05] * 4)
        self.assertIsNone(fixed["sharpe"])
        self.assertAlmostEqual(fixed["max_drawdown"], 1 - .95**4)
        result = check([0., .01, .02, .03], dict(zip(DAYS, [0., .01, .02, .01])))
        self.assertAlmostEqual(result["sharpe"], .5)
        self.assertAlmostEqual(result["max_drawdown"], 0.)

    def test_large_positive_returns_do_not_become_prices(self):
        self.assertAlmostEqual(check([0., 0., 0., 2.])["sharpe"], .5)

    def test_mismatch_is_not_a_pass(self):
        for metric in ["sharpe", "max_drawdown"]:
            with patch("quantstats.stats." + metric, return_value=.9):
                with self.assertRaisesRegex(ValueError, metric):
                    check([-.1, .2, .1, 0.])
        self.assertAlmostEqual(check([-.1, .2, .1, 0.])["max_drawdown"], .1)
