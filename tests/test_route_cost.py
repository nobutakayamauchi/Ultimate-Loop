import hashlib
from itertools import product
import json
import unittest

from scripts.route_cost import assess, compare, workspace_mcp
from scripts.trials import Ledger


BASIS = hashlib.sha256(b"synthetic-inbox-v1/5min/2027-04-01/2000000").hexdigest()
COMMON = dict(basis=BASIS, permitted=True, equivalent=True, fresh=True)
GMAIL = dict(COMMON, adapter="mail.search", day="2027-04-01", tier="standard", product="gmail",
             calls={"search_threads": 288}, used=0)
OTHER = dict(COMMON, adapter="other.source", units=1, cost_microusd=0, quota_ok=True)


def quote(**overrides):
    return workspace_mcp(**(dict(GMAIL, budget_microusd=2_000_000) | overrides))


class RouteCostTests(unittest.TestCase):
    def test_standard_does_not_trigger_automatic_billing(self):
        for searches, used, units, state in (
                (1440, 0, 14400, "BLOCKED"), (288, 0, 2880, "FIT"),
                (96, 0, 960, "FIT"), (24, 0, 240, "FIT"),
                (500, 0, 5000, "FIT"), (500, 1, 5000, "BLOCKED"),
                (288, 2120, 2880, "FIT"), (288, 2121, 2880, "BLOCKED"),
                (1, None, 10, "UNKNOWN"), (501, None, 5010, "BLOCKED")):
            self.assertEqual(quote(calls={"search_threads": searches}, used=used, budget_microusd=0),
                             dict(adapter="mail.search", basis=BASIS, units=units,
                                  cost_microusd=0, state=state))

    def test_scaled_prices_first_successful_unit_and_mixed_weights(self):
        for product_name, calls, units, gross in (
                ("gmail", {"search_threads": 1}, 10, 5000),
                ("gmail", {"search_threads": 288}, 2880, 1_440_000),
                ("gmail", {"search_threads": 500, "get_thread": 1}, 5001, 2_500_500),
                ("gmail", {"list_drafts": 1, "list_labels": 2, "get_message": 3}, 15, 2800),
                ("drive", {"get_file_metadata": 1, "search_files": 2, "read_file_content": 3}, 6, 2100),
                ("calendar", {"list_events": 1}, 1, 250)):
            args = dict(tier="scaled", product=product_name, calls=calls)
            self.assertEqual(quote(**args, budget_microusd=gross),
                             dict(adapter="mail.search", basis=BASIS, units=units,
                                  cost_microusd=gross, state="FIT"))
            self.assertEqual(quote(**args, budget_microusd=gross-1)["state"], "BLOCKED")

    def test_unpriced_is_never_free(self):
        for args in (dict(day="2027-03-31"), dict(tier="enterprise"), dict(product="calendar"),
                     dict(product="unknown"), dict(calls={"list_drafts": 1, "unsupported": 2})):
            self.assertEqual(quote(**args), dict(adapter="mail.search", basis=BASIS, units=None,
                                                cost_microusd=None, state="UNKNOWN"))

    def test_no_cheap_route_can_relax_checks(self):
        for flags in product((True, False, None), repeat=4):
            checks = dict(zip(("permitted", "equivalent", "fresh", "quota_ok"), flags))
            verdict = assess(**(OTHER | checks), budget_microusd=0)
            expected = "FIT" if all(flags) else "BLOCKED" if False in flags else "UNKNOWN"
            self.assertEqual(verdict["state"], expected)
        for key in ("units", "cost_microusd", "budget_microusd"):
            args = dict(OTHER, budget_microusd=0)
            args[key] = None
            self.assertEqual(assess(**args)["state"], "UNKNOWN")

    def test_reject_malformed_usage_or_identity(self):
        for args in (dict(calls={}), dict(calls={"search_threads": True}),
                     dict(calls={"search_threads": 0}), dict(calls={"search_threads": -1}),
                     dict(calls={"search_threads": 0.5}), dict(used=True), dict(used=-1),
                     dict(day="2027-02-29"), dict(day="20270401"), dict(budget_microusd=False),
                     dict(permitted="yes"), dict(fresh=1), dict(equivalent=0),
                     dict(adapter="a"*161), dict(adapter="unknown"), dict(adapter="demo/../x"),
                     dict(basis="a"*63), dict(basis="B"*64)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                quote(**args)

    def ledger(self):
        db = Ledger(":memory:")
        self.addCleanup(db.close)
        return db

    def run_pair(self, db, **change):
        return compare(db, basis=BASIS, budget_microusd=2_000_000, origin="SYNTHETIC",
                       base=dict(GMAIL, tier="scaled", kind="workspace-mcp"),
                       candidate=(dict(OTHER, kind="estimate") | change))

    def test_change_one_condition_and_replay_with_a_positive_control(self):
        for change, status in ((dict(fresh=False), "REJECTED"), (dict(permitted=False), "REJECTED"),
                               (dict(equivalent=None), "UNKNOWN"), (dict(quota_ok=None), "UNKNOWN"),
                               (dict(cost_microusd=2_000_001), "REJECTED"), ({}, "RETAINED")):
            db = self.ledger()
            result = self.run_pair(db, **change)
            self.assertEqual(result["delta_microusd"], -1_440_000 if not change else None)
            self.assertEqual([row["status"] for row in db.rows()], ["RETAINED", status])
            self.assertEqual(json.loads(db.rows()[1]["reason"])["state"], result["candidate"]["state"])
            self.assertFalse(any(db.check(["base", "candidate"]).values()))
            with self.assertRaises(ValueError):
                self.run_pair(db)

    def test_same_budget_applies_in_both_directions(self):
        for price in (1_440_000, 2_000_000):
            result = self.run_pair(self.ledger(), cost_microusd=price)
            self.assertEqual(result["delta_microusd"], price - 1_440_000)

    def test_temporary_price_and_nested_call_edits_cannot_change_either_result(self):
        # Change the caller's inputs only during evaluation. Both endpoint hashes match.
        base = dict(GMAIL, kind="workspace-mcp", tier="scaled", calls={"search_threads": 2})
        candidate = dict(OTHER, kind="estimate", cost_microusd=5001)
        db = self.ledger()
        run = db.run

        def during_evaluation(role, check):
            base["calls"]["search_threads"] = 1
            candidate["cost_microusd"] = 0
            try:
                run(role, check)
            finally:
                base["calls"]["search_threads"] = 2
                candidate["cost_microusd"] = 5001

        db.run = during_evaluation
        result = compare(db, basis=BASIS, budget_microusd=5000, origin="SYNTHETIC",
                         base=base, candidate=candidate)
        self.assertIsNone(result["delta_microusd"])
        for row, inputs, price in zip(db.rows(), (base, candidate), (10000, 5001), strict=True):
            quote = result[row["id"]]
            self.assertEqual((quote["state"], quote["cost_microusd"]), ("BLOCKED", price))
            self.assertEqual(row["status"], "REJECTED")
            self.assertEqual(json.loads(row["reason"])["cost_microusd"], price)
            expected = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
            self.assertEqual(row["evidence"], expected)

    def test_persistent_edit_stops_comparison_without_recording_a_false_fit(self):
        db = self.ledger()
        candidate = dict(OTHER, kind="estimate", cost_microusd=5001)
        plan = db.plan

        def during_plan(*args, **kwargs):
            plan(*args, **kwargs)
            candidate["cost_microusd"] = 0

        db.plan = during_plan
        with self.assertRaisesRegex(ValueError, "changed comparison"):
            compare(db, basis=BASIS, budget_microusd=5000, origin="SYNTHETIC",
                    base=dict(GMAIL, kind="workspace-mcp"), candidate=candidate)
        self.assertEqual(db.rows()[1]["status"], "REJECTED")
        self.assertEqual(json.loads(db.rows()[1]["reason"])["cost_microusd"], 5001)

    def test_reject_mixed_workloads_and_candidate_aliases(self):
        for args in (dict(basis="b"*64), dict(adapter=GMAIL["adapter"])):
            db = self.ledger()
            with self.assertRaises(ValueError):
                self.run_pair(db, **args)
            self.assertEqual(db.rows(), [])

    def test_standard_can_erase_the_claimed_savings(self):
        db = self.ledger()
        pair = compare(db, basis=BASIS, budget_microusd=2_000_000, origin="SYNTHETIC",
                       base=dict(GMAIL, kind="workspace-mcp"), candidate=dict(OTHER, kind="estimate"))
        self.assertEqual(pair["delta_microusd"], 0)

    def test_day_mismatch_cannot_pass_with_a_copied_basis(self):
        with self.assertRaises(ValueError):
            compare(self.ledger(), basis=BASIS, budget_microusd=0, origin="SYNTHETIC",
                    base=dict(GMAIL, kind="workspace-mcp"),
                    candidate=dict(GMAIL, kind="workspace-mcp", adapter="new", day="2027-04-02"))

    def test_cannot_inject_a_verdict_or_override_budget(self):
        for change in (dict(state="FIT"), dict(budget_microusd=1_000_000_000)):
            db = self.ledger()
            with self.assertRaises(TypeError):
                self.run_pair(db, **change)
            self.assertEqual([row["status"] for row in db.rows()], ["RETAINED", "FAILED"])

    def test_failed_first_meter_preserves_planned_challenger(self):
        db = self.ledger()
        with self.assertRaises(ValueError):
            compare(db, basis=BASIS, budget_microusd=0, origin="SYNTHETIC",
                    base=dict(GMAIL, kind="workspace-mcp", used=False),
                    candidate=dict(OTHER, kind="estimate"))
        self.assertEqual([row["status"] for row in db.rows()], ["FAILED", "PLANNED"])


if __name__ == "__main__":
    unittest.main()
