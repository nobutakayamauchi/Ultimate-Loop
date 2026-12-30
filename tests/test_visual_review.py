from copy import deepcopy
from itertools import product
import unittest

from scripts.trials import Ledger
from scripts.visual_review import assess, fingerprint, parse, scope_id


def packet(medium="video", origin="LIVE", budget=3):
    plan = dict(schema="visual-v1", job="sample", medium=medium, maker="editor", origin=origin,
                conditions="fixture v1, fixed camera", reference="owner/example-v1", budget=budget,
                checks={"motion": "Compare adjacent frames.", "detail": "Inspect edges.",
                        "timing": "Play at normal speed."})
    return dict(plan=plan, attempts=[], reviews=[])


def add(p, *failed, phase="preview"):
    rows, plan = p["attempts"], p["plan"]
    rows.append(dict(id="t" + str(len(rows)), scope=scope_id(plan), phase=phase,
                     artifact=fingerprint(len(rows)), parent=rows[-1]["id"] if rows else None,
                     measurements={k: dict(status="FAIL" if k in failed else "PASS",
                                           evidence="frame 12 vs reference")
                                   for k in plan["checks"]}))
    return rows[-1]


def critique(p, *issues, verdict=None):
    row = dict(target=fingerprint(p["attempts"][-1]), reviewer="peer",
               verdict=verdict or ("FAIL" if issues else "PASS"),
               targets=list(issues), evidence="independent replay 1x, frames 11-13")
    p["reviews"].append(row)
    return row


