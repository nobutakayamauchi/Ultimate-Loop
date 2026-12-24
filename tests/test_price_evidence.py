import unittest

from scripts.price_evidence import daily_evidence, fx_evidence

D = "2024-05-01"
LATER = "2024-05-02"
BAR = {D: (10, 12, 9, 11)}
FIX = {D: (4, LATER)}


class PriceEvidence(unittest.TestCase):
    def test_prices_never_certify_execution_or_infer_daily_path(self):
        self.assertEqual(daily_evidence(D, 10, BAR), "OPEN_PRICE_ONLY")
        for p in (9, 10.2, 11, 12):
            self.assertEqual(daily_evidence(D, p, BAR), "RANGE_ONLY")
        for p in (8.99999, 12.00001):
            self.assertEqual(daily_evidence(D, p, BAR), "OUTSIDE_RANGE")
            self.assertEqual(daily_evidence(D, p, BAR, tolerance=.0001), "RANGE_ONLY")
        self.assertEqual(daily_evidence(LATER, 10, BAR), "MISSING_BAR")

    def test_direction_timing_and_no_implicit_carry(self):
        self.assertEqual(fx_evidence(D, .25, FIX, inverse=True), "MATCH_LATER_RELEASE")
        self.assertEqual(fx_evidence(D, .25, FIX, inverse=False), "PRICE_MISMATCH")
        self.assertEqual(fx_evidence(D, 4, FIX, inverse=False), "MATCH_LATER_RELEASE")
        self.assertEqual(fx_evidence(LATER, 4, FIX, inverse=False), "MISSING_FIXING")
        for released in (None, D):
            self.assertEqual(fx_evidence(D, .25001, {D: (4, released)}, inverse=True,
                                         tolerance=.0001), "MATCH_TIMING_UNKNOWN")

    def test_invalid_evidence_fails_closed(self):
        for value in (0, -1, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                fx_evidence(D, 1, {D: (value, None)}, inverse=True)
            with self.assertRaises(ValueError):
                daily_evidence(D, value, {})
        for call in (
            lambda: daily_evidence(D, 10, {D: (10, 9, 8, 9)}),
            lambda: daily_evidence(D, 10, {D: (10, 11, 8, 12)}),
            lambda: daily_evidence(D, 10, BAR, tolerance=-1),
            lambda: fx_evidence(D, 4, FIX, inverse=1),
            lambda: fx_evidence(D, 4, FIX, inverse=True, tolerance=float("inf")),
            lambda: fx_evidence(D, 4, {D: (4, "2024-04-30")}, inverse=False),
            lambda: fx_evidence(D, 4, {D: (5e-324, None)}, inverse=True),
            lambda: daily_evidence("2024-02-31", 10, BAR),
        ):
            with self.assertRaises(ValueError):
                call()
