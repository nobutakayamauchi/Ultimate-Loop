from dataclasses import replace
import unittest

from scripts.price_evidence import PriceRevision, daily_evidence, fx_evidence, price_as_of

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


class PointInTime(unittest.TestCase):
    first = PriceRevision("FX", "2024-05-01T09:00:00+09:00", "2024-05-01T00:01:00Z",
                          "2024-05-01T00:02:00Z", 150.)
    correction = replace(first, released_at="2024-05-01T00:30:00Z",
                         recorded_at="2024-05-01T02:00:00Z", price=151.)

    def read(self, *rows, decision="2024-05-01T10:00:00+09:00"):
        return price_as_of(rows, series="FX", observed_at="2024-05-01T00:00:00Z",
                           decision_at=decision)

    def test_correction_requires_publication_and_receipt(self):
        for rows in ((self.first, self.correction), (self.correction, self.first)):
            self.assertEqual(self.read(*rows), self.first)
            self.assertEqual(self.read(*rows, decision="2024-05-01T03:00:00Z"), self.correction)
        late = replace(self.first, recorded_at="2024-05-01T02:30:00Z")
        self.assertEqual(self.read(self.correction, late, decision="2024-05-01T03:00:00Z"),
                         self.correction)

    def test_no_implicit_carry_or_cross_series_and_no_equal_time(self):
        same = replace(self.first, recorded_at="2024-05-01T01:00:00Z")
        early = replace(same, recorded_at="2024-05-01T00:59:59.999999Z")
        self.assertIsNone(self.read(same, replace(early, series="USD"),
                                    replace(early, observed_at="2024-04-30T00:00:00Z")))
        self.assertEqual(self.read(early), early)
        self.assertIsNone(self.read(self.correction))

    def test_hidden_correction_cannot_change_an_earlier_lookup(self):
        # Even a defective later revision must not break a historical replay.
        bad = replace(self.correction, price=float("nan"))
        self.assertEqual(self.read(self.first, bad), self.first)
        with self.assertRaises(ValueError):
            self.read(self.first, bad, decision="2024-05-01T03:00:00Z")

    def test_ambiguous_and_malformed_revisions_fail_closed(self):
        with self.assertRaises(ValueError):
            self.read(self.first, replace(self.first, released_at="2024-05-01T09:01:00+09:00",
                                          price=160.))
        for changes in (dict(recorded_at="2024-05-01T00:02:00"), dict(released_at=None),
                        dict(recorded_at="2024-05-01T00:00:01Z"), dict(price=False),
                        dict(released_at="2024-04-30T23:59:59Z"), dict(price=0)):
            with self.assertRaises(ValueError):
                self.read(replace(self.first, **changes))
