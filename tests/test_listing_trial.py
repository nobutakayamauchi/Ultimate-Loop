"""All counts and IDs here are synthetic."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.listing_trial import report


def example():
    plan = dict(schema="listing-plan/v1", product="axis", channel="coconala",
                price_jpy=10000, trial="demo-v1", arms=[
                    dict(variant="A", creative="a"*64, start="2020-12-28", end="2021-01-04"),
                    dict(variant="B", creative="b"*64, start="2021-01-04", end="2021-01-11")])
    counts = dict(plan, schema="listing-counts/v1", arms=[
        dict(plan["arms"][0], verified=True, impressions=1000, views=100, inquiries=10, orders=4),
        dict(plan["arms"][1], verified=True, impressions=2000, views=400, inquiries=8, orders=10)])
    return plan, counts


class ListingTrial(unittest.TestCase):
    def test_more_views_can_mean_fewer_inquiries(self):
        result = report(*example(), today=date(2021, 1, 11))
        self.assertEqual(result["status"], "OBSERVATION_ONLY")
        self.assertEqual(result["reasons"], [])
        self.assertNotIn("winner", result)
        self.assertEqual(result["arms"][0]["rates"]["views_per_impression"], .10)
        expected = {"views_per_impression": 10, "inquiries_per_view": -8,
                    "inquiries_per_impression": -.6, "orders_per_view": -1.5,
                    "orders_per_impression": .1}
        self.assertEqual(result["delta_pp"].keys(), expected.keys())
        for key, value in expected.items():
            self.assertAlmostEqual(result["delta_pp"][key], value)

    def test_longer_window_another_market_and_third_option(self):
        for last, switch in (("2021-01-25", "2021-01-11"), ("2021-02-08", "2021-01-18")):
            plan, counts = example()
            for data in (plan, counts):
                data["channel"] = "lancers"
                data["arms"][0]["end"] = switch
                data["arms"][1].update(variant="C", start=switch, end=last)
            out = report(plan, counts)
            self.assertEqual(out["status"], "OBSERVATION_ONLY")
            self.assertEqual(out["arms"][1]["variant"], "C")

    def test_unknown_zero_and_impossible_ratios(self):
        plan, counts = example()
        b = counts["arms"][1]
        b.update(impressions=None, orders=0)
        del b["inquiries"]
        result = report(plan, counts)
        self.assertEqual(result["status"], "HOLD")
        rates = result["arms"][1]["rates"]
        self.assertIsNone(rates["views_per_impression"])
        self.assertIsNone(rates["inquiries_per_view"])
        self.assertEqual(rates["orders_per_view"], 0)
        self.assertTrue(all(x is None for x in result["delta_pp"].values()))
        for values in (dict(views=99, impressions=98), dict(inquiries=401),
                       dict(orders=401), dict(views=None, impressions=4, orders=5)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                p, c = example()
                c["arms"][1].update(values)
                report(p, c)

    def test_screen_without_promoting_a_win(self):
        for changes, reason in ((dict(verified=False), "unverified"),
                                (dict(impressions=99, views=30), "low_impressions"),
                                (dict(views=19), "low_views"),
                                (dict(impressions=0, views=0, inquiries=0, orders=0), "low_views")):
            plan, counts = example()
            counts["arms"][0].update(changes)
            result = report(plan, counts)
            self.assertIn("A:" + reason, result["reasons"])
            self.assertTrue(all(x is None for x in result["delta_pp"].values()))
            if reason == "unverified" or changes.get("views") == 0:
                self.assertTrue(all(x is None for x in result["arms"][0]["rates"].values()))

    def test_end_day_is_excluded(self):
        result = report(*example(), today=date(2021, 1, 10))
        self.assertEqual(result["reasons"], ["B:period_open"])
        self.assertIsNone(result["arms"][1]["rates"]["inquiries_per_view"])
        self.assertIsNone(result["delta_pp"]["orders_per_view"])

    def test_reject_mixed_inputs(self):
        for key, wrong in (("channel", "lancers"), ("trial", "another"), ("product", "other"),
                           ("price_jpy", 9000), ("price_jpy", 10000.0), ("schema", "listing-plan/v1"),
                           ("variant", "C"), ("creative", "c"*64), ("start", "2021-01-03"),
                           ("end", "2021-01-12"), ("verified", 1), ("customer", "no")):
            plan, counts = example()
            target = counts if key in counts else counts["arms"][1]
            target[key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                report(plan, counts)

    def test_reject_bad_plans_even_if_counts_match(self):
        for key, wrong in (("channel", "bad id"), ("trial", ""), ("product", None),
                           ("price_jpy", True), ("price_jpy", 0), ("variant", "A"),
                           ("creative", "a"*64), ("creative", "z"*64), ("start", "2021-01-03"),
                           ("start", "2021-01-05"), ("end", "2021-01-18"), ("end", "20210111")):
            plan, counts = example()
            for data in (plan, counts):
                target = data if key in data else data["arms"][1]
                target[key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                report(plan, counts)
        for size in (0, 1, 3):
            p, c = example()
            for data in (p, c):
                data["arms"] = (data["arms"] * 2)[:size]
            with self.assertRaises(ValueError):
                report(p, c)

    def test_reject_bad_numbers(self):
        for value in (True, -1, 1.0, "1", 2**53, float("nan"), float("inf")):
            p, c = example()
            c["arms"][0]["impressions"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                report(p, c)

    def test_cli_keeps_inputs_and_rejects_duplicate_fields(self):
        plan, counts = map(json.dumps, example())
        script = Path(__file__).resolve().parents[1] / "scripts" / "listing_trial.py"
        with tempfile.TemporaryDirectory() as directory:
            p, c = Path(directory) / "p.json", Path(directory) / "c.json"
            p.write_text(plan)
            c.write_text(counts)
            cmd = [sys.executable, "-B", str(script), str(p), str(c)]
            out = subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(json.loads(out.stdout)["status"], "OBSERVATION_ONLY")
            self.assertEqual((p.read_text(), c.read_text()), (plan, counts))
            c.write_text(counts.replace('"orders": 4', '"orders": 5, "orders": 4'))
            bad = subprocess.run(cmd, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(bad.stdout, b"")
            self.assertIn(b"duplicate field", bad.stderr)
