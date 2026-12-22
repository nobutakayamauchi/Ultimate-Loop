"""Synthetic sales only. Public case has the shape of the private roster."""
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.sales_review import WINDOW, prepare, review, updates

END = date(2026, 1, 22)
START = END - WINDOW


def product(key, repo, status="for_sale", **changes):
    return dict(dict(id=key, canonical_repo="org/" + repo, status=status,
                     currency="JPY", type="service", price=10000), **changes)


def report(key, start=START, end=END, **changes):
    row = dict(trial=key, source=key + "/" + start.isoformat(), complete=True,
               views=100, orders=0, gross=0, reversed=0, cost=0, repeat=0, lost=0,
               pending=0)
    row.update({"from": start.isoformat(), "until": end.isoformat()})
    return dict(row, **changes)


def observe(plan, key, **metrics):
    plan.update(channel="store", min_views=100, origin="SYNTHETIC")
    offer = plan["offers"][key]
    offer.update(trial=key, channel="store", start=START.isoformat(),
                 reports=[report(key, **metrics)])
    return offer


def retest(offer):
    offer["prior"] = dict(product=offer["trial"], trial="prior", channel="store",
                          currency="JPY", min_views=100, change="add demo",
                          start=(START - WINDOW).isoformat(), until=START.isoformat(),
                          reports=[report("prior", START - WINDOW, START)])
    return offer["prior"]