class VisualReview(unittest.TestCase):
    def test_each_medium_needs_two_distinct_reviews_even_with_perfect_numbers(self):
        for medium in ("video", "web", "3d"):
            p = packet(medium)
            add(p, "motion")
            self.assertEqual(assess(p)["state"], "REVISE")
            add(p)
            first = assess(p)
            self.assertEqual(first["state"], "REQUEST_REVIEW")
            self.assertNotIn("measurements", first["review_request"])
            self.assertEqual(first["review_request"]["target"], critique(p)["target"])
            self.assertEqual(assess(p)["state"], "DEFER_FINAL")
            last = add(p, phase="final")
            self.assertEqual(assess(p)["state"], "REQUEST_REVIEW")
            critique(p)
            ready = assess(p)
            self.assertEqual((ready["state"], ready["authority"]), ("HUMAN_REVIEW", "NONE"))
            self.assertEqual(ready["comparison_base"], "t1")
            self.assertNotEqual(ready["history"][-2]["target"], ready["history"][-1]["target"])
            last["artifact"] = p["attempts"][0]["artifact"]
            with self.assertRaises(ValueError):
                assess(p)

    def test_final_can_break_a_passed_preview(self):
        for failure in ("auto", "peer", "missing"):
            p = packet()
            add(p)
            critique(p)
            last = add(p, *(["motion"] if failure == "auto" else []), phase="final")
            if failure == "missing":
                last["measurements"].pop("timing")
            critique(p, *(["detail"] if failure == "peer" else []))
            expected = "NEED_EVIDENCE" if failure == "missing" else "FINAL_FAILED"
            self.assertEqual(assess(p)["state"], expected)

    def test_changing_the_judge_does_not_fix_a_critique(self):
        p = packet()
        add(p)
        critique(p, "detail")
        add(p)
        self.assertEqual(assess(p)["review_request"]["reviewer"], "peer")
        review = critique(p)
        review["reviewer"] = "different"
        with self.assertRaisesRegex(ValueError, "reviewer changed"):
            assess(p)
        review["reviewer"] = "peer"
        add(p, phase="final")
        critique(p)["reviewer"] = "other"
        self.assertEqual(assess(p)["state"], "HUMAN_REVIEW")

    def test_bad_edit_not_next_baseline(self):
        p = packet(budget=4)
        add(p, "motion", "detail")
        add(p, "timing")
        r = assess(p)
        self.assertEqual((r["state"], r["comparison_base"]), ("RETRY", "t0"))
        self.assertIn("regression", r["history"][-1]["reason"])
        add(p, "detail")
        self.assertEqual(assess(p)["comparison_base"], "t2")
        add(p, "detail")
        self.assertEqual(assess(p)["state"], "BUDGET_EXHAUSTED")
        add(p)
        with self.assertRaises(ValueError):
            assess(p)

    def test_exhaustive_pairs_include_withheld_and_reintroduced_failures(self):
        keys = ["motion", "detail", "timing"]
        for a, b in product(range(1, 8), range(8)):
            p = packet()
            for mask in (a, b):
                add(p, *(k for i, k in enumerate(keys) if mask & (1 << i)))
            if b == 0:
                critique(p)
            self.assertEqual(assess(p)["comparison_base"], "t1" if b != a and b & ~a == 0 else "t0")
            p["attempts"][1]["measurements"].pop("detail")
            p["reviews"] = []
            self.assertEqual(assess(p)["state"], "NEED_EVIDENCE")

    def test_reviewer_cannot_hide_a_failed_probe_or_be_silently_dropped(self):
        p = packet()
        add(p, "motion")
        critique(p, "detail")
        self.assertEqual(set(assess(p)["replay"]), {"motion", "review/detail"})
        add(p, "motion")
        self.assertEqual(assess(p)["state"], "REQUEST_REVIEW")
        critique(p)
        self.assertEqual(assess(p)["state"], "REVISE")
        self.assertEqual(set(assess(p)["replay"]), {"motion"})

    def test_unmatched_or_conflicting_evidence(self):
        p = packet()
        add(p)
        critique(p)
        for key, bad in (("reviewer", "EdITor"), ("target", "b"*64), ("evidence", " "),
                         ("verdict", "FAIL"), ("targets", ["motion"])):
            q = deepcopy(p)
            q["reviews"][0][key] = bad
            with self.assertRaises(ValueError):
                assess(q)
        critique(p)
        with self.assertRaises(ValueError):
            assess(p)
        p["reviews"].clear()
        critique(p, "motion", verdict="UNKNOWN")
        self.assertEqual(assess(p)["state"], "NEED_EVIDENCE")

    def test_review_cannot_travel_to_changed_measurement_or_final(self):
        p = packet()
        row = add(p)
        review = critique(p)
        row["measurements"]["motion"]["evidence"] = "different sample"
        with self.assertRaises(ValueError):
            assess(p)
        review["target"] = fingerprint(row)
        add(p, phase="final")
        review["target"] = fingerprint(p["attempts"][-1])
        with self.assertRaises(ValueError):
            assess(p)

    def test_no_live_claim_from_archives_or_fixtures(self):
        for origin in ("SYNTHETIC", "RETROSPECTIVE"):
            p = packet(origin=origin)
            add(p)
            critique(p)
            self.assertEqual(assess(p)["state"], "NEED_LIVE")
            add(p, phase="final")
            with self.assertRaises(ValueError):
                assess(p)

    def test_plan_pins_reference_budget_and_conditions(self):
        p = packet()
        row = add(p)
        pin = row["scope"]
        for key, value in (("checks", {"detail": "different"}), ("medium", "web"),
                           ("reference", "v2"), ("conditions", "new fixture"),
                           ("budget", 5), ("origin", "RETROSPECTIVE")):
            q = deepcopy(p)
            q["plan"][key] = value
            with self.assertRaises(ValueError):
                assess(q)
            q["attempts"][0]["scope"] = scope_id(q["plan"])
            with self.assertRaises(ValueError):
                assess(q, expected_scope=pin)

    def test_malformed_packets_and_skipped_parents(self):
        with self.assertRaises(ValueError):
            parse('{"plan":1,"plan":2}')
        for budget in (False, 0, 21, 1.5):
            with self.assertRaises(ValueError):
                scope_id(packet(budget=budget)["plan"])
        p = packet()
        add(p, "detail")
        r = add(p)
        for key, value in (("parent", None), ("phase", "final"), ("id", "t0"),
                           ("artifact", "hash"), ("scope", "v2")):
            q = deepcopy(p)
            q["attempts"][-1][key] = value
            with self.assertRaises(ValueError):
                assess(q)
        r["measurements"]["extra"] = dict(status="PASS", evidence="guess")
        with self.assertRaises(ValueError):
            assess(p)

    def test_append_review_replay_and_detect_history_rewrite(self):
        ledger = Ledger(":memory:")
        self.addCleanup(ledger.close)
        p = packet()
        add(p, "motion")
        assess(p, ledger=ledger)
        add(p)
        assess(p, ledger=ledger)
        critique(p, "timing", verdict="UNKNOWN")
        assess(p, ledger=ledger)
        assess(p, ledger=ledger)
        self.assertEqual([r["status"] for r in ledger.rows()], ["REJECTED", "RETAINED", "UNKNOWN"])
        p["reviews"].clear()
        with self.assertRaises(ValueError):
            assess(p, ledger=ledger)
        critique(p)
        with self.assertRaises(ValueError):
            assess(p, ledger=ledger)
        self.assertEqual(len(ledger.rows()), 3)

    def test_late_critique_keeps_earlier_events_in_arrival_order(self):
        ledger = Ledger(":memory:")
        self.addCleanup(ledger.close)
        p = packet()
        first = add(p, "motion", "timing")
        assess(p, ledger=ledger)
        add(p, "motion")
        assess(p, ledger=ledger)
        before = ledger.rows()
        late = critique(p)
        late["target"] = fingerprint(first)
        self.assertEqual(assess(p, ledger=ledger), assess(p))
        self.assertEqual(ledger.rows()[:2], before)
        self.assertEqual([r["id"] for r in ledger.rows()], ["t0", "t1", "t0/review"])
        add(p)
        critique(p)
        self.assertEqual(assess(p, ledger=ledger)["state"], "DEFER_FINAL")
        saved = ledger.rows()
        p["reviews"].reverse()
        assess(p, ledger=ledger)
        p["reviews"].pop()
        with self.assertRaises(ValueError):
            assess(p, ledger=ledger)
        self.assertEqual(ledger.rows(), saved)
