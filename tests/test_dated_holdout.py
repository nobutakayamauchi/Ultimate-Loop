import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import dated_holdout as gate
from scripts.trials import Ledger


DAYS = [f"2024-01-{i:02}" for i in range(1, 11)]
PANEL = {"a": dict(zip(DAYS, [1.] * 8 + [-1., -2.])), "b": dict.fromkeys(DAYS, 0.2)}
SELECT = b"""
import json, sys
data = json.load(sys.stdin)
assert set(data) == {'train', 'validation'}
print(json.dumps(max(data['validation'], key=lambda k: sum(data['validation'][k].values()))))
"""


class DatedHoldout(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.vault = Path(d.name) / "private"
        self.options = dict(through=dict(zip(DAYS, DAYS)), seen_through=DAYS[7],
                            version="toy-1", origin="SYNTHETIC", selector=SELECT)

    def reserve(self, **overrides):
        gate.reserve(self.vault, PANEL, **(self.options | overrides))

    def rows(self):
        ledger = Ledger(self.vault / "trials.db")
        try:
            return ledger.rows()
        finally:
            ledger.close()

    def test_seen_tail_incomplete_calendar_and_empty_after_purge(self):
        with self.assertRaisesRegex(ValueError, "already seen"):
            self.reserve(seen_through=DAYS[8])
        with self.assertRaisesRegex(ValueError, "calendar"):
            self.reserve(through=dict(zip(DAYS[:-1], DAYS)))
        with self.assertRaisesRegex(ValueError, "interval"):
            self.reserve(through=dict.fromkeys(DAYS, DAYS[3]))
        with self.assertRaisesRegex(ValueError, "empty"):
            self.reserve(through=dict.fromkeys(DAYS, DAYS[-1]))
        self.assertFalse(self.vault.exists())

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap")
    def test_actual_worker_cannot_read_final_or_ledger_and_boundaries_are_purged(self):
        probe = f"""
from pathlib import Path
assert not Path({str(self.vault)!r}).exists()
""".encode() + SELECT + b"""
assert list(data['train']['a']) == ['2024-01-%02d' % i for i in range(1,6)]
assert list(data['validation']['a']) == ['2024-01-07']
assert all(x >= 0 for p in data.values() for s in p.values() for x in s.values())
"""
        self.reserve(through=self.options["through"] | {DAYS[5]: DAYS[6], DAYS[7]: DAYS[8]},
                     selector=probe)
        with self.assertRaisesRegex(ValueError, "no frozen"):
            gate.verify(self.vault)
        self.assertEqual(gate.select(self.vault), ("RETAINED", "a"))
        self.assertEqual(gate.verify(self.vault),
                         ("REJECTED", dict(selected="a", n=2, mean=-1.5, origin="SYNTHETIC")))
        with self.assertRaisesRegex(ValueError, "already started"):
            gate.verify(self.vault)
        with self.assertRaises(FileExistsError):
            self.reserve()

    def test_selection_cannot_inspect_tail_or_retry_on_worker_failure(self):
        self.reserve()
        (self.vault / "final.json").unlink()
        with patch.object(gate, "worker", side_effect=subprocess.SubprocessError), \
                self.assertRaises(subprocess.SubprocessError):
            gate.select(self.vault)
        with self.assertRaisesRegex(ValueError, "already started"):
            gate.select(self.vault)
        self.assertEqual([r["status"] for r in self.rows()], ["FAILED", "PLANNED"])

    def test_failed_final_is_spent_even_on_digest_mismatch(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="b"):
            gate.select(self.vault)
        (self.vault / "final.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed final"):
            gate.verify(self.vault)
        self.assertEqual(self.rows()[-1]["status"], "FAILED")
        with self.assertRaisesRegex(ValueError, "already started"):
            gate.verify(self.vault)

    def test_unresolved_claim_blocks_second_reader(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="b"):
            gate.select(self.vault)
        ledger = Ledger(self.vault / "trials.db")
        self.addCleanup(ledger.close)
        ledger.start("final")
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.start("final")
        with self.assertRaisesRegex(ValueError, "already started"):
            gate.verify(self.vault)
        self.assertEqual(self.rows()[-1]["status"], "UNRESOLVED")

    def test_changed_selector_or_development_input_blocks_release(self):
        self.reserve()
        (self.vault / "selector.py").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "changed selector"):
            gate.select(self.vault)
        with self.assertRaisesRegex(ValueError, "no frozen"):
            gate.verify(self.vault)

    def test_one_frozen_id_and_summary_only(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="b"):
            gate.select(self.vault)
        self.assertEqual(gate.verify(self.vault),
                         ("RETAINED", dict(selected="b", n=2, mean=.2, origin="SYNTHETIC")))
        self.assertNotIn(DAYS[-1], json.dumps(self.rows()))

    def test_single_final_observation_would_reveal_individual_return(self):
        with self.assertRaisesRegex(ValueError, "six"):
            gate.reserve(self.vault, {"a": dict.fromkeys(DAYS[:5], .01)},
                         **(self.options | dict(through=dict(zip(DAYS[:5], DAYS[:5])),
                                               seen_through=DAYS[2])))

    def test_selector_cannot_release_an_unregistered_strategy(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="other"), self.assertRaises(ValueError):
            gate.select(self.vault)
        self.assertEqual([r["status"] for r in self.rows()], ["FAILED", "PLANNED"])

    def test_modified_dev_data_or_worker_blocks_final_read(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="b"):
            gate.select(self.vault)
        with patch.object(gate, "_implementation", return_value={}), \
                self.assertRaisesRegex(ValueError, "reviewer changed"):
            gate.verify(self.vault)
        (self.vault / "dev.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed dev"):
            gate.verify(self.vault)

    def test_racing_reviewers_only_one_can_score(self):
        self.reserve()
        with patch.object(gate, "worker", return_value="b"):
            gate.select(self.vault)
        meet = Barrier(2)

        def read_once(_):
            meet.wait(timeout=5)
            try:
                return gate.verify(self.vault)[0]
            except sqlite3.IntegrityError:
                return "BLOCKED"
            except ValueError as exc:
                self.assertIn("already started", str(exc))
                return "BLOCKED"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(read_once, range(2)), ["RETAINED", "BLOCKED"])
        self.assertEqual(self.rows()[-1]["status"], "RETAINED")
