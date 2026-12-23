"""Synthetic fill journals. No vendor data or live execution."""
from dataclasses import replace
import unittest

from scripts.trade_audit import Fill, audit_best


def order(day, qty, price, reported, ticker="A"):
    return Fill(ticker + str(day), ticker, f"2001-01-0{day-1}", f"2001-01-0{day}",
                qty, price, abs(qty), reported, price)


BUY = order(2, 2, 10, 0)
SELL = order(3, -2, 17, 10)


class BestTradeTests(unittest.TestCase):
    def test_weighted_basis_partial_close_flip_and_tied_short_cover(self):
        # Average entry 12, first net sale 17, flip at 16, net cover 11.
        fills = [BUY, order(3, 2, 12, 0), order(4, -2, 18, 10),
                 order(5, -4, 17, 8), order(6, 2, 10, 10)]
        result = audit_best(fills)
        self.assertEqual(result, dict(status="RETAINED", best=["A4", "A6"], pnl=10,
                                      issues=[], missing=[]))
        fills[-1] = replace(fills[-1], quote=11)
        self.assertEqual(audit_best(fills)["issues"], ["A6: quote mismatch"])

    def test_reported_winner_cannot_control_ranking(self):
        fills = [BUY, order(2, -1, 10, 0, "B"), SELL, order(3, 1, 11, 100, "B")]
        result = audit_best(fills)
        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["best"], ["A3"])
        self.assertEqual(result["issues"], ["B3: gain mismatch"])

    def test_same_session_and_future_signals_on_either_leg(self):
        for fills in ([replace(BUY, signal=BUY.date), SELL],
                      [BUY, replace(SELL, signal="2001-01-04")]):
            self.assertEqual(audit_best(fills)["status"], "REJECTED")
        self.assertEqual(audit_best([BUY, SELL])["status"], "RETAINED")

    def test_wrong_price_or_fee_even_without_complete_quotes(self):
        for change in (dict(price=11), dict(quote=11), dict(fee=3)):
            result = audit_best([replace(BUY, **change), replace(SELL, quote=None)])
            self.assertEqual(result["status"], "REJECTED")

    def test_missing_evidence_and_unfinished_positions(self):
        for fills in ([], [BUY, replace(SELL, reported=None)], [replace(BUY, signal=None), SELL],
                      [replace(BUY, quote=None), SELL], [BUY, SELL, order(4, 1, 10, 0)],
                      [BUY, order(3, -2, 11, -2)]):
            self.assertEqual(audit_best(fills)["status"], "UNKNOWN")

    def test_currency_roundoff_is_not_a_win(self):
        result = audit_best([BUY, order(3, -2, 12.001, 0)], tolerance=.01)
        self.assertIsNone(result["pnl"])
        self.assertEqual(result["best"], [])
        self.assertEqual(result["status"], "UNKNOWN")

    def test_invalid_journals_are_not_silently_sorted_or_skipped(self):
        for change in (dict(qty=0), dict(price=-1), dict(fee=-1), dict(price=float("nan")),
                       dict(quote=float("inf")), dict(reported=True), dict(id=BUY.id),
                       dict(date="2001-13-03"), dict(signal="20010102")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit_best([BUY, replace(SELL, **change)])
        with self.assertRaises(ValueError):
            audit_best([SELL, BUY])
        with self.assertRaises(ValueError):
            audit_best([BUY, SELL], tolerance=-1)

    def test_two_second_lookahead_vs_offset_equivalent_earlier_signal(self):
        buy = replace(BUY, signal="2024-03-05T10:00:00Z", date="2024-03-05T09:59:58Z")
        sale = replace(SELL, signal="2024-03-05T10:00:10+00:00", date="2024-03-05T11:00:11+01:00")
        self.assertEqual(audit_best([buy, sale])["status"], "REJECTED")
        buy = replace(buy, signal="2024-03-05T18:59:57+09:00")
        self.assertEqual(audit_best([buy, sale])["status"], "RETAINED")
        for signal in [BUY.signal, "2024-03-05T09:59:57", "2024-03-05T09:59:57.9999999Z"]:
            with self.assertRaises(ValueError):
                audit_best([replace(buy, signal=signal), sale])

    def test_matching_report_does_not_excuse_wrong_fee(self):
        result = audit_best([BUY, SELL], fee_rate=.1)
        self.assertEqual(result["issues"], ["A3: fee mismatch"])
        self.assertEqual(result["status"], "REJECTED")
        with self.assertRaises(ValueError):
            audit_best([BUY, SELL], fee_rate=-.01)

    def test_currency_tolerance_cannot_hide_a_real_position(self):
        tiny = replace(order(4, 1e-5, .01, 0), fee=0)
        result = audit_best([BUY, SELL, tiny])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIn("unliquidated inventory", result["missing"])

    def test_decimal_round_trip_then_short_is_not_a_phantom_close(self):
        fills = [order(2, .1, 10, None), order(3, .2, 10, None),
                 order(4, -.3, 20, 2.4), order(5, -1, 20, None),
                 order(6, 1, 10, 8)]
        result = audit_best(fills)
        self.assertEqual(result["status"], "RETAINED")
        self.assertEqual(result["best"], ["A6"])
        self.assertEqual(result["pnl"], 8)

    def test_rounded_journal_needs_both_precision_and_separate_flat_book(self):
        fills = [replace(BUY, qty=2.00000000001), SELL]
        options = dict(quantity_digits=12, closing_gross=0)
        self.assertEqual(audit_best(fills)["status"], "UNKNOWN")
        result = audit_best(fills, **options)
        self.assertEqual(result["status"], "RETAINED")
        self.assertEqual(result["residual_qty"], {"A": 1e-11})
        for book in (fills, [BUY, SELL]):
            opened = audit_best(book, quantity_digits=12, closing_gross=.001)
            self.assertEqual(opened["status"], "UNKNOWN")
        self.assertEqual(audit_best([replace(BUY, qty=2.00000000002), SELL],
                                    **options)["status"], "UNKNOWN")
        for invalid in [dict(quantity_digits=12), dict(closing_gross=0),
                        dict(quantity_digits=10, closing_gross=0),
                        dict(quantity_digits=12, closing_gross=False)]:
            with self.assertRaises(ValueError):
                audit_best(fills, **invalid)

    def test_large_rounding_interval_does_not_erase_material_position(self):
        fills = [replace(BUY, qty=2.001, fee=0), replace(SELL, fee=0, reported=14)]
        result = audit_best(fills, quantity_digits=4, closing_gross=0)
        self.assertEqual(result["status"], "UNKNOWN")

    def test_terminal_evidence_does_not_resolve_an_intermediate_close(self):
        third = .333333333333
        fills = [order(2, third, 10, None), order(3, third, 10, None),
                 order(4, -.666666666667, 15, 2), order(5, 1, 12, None),
                 order(6, -1, 18, 4)]
        result = audit_best(fills, quantity_digits=12, closing_gross=0)
        self.assertIn("A5: realized gain", result["missing"])
        self.assertEqual(result["status"], "UNKNOWN")
