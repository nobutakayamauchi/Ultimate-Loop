"""Synthetic offline collector and mailbox observations."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.motion_trial import report

START = 1704034800  # 2024-01-01 00:00 JST
END = START + 21 * 86400
PATH = "/sales-catalog/products/axis/sales.html"


class MotionTrial(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name, "private.sqlite")
        self.csv = Path(temp.name, "private.csv")
        self.conn = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.executescript("""
            CREATE TABLE events(event_id TEXT PRIMARY KEY, event, received_at INTEGER,
                                device_hash, session_id, product, path);
            CREATE TABLE exclusions(device_hash TEXT PRIMARY KEY);
        """)
        self.index = 0
        self.a = self.event("a")
        self.b = self.event("b")
        self.csv.write_text("reference,received_at\n", encoding="utf-8")
        self.options = dict(start="2024-01-01", end="2024-01-22", receipts=self.csv, verified=True)

    def event(self, arm, device=None, event="lp_view", *, session=None, at=START,
              product="axis", path=PATH, trial="axis-m1", token=None):
        self.index += 1
        token = token or f"00000000-0000-4000-8000-{self.index:012d}"
        device = device or "private-" + arm
        self.conn.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                          (f"{trial}.{arm}.{token}", event, at, device, session or device + "-tab",
                           product, path))
        return trial + "." + token

    def receive(self, ref, at=START+1):
        with self.csv.open("a", encoding="utf-8") as f:
            print(f"{ref},{at}", file=f)

    def run_report(self, **overrides):
        return report(self.db, **(self.options | overrides))

    def test_device_is_unit_and_mail_can_arrive_without_click(self):
        another_view = self.event("b", session="next")
        self.event("a", event="consult_click")
        self.event("a", event="consult_click")
        for ref in (self.b, self.b, another_view):
            self.receive(ref)
        before = self.db.read_bytes()
        out = self.run_report()
        self.assertEqual(before, self.db.read_bytes())
        self.assertEqual(out["devices"], {"a": 1, "b": 1})
        self.assertEqual(out["inquiry"]["b"], {"count": 1, "rate": 1})
        self.assertEqual(out["inquiry"]["delta_pp"], 100)
        self.assertEqual(out["click"]["delta_pp"], -100)
        self.assertEqual(out["status"], "HOLD")
        self.assertEqual(out["reasons"], ["inconclusive"])
        self.assertNotIn("private-", json.dumps(out))
        self.assertNotIn(self.b, json.dumps(out))

    def test_unknown_and_zero_are_distinct(self):
        missing = self.run_report(receipts=None)
        self.assertIsNone(missing["inquiry"])
        self.assertEqual(missing["click"]["b"]["count"], 0)
        self.assertIn("missing_receipts", missing["reasons"])
        unverified = self.run_report(verified=False)
        self.assertIsNone(unverified["click"])
        self.assertIsNone(unverified["inquiry"])
        self.assertIn("open_window", self.run_report(end="2999-01-22")["reasons"])
        zero = self.run_report()["inquiry"]
        self.assertEqual(zero["delta_pp"], 0)
        # Two independent 0/1 samples. Wilson's upper limit is z^2 / (1+z^2).
        self.assertAlmostEqual(zero["ci95_pp"][1], 79.34506856, places=6)
        self.assertAlmostEqual(zero["ci95_pp"][0], -zero["ci95_pp"][1])

    def test_scope_owner_and_jst_boundaries(self):
        self.conn.execute("INSERT INTO exclusions VALUES('owner')")
        for i, opts in enumerate((dict(product="other"), dict(path=PATH+"x"), dict(trial="axis-m11"),
                                  dict(at=START-1), dict(at=END), dict(event="contact_complete"))):
            self.event("a", f"exclude{i}", **opts)
        self.event("a", "owner")
        self.event("b", "owner", "consult_click")
        self.event("b", "last", at=END-1)
        out = self.run_report()
        self.assertEqual(out["devices"], {"a": 1, "b": 2})
        self.assertEqual(out["inquiry"]["b"]["count"], 0)
        self.assertEqual(self.run_report(product="other")["reasons"], ["empty_arm"])
        with self.assertRaises(ValueError):
            self.run_report(start="2024-01-22")

    def test_conflicting_assignment_and_reused_token(self):
        self.event("b", "private-a", session="new")
        self.event("a", token=self.b.split(".")[1])
        self.event("x")
        self.event("a", token="bad")
        out = self.run_report()
        self.assertEqual(out["reasons"], ["invalid_event", "mixed_assignment", "reused_token"])
        self.assertIsNone(out["inquiry"])
        self.assertIsNone(out["click"])

    def test_tab_already_open_at_midnight_does_not_poison_new_cohort(self):
        old = self.event("b", "carry", at=START-1)
        self.event("b", "carry", "consult_click")
        self.receive(old)
        out = self.run_report()
        self.assertEqual(out["reasons"], ["inconclusive"])
        self.assertEqual(out["devices"], {"a": 1, "b": 1})
        self.assertEqual(out["click"]["b"]["count"], 0)
        self.assertEqual(out["inquiry"]["b"]["count"], 0)
        self.event("a", "carry", "consult_click")
        self.assertIn("unmatched_click", self.run_report()["reasons"])

    def test_session_cannot_span_devices(self):
        self.event("a", "drift", session="private-a-tab")
        self.assertEqual(self.run_report()["reasons"], ["mixed_session"])

    def test_click_needs_matching_prior_view_and_arm(self):
        for device, session in [("private-b", None), ("private-a", "other"), ("other", None)]:
            with self.subTest(device=device, session=session):
                self.event("a", device, "consult_click", session=session)
                self.assertEqual(self.run_report()["reasons"], ["unmatched_click"])
                self.conn.execute("DELETE FROM events WHERE event = 'consult_click'")
        self.event("a", "future", "consult_click")
        self.event("a", "future", at=START+1)
        self.assertEqual(self.run_report()["reasons"], ["unmatched_click"])

    def test_empty_snapshot_is_not_a_zero_inquiry_rate(self):
        self.conn.execute("DELETE FROM events")
        out = self.run_report()
        self.assertIsNone(out["click"])
        self.assertIsNone(out["inquiry"])
        self.assertEqual(out["reasons"], ["empty_arm"])

    def test_receipt_requires_correct_view_and_time(self):
        late = self.event("a", at=START+3)
        click = self.event("b", event="consult_click")
        for ref, stamp in [(self.b, END), (late, START+2), (click, START+1),
                           (self.a.replace("axis-m1", "other"), START+1)]:
            self.csv.write_text("reference,received_at\n", encoding="utf-8")
            self.receive(ref, stamp)
            with self.assertRaises(ValueError):
                self.run_report()

    def test_severe_imbalance_blocks_rates(self):
        for i in range(20):
            self.event("a", f"a{i}")
        out = self.run_report()
        self.assertEqual(out["reasons"], ["allocation_imbalance"])
        self.assertIsNone(out["inquiry"])
        self.assertIsNone(out["click"])

    def test_custom_scope_must_match_and_not_leak_queries(self):
        opts = dict(product="other", path="/other/", trial="other-m2")
        for arm in "ab":
            self.event(arm, **opts)
        opts["experiment"] = opts.pop("trial")
        out = self.run_report(**opts)
        self.assertEqual(out["devices"], {"a": 1, "b": 1})
        for key in opts:
            self.assertEqual(out[key], opts[key])
        for bad in (dict(path="/sales?private=true"), dict(experiment="a"*33),
                    dict(experiment="1motion"), dict(product="private@example.invalid")):
            with self.assertRaises(ValueError):
                self.run_report(**bad)

    def test_negative_delta_without_promotion(self):
        for i in range(99):
            a = self.event("a", f"a{i}")
            b = self.event("b", f"b{i}")
            if i < 40:
                self.receive(a)
            if i < 10:
                self.receive(b)
        out = self.run_report()
        self.assertEqual(out["status"], "DESCRIPTIVE")
        self.assertAlmostEqual(out["inquiry"]["delta_pp"], -30)
        self.assertLess(out["inquiry"]["ci95_pp"][1], 0)

    def test_cli_missing_db_and_invalid_csv_do_not_leak(self):
        script = Path(__file__).resolve().parents[1] / "scripts/motion_trial.py"
        missing = self.db.with_name("absent.sqlite")
        self.receive("private-invalid")
        for db in (self.db, missing):
            p = subprocess.run([sys.executable, "-B", script, db, "--start", "2024-01-01",
                                "--end", "2024-01-22", "--verified", "--receipts", self.csv],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertNotIn("private", p.stdout + p.stderr)
            self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(missing.exists())
