from importlib.util import find_spec
import unittest

from scripts.nav_replay import replay_nav


@unittest.skipUnless(find_spec("vectorbt"), "optional vectorbt")
class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.days = ("2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09")
        self.opens = dict(zip(self.days, [dict(A=a, B=b) for a, b in
                                         [(5, 9), (10, 10), (20, 12), (18, 11)]]))
        self.closes = dict(zip(self.days, [dict(B=b, A=a) for a, b in
                                          [(6, 10), (8, 11), (19, 10), (17, 13)]]))
        self.orders = dict(zip(self.days, [dict(B=9), dict(A=5, B=-9), dict(A=-5), {}]))
        self.nav = dict(zip(self.days, [100, 108.1, 110.02, 104.12]))

    def replay(self, rate=.01):
        return replay_nav(self.days, self.opens, self.closes, self.orders, self.nav,
                          cash=100, fee_rate=rate)

    def test_sells_fund_buys_with_prior_close_signals(self):
        self.assertEqual(self.replay()["differences"], {})
        self.assertTrue(self.replay(0)["differences"])
        self.nav[self.days[1]] += 1
        result = self.replay()
        self.assertEqual(list(result["differences"]), [self.days[1]])
        self.assertAlmostEqual(result["nav"][self.days[1]], 108.1)

    def test_no_partial_fills_or_shorts(self):
        self.orders = {d: {} for d in self.days}
        for order in [dict(B=10), dict(A=5, B=5), dict(A=-1), dict(C=1)]:
            with self.subTest(order=order), self.assertRaises(ValueError):
                self.orders[self.days[0]] = order
                self.replay()

        self.orders[self.days[0]] = dict(B=1)
        self.orders[self.days[1]] = dict(B=-2)
        with self.assertRaises(ValueError):
            self.replay()

    def test_idle_and_single_asset(self):
        prices = {d: {"A": 10} for d in self.days}
        orders = {d: {} for d in self.days}
        nav = dict.fromkeys(self.days, 100)
        self.assertEqual(replay_nav(self.days, prices, prices, orders, nav,
                                    cash=100, fee_rate=0)["nav"], nav)

    def test_incomplete_inputs(self):
        for table, row in [(self.opens, dict(A=1)), (self.closes, dict(A=1, B=0)),
                           (self.orders, dict(B=1)), (self.nav, float("nan"))]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                old = table[self.days[-1]]
                table[self.days[-1]] = row
                try:
                    self.replay()
                finally:
                    table[self.days[-1]] = old
        self.nav.pop(self.days[0])
        with self.assertRaises(ValueError):
            self.replay()

    def test_shared_gap_does_not_shift_the_execution_session(self):
        for table in (self.opens, self.closes, self.orders, self.nav):
            table.pop(self.days[1])
        with self.assertRaisesRegex(ValueError, "session maps"):
            self.replay()