class SalesReview(unittest.TestCase):
    def setUp(self):
        self.products = [product("a", "a"), product("b", "b")]
        self.plan = prepare(self.products, ["org/a", "org/locked", "org/b"])
        self.plan["movable"] = ["org/a", "org/b"]
        self.a = observe(self.plan, "a")
        self.b = observe(self.plan, "b")
        self.row = self.a["reports"][0]

    def run_at(self, end=END):
        return review(self.products, self.plan, end)

    def action(self, end=END):
        return self.run_at(end)["products"][0]["action"]

    def test_portfolio_of_49(self):
        order = [f"org/r{i}" for i in range(49)]
        products = [product("a", "r0"), product("b", "r0")]
        for i in range(1, 5):
            status = "consultation_only" if i <= 2 else "consultation_required"
            products.append(product(str(i), f"r{i}", status))
        plan = prepare(products, order)
        plan.update(origin="RETROSPECTIVE", movable=order)
        result = review(products, plan, END)
        self.assertEqual(result["unmapped"], order[5:])
        self.assertEqual([p["action"] for p in result["products"]],
                         ["UNKNOWN"] * 2 + ["OUT_OF_SCOPE"] * 4)
        self.assertEqual(result["proposed"], order)
        self.assertFalse(result["next_work"])
        observe(plan, "a")
        observe(plan, "b", orders=2, repeat=1, gross=12000)
        result = review(products, plan, END)
        self.assertEqual([r["product"] for r in result["next_work"]], ["b"])
        self.assertEqual(result["proposed"], order)
        self.assertEqual(len(result["products"]), 6)

    def test_every_slot_can_lead_without_displacing_unmeasured_or_fixed_work(self):
        order = [f"org/r{i}" for i in range(49)]
        catalog = [product(str(i), f"r{i}") for i in range(49)]
        for first in range(49):
            plan = prepare(catalog, order)
            plan["movable"] = order.copy()
            for i in range(49):
                observe(plan, str(i), orders=1, gross=1000 + (first - i - 1) % 49)
            result = review(catalog, plan, END)
            self.assertEqual(result["proposed"][0], order[first])
            self.assertCountEqual(result["proposed"], order)
            self.assertEqual(result, review(catalog, plan, END))
            fixed = (first + 1) % 49
            plan["movable"].remove(order[fixed])
            plan["offers"][str(first)]["reports"][0]["complete"] = False
            result = review(catalog, plan, END)
            self.assertEqual(result["proposed"][first], order[first])
            self.assertEqual(result["proposed"][fixed], order[fixed])

    def test_boundary_and_stale(self):
        self.assertEqual(self.action(END - timedelta(days=1)), "OBSERVE")
        self.assertEqual(self.action(), "TEST_OFFER")
        self.assertEqual(self.action(END + timedelta(days=1)), "UNKNOWN")

    def test_daily_replay_excludes_both_edges(self):
        self.a["reports"] = [report("a", START + timedelta(days=i),
                                    START + timedelta(days=i+1), views=5,
                                    lost=int(i in (-1, 21))) for i in reversed(range(-1, 22))]
        self.assertEqual(self.action(), "TEST_OFFER")
        self.assertEqual(self.action(END + timedelta(days=1)), "REPAIR")
        del self.a["reports"][10]
        self.assertEqual(self.action(), "UNKNOWN")

    def test_overlap_gap_and_incomplete(self):
        self.a["reports"].append(report("a", START + timedelta(days=2), END))
        self.assertEqual(self.action(), "UNKNOWN")
        self.a["reports"] = [report("a", complete=False)]
        self.assertEqual(self.action(), "UNKNOWN")
        self.a["reports"] = [report("a", views=None)]
        self.assertEqual(self.action(), "UNKNOWN")
        self.a["reports"] = [report("a", START + timedelta(days=1), END)]
        self.assertEqual(self.action(), "UNKNOWN")

    def test_min_views_and_pending(self):
        self.row.update(views=99)
        self.assertEqual(self.action(), "TEST_CHANNEL")
        self.assertNotIn("org/a", [x["repo"] for x in self.run_at()["next_work"]])
        self.row.update(views=100, pending=1)
        self.assertEqual(self.action(), "FOLLOW_UP")
        self.assertEqual(self.run_at()["held"], ["org/a"])

    def test_pause_needs_second_independent_test(self):
        self.assertEqual(self.action(), "TEST_OFFER")
        prior = retest(self.a)
        self.assertEqual(self.action(), "REVIEW_PAUSE")
        prior["reports"][0]["views"] = 99
        self.assertEqual(self.action(), "TEST_OFFER")
        prior["reports"][0].update(views=100, orders=1, gross=200)
        self.assertEqual(self.action(), "TEST_OFFER")
        prior["until"] = END.isoformat()
        self.assertEqual(self.action(), "CONFLICT")

    def test_cross_channel_or_wrong_retest_scope(self):
        for k, v in (("channel", "other"), ("currency", "USD"),
                     ("product", "b"), ("min_views", 1)):
            prior = retest(self.a)
            prior[k] = v
            self.assertEqual(self.action(), "CONFLICT")
        self.a["channel"] = "other"
        with self.assertRaises(ValueError):
            self.run_at()

    def test_reversed_cost_and_churn(self):
        self.row.update(orders=2, gross=100, cost=100, repeat=1)
        self.assertEqual(self.action(), "REVIEW_COST")
        self.row.update(reversed=100)
        self.assertEqual(self.action(), "REPAIR")
        self.assertEqual(self.run_at()["products"][0]["net"], -100)
        self.row.update(lost=1, reversed=0, cost=0)
        self.assertEqual(self.action(), "REPAIR")
        self.row.update(lost=0, repeat=0)
        self.assertEqual(self.action(), "VALIDATE")

    def test_reprioritize_after_corrections_and_keep_fixed_slots(self):
        self.assertFalse(self.run_at()["changed"])
        self.row.update(orders=1, gross=10000)
        self.b["reports"][0].update(orders=2, gross=5000, repeat=1)
        before = deepcopy(self.plan)
        result = self.run_at()
        self.assertEqual(result["proposed"], ["org/b", "org/locked", "org/a"])
        self.assertEqual(result["next_work"][0]["action"], "REINVEST")
        self.assertEqual(result, self.run_at())
        self.assertEqual(before, self.plan)
        self.row["reversed"] = 10000
        self.assertEqual(self.run_at()["proposed"], self.plan["order"])
        self.assertEqual(self.action(), "REPAIR")

    def test_same_tier_uses_net_ties_stable(self):
        self.row.update(orders=1, gross=200, cost=150)
        other = self.b["reports"][0]
        other.update(orders=1, gross=100)
        self.assertEqual(self.run_at()["proposed"][0], "org/b")
        other.update(cost=50)
        self.assertFalse(self.run_at()["changed"])

    def test_incompatible_and_protected_slots(self):
        for changes in (dict(type="software"), dict(currency="USD")):
            catalog = [self.products[0], dict(self.products[1], **changes)]
            plan = prepare(catalog, self.plan["order"])
            plan["movable"] = plan["order"]
            observe(plan, "a")
            observe(plan, "b", orders=1, gross=100)
            self.assertFalse(review(catalog, plan, END)["changed"])
        self.plan["movable"] = ["org/b"]
        observe(self.plan, "b", orders=1, gross=100)
        self.assertFalse(self.run_at()["changed"])

    def test_offer_change_invalidates_old_sales(self):
        self.products[0]["price"] = 1
        self.assertEqual(self.action(), "CONFLICT")
        self.products[0]["status"] = "paused"
        self.assertEqual(self.action(), "OUT_OF_SCOPE")

    def test_bad_metrics_cannot_promote(self):
        for changes in (dict(orders=True), dict(orders=1), dict(views=-1), dict(repeat=1),
                        dict(gross=1.5), dict(gross=1), dict(cost=0.1)):
            self.a["reports"] = [report("a", **changes)]
            with self.assertRaises(ValueError):
                self.run_at()

    def test_duplicate_identity_and_reused_evidence(self):
        with self.assertRaises(ValueError):
            prepare(self.products, ["org/a", "org/b", "ORG/B"])
        with self.assertRaises(ValueError):
            prepare(self.products + [self.products[0]], self.plan["order"])
        with self.assertRaises(ValueError):
            prepare(self.products, ["org/b"])
        self.row["trial"] = "b"
        with self.assertRaises(ValueError):
            self.run_at()
        self.row.update(trial="a", source=self.b["reports"][0]["source"])
        with self.assertRaises(ValueError):
            self.run_at()

    def test_contradictory_report_tags_or_ambiguous_sources_are_rejected(self):
        row = self.b["reports"][0]
        row.update(orders=1, repeat=1, gross=8000)
        for field, value in (("product", "a"), ("channel", "other"),
                             ("currency", "USD"), ("origin", "SYNTHETIC")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.b["reports"] = [dict(row, **{field: value})]
                self.run_at()
        self.b["reports"] = [dict(row, source=self.row["source"] + " ")]
        with self.assertRaises(ValueError):
            self.run_at()
        self.b["reports"] = [row]
        self.assertEqual(self.run_at()["proposed"][0], "org/b")

    def test_intervening_late_sale_or_gap_blocks_pause(self):
        prior = retest(self.a)
        late = START - timedelta(days=1)
        prior.update(start=(late-WINDOW).isoformat(), until=late.isoformat(),
                     reports=[report("prior", late-WINDOW, late),
                              report("prior", late, START, orders=1, gross=500)])
        self.assertEqual(self.action(), "CONFLICT")
        prior["reports"].pop()
        self.assertEqual(self.action(), "TEST_OFFER")

    def test_repair_stays_visible_with_an_open_case_without_reordering(self):
        self.b["reports"][0].update(reversed=1000, pending=1)
        result = self.run_at()
        self.assertEqual(result["next_work"][-1]["action"], "REPAIR")
        self.assertIn("org/b", result["held"])
        self.assertFalse(result["changed"])

    def test_late_zero_tail_cannot_turn_a_sale_into_a_failed_retest(self):
        retest(self.a)
        self.a["reports"] = [report("a", START, START + timedelta(days=1), orders=1, gross=100),
                             report("a", START + timedelta(days=1), END + timedelta(days=1))]
        self.assertEqual(self.action(END + timedelta(days=1)), "TEST_OFFER")

    def test_resolved_pending_is_not_counted_twice(self):
        mid = START + timedelta(days=10)
        self.a["reports"] = [report("a", START, mid, pending=1),
                             report("a", mid, END, orders=1, gross=100)]
        self.assertEqual(self.action(), "VALIDATE")

    def test_shared_repo_does_not_move_on_partial_evidence(self):
        self.products.append(product("c", "a"))
        observe(self.plan, "b", orders=1, gross=100)
        self.assertFalse(self.run_at()["changed"])
        self.assertIn("org/a", self.run_at()["held"])

    @patch("scripts.sales_review.time.sleep")
    @patch("scripts.sales_review.today", return_value=END)
    def test_watch_updates_on_sales_correction_day_change_and_bad_input(self, today, sleep):
        with tempfile.TemporaryDirectory() as root:
            catalog, plan = (Path(root) / name for name in ("products", "input"))
            catalog.write_text(json.dumps(self.products))
            plan.write_text(json.dumps(self.plan))
            stream = updates(catalog, plan)
            self.assertIsNone(next(stream)["proposed"])  # refuse a simulated feed
            self.plan["origin"] = "LIVE"
            plan.write_text(json.dumps(self.plan))
            self.assertFalse(next(stream)["changed"])
            self.b["reports"][0].update(orders=2, gross=100, repeat=1)
            plan.write_text(json.dumps(self.plan))
            self.assertEqual(next(stream)["proposed"][0], "org/b")
            plan.write_text("{")
            self.assertIsNone(next(stream)["proposed"])
            plan.write_text(json.dumps(self.plan))
            self.assertEqual(next(stream)["proposed"][0], "org/b")
            today.return_value = END + timedelta(days=1)
            self.assertFalse(next(stream)["next_work"])
            sleep.assert_called_with(60)

    def test_cli_template_review_and_duplicate_keys(self):
        script = Path(__file__).resolve().parents[1] / "scripts/sales_review.py"
        with tempfile.TemporaryDirectory() as root:
            catalog, plan = (Path(root) / name for name in ("products", "input"))
            catalog.write_text(json.dumps(self.products))
            plan.write_text(json.dumps(self.plan["order"]))
            command = [sys.executable, "-B", str(script), str(catalog), str(plan)]
            draft = json.loads(subprocess.check_output(command + ["--prepare"]))
            self.assertEqual(draft["movable"], [])
            self.assertIsNone(draft["offers"]["a"]["start"])
            plan.write_text(json.dumps(self.plan))
            got = json.loads(subprocess.check_output(command + ["--as-of", END.isoformat()]))
            self.assertEqual(got, self.run_at())
            plan.write_text('{"orders":0,"orders":1}')
            proc = subprocess.run(command, capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(proc.stdout)
