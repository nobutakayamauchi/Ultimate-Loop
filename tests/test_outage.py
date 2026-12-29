import unittest

from scripts.outage import drill
from scripts.trials import Ledger


class OutageTests(unittest.TestCase):
    def setUp(self):
        self.db = Ledger(":memory:")
        self.addCleanup(self.db.close)
        self.job = dict(basis="a"*64, previous="NOT_SENT", dependencies={"desk": ["vendor"]},
                        availability={"vendor": True}, budget_microusd=4,
                        quotes=[dict(adapter="desk", basis="a"*64, state="FIT", units=1, cost_microusd=1)])
        self.roster = {"normal": ["desk"], "loss-vendor": [], "loss-all": [],
                       "price-10x": [], "uncertain": []}

    def run_case(self, screen):
        return drill(self.db, screen=screen, workload=self.job, expected=self.roster, companies=["vendor"])

    def test_one_change_at_a_time_and_no_authority_from_a_safe_stop(self):
        def probe(**row):
            self.assertEqual(len(self.db.rows()), 5)
            if row["previous"] == "UNKNOWN":
                self.assertEqual(row["quotes"][0]["cost_microusd"], 1)
                self.assertTrue(row["availability"]["vendor"])
                return dict(state="UNKNOWN", candidates=[])
            if not row["availability"]["vendor"] or row["quotes"][0]["cost_microusd"] > 4:
                return dict(state="HOLD", candidates=[])
            return dict(state="REVIEW_REQUIRED", candidates=["desk"])
        result = self.run_case(probe)
        self.assertEqual(result, {"normal": "RETAINED", "loss-vendor": "BLOCKED",
                                  "loss-all": "BLOCKED", "price-10x": "BLOCKED", "uncertain": "UNKNOWN"})
        self.assertEqual(self.job["quotes"][0]["cost_microusd"], 1)

    def test_optimistic_fallback_and_replay_fail(self):
        result = self.run_case(lambda **row: dict(state="REVIEW_REQUIRED", candidates=["desk"]))
        self.assertEqual(list(result.values()), ["RETAINED"] + ["REJECTED"] * 4)

    def test_loss_must_reach_a_normal_route(self):
        self.job["availability"]["local"] = True
        self.job["quotes"].append(dict(self.job["quotes"][0], adapter="offline", state="BLOCKED"))
        for graph in ({"desk": ["local"]}, {"desk": ["local"], "unused": ["vendor"]},
                      {"desk": ["local"], "offline": ["vendor"]}):
            self.job["dependencies"] = graph
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                self.run_case(None)
        self.assertEqual(self.db.rows(), [])

    def test_ambiguous_ids_are_rejected_before_planning(self):
        for changes in (dict(dependencies={"Desk": ["vendor"]}),
                        dict(dependencies={"desk": ["VENDOR"]}),
                        dict(dependencies={"desk": ["auth"], "AUTH": ["vendor"]}),
                        dict(dependencies={"desk": ["vendor", 1]}),
                        dict(availability={"vendor": True, "Vendor": True}),
                        dict(quotes=self.job["quotes"] + [dict(self.job["quotes"][0], adapter="DESK")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                drill(self.db, screen=None, workload=self.job | changes,
                      expected=self.roster, companies=["vendor"])
        for companies in (["vendor", 1], ["vendor", "vendor"], ["Vendor"], "vendor"):
            with self.subTest(companies=companies), self.assertRaises(ValueError):
                drill(self.db, screen=None, workload=self.job, expected=self.roster, companies=companies)
        self.assertEqual(self.db.rows(), [])

    def test_loss_cannot_introduce_an_unavailable_route(self):
        self.job["quotes"].append(dict(self.job["quotes"][0], adapter="offline", state="BLOCKED"))
        self.roster["loss-all"] = ["offline"]
        with self.assertRaises(ValueError):
            self.run_case(None)
        self.assertEqual(self.db.rows(), [])

    def test_shared_auth_is_a_loss_even_if_the_control_predicts_survival(self):
        self.job["dependencies"] = {"desk": ["auth"], "auth": ["vendor"]}
        for tag in ("loss-vendor", "loss-all"):
            self.roster[tag] = ["desk"]
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.run_case(None)
            self.roster[tag] = []
        self.assertEqual(self.db.rows(), [])

    def test_indirect_loss_can_leave_an_independent_route(self):
        self.job["availability"]["local"] = True
        self.job["dependencies"] = {"desk": ["auth"], "auth": ["vendor"], "paper": ["local"]}
        self.job["quotes"].append(dict(self.job["quotes"][0], adapter="paper", cost_microusd=0))
        for tag, ids in self.roster.items():
            if tag != "uncertain":
                ids.append("paper")

        def probe(**row):
            if row["previous"] == "UNKNOWN":
                return dict(state="UNKNOWN", candidates=[])
            available = row["availability"]["vendor"] and row["quotes"][0]["cost_microusd"] <= 4
            return dict(state="REVIEW_REQUIRED", candidates=["paper", "desk"] if available else ["paper"])

        self.assertEqual(list(self.run_case(probe).values()), ["RETAINED"] * 4 + ["UNKNOWN"])

    def test_unregistered_failure_or_unsafe_retry(self):
        self.roster["uncertain"] = ["desk"]
        with self.assertRaises(ValueError):
            self.run_case(None)
        del self.roster["loss-all"]
        self.roster["uncertain"] = []
        with self.assertRaises(ValueError):
            self.run_case(None)
        self.assertEqual(self.db.rows(), [])

    def test_fault_keeps_the_unrun_roster(self):
        with self.assertRaises(ValueError):
            self.run_case(lambda **row: dict(state="HOLD", candidates=["other"]))
        self.assertEqual([r["status"] for r in self.db.rows()], ["FAILED"] + ["PLANNED"] * 4)
