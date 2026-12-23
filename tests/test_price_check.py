from importlib.util import find_spec
import unittest

from scripts.price_check import bars


@unittest.skipUnless(find_spec("openbb_core"), "optional OpenBB core")
class Prices(unittest.TestCase):
    def test_two_inputs_same_units_and_calendar(self):
        day = "2025-01-02"
        row = dict(date=day, open=100, high=102, low=99, close=101)
        for kind in ("equity", "etf"):
            def checked(*rows):
                return bars([day], rows, kind=kind)

            self.assertEqual(checked(row), {day: (100, 102, 99, 101)})
            self.assertEqual(checked(row), checked(row | {"close": "101.0"}))
            self.assertNotEqual(checked(row), checked(row | {"close": 100}))
            for invalid in ([], [row, row], [row | {"date": "2025-01-03"}],
                            [row | {"open": True}], [row | {"low": 103}],
                            [row | {"high": float("inf")}], [row | {"low": 0}],
                            [row | {"close": 0}], [row | {"high": None}]):
                with self.subTest(rows=invalid), self.assertRaises(ValueError):
                    checked(*invalid)
