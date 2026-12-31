import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.trials import Ledger


class HandoffTests(unittest.TestCase):
    """Fictional observations, including two trials for one requirement."""

    def setUp(self):
        self.log = Ledger(":memory:")
        self.addCleanup(self.log.close)
        self.key = dict(candidate="C", conditions="clip@1", origin="SYNTHETIC")
        self.scope = dict(self.key, criteria=["motion"], links=[])
        self.results = {}
        self.add("ink", "RETAINED")
        self.add("wash", "REJECTED")

    def add(self, name, status, parent=None):
        self.log.plan(name, criterion="motion", **self.key, parent=parent)
        self.scope["links"].append(["motion", "measure", name])
        if status:
            self.log.run(name, lambda: (status, "sample", "ref-" + name))
            self.results[name] = [status, "ref-" + name]
        else:
            self.results[name] = ["PLANNED", None]

    def check(self, **changes):
        return self.log.handoff(self.scope, {**self.key, "results": self.results, **changes})

    def test_summary_and_links_can_drop_the_same_negative(self):
        self.scope["links"].pop()
        del self.results["wash"]
        self.assertFalse(any(self.log.check(["ink", "wash"]).values()))
        self.assertEqual(self.log.coverage(**self.scope)["observed"], {"ink": "RETAINED"})
        result = self.check()
        self.assertEqual(result["unlinked"], ["wash"])
        self.assertEqual(result["omitted"], ["wash"])

    def test_truthful_negative_is_not_lost_on_retry(self):
        self.add("wash2", "RETAINED", parent="wash")
        before = self.log.rows()
        audit = self.check()
        self.assertEqual(audit["observed"]["wash"], "REJECTED")
        self.assertFalse(any(v for k, v in audit.items() if k != "observed"))
        self.assertEqual(self.log.rows(), before)

    def test_report_only_and_link_only_defects_are_distinct(self):
        link = self.scope["links"].pop()
        audit = self.check()
        self.assertEqual((audit["unlinked"], audit["omitted"]), (["wash"], []))
        self.scope["links"].append(link)
        del self.results["wash"]
        audit = self.check()
        self.assertEqual((audit["unlinked"], audit["omitted"]), ([], ["wash"]))

    def test_no_scope_reduction_by_dropping_an_entire_criterion(self):
        self.log.plan("watch", criterion="viewing", **self.key)
        self.log.run("watch", lambda: ("NOT_RUN", "missing review", "pending"))
        self.assertEqual(self.check()["unlinked"], ["watch"])
        self.assertEqual(self.check()["omitted"], ["watch"])

    def test_claims_and_references_checked_separately(self):
        self.results["wash"][0] = "RETAINED"
        self.results["ink"][1] = "ref-wash"
        self.assertEqual(self.check()["changed"], ["ink", "wash"])

    def test_unmeasured_and_incomplete_stay_visible(self):
        self.add("watch", "UNKNOWN")
        self.add("later", None)
        self.assertEqual(self.check()["unmeasured"], {"watch": "UNKNOWN", "later": "PLANNED"})
        self.log.start("later")
        self.results["watch"][0] = "RETAINED"
        self.assertEqual(self.check()["changed"], ["later", "watch"])
        self.assertEqual(self.check()["unmeasured"]["later"], "UNRESOLVED")

    def test_excludes_other_scopes_and_rejects_wrong_identity(self):
        for key, other in (("candidate", "A"), ("conditions", "clip@2"), ("origin", "LIVE")):
            self.log.plan(key, criterion="motion", **dict(self.key, **{key: other}))
            with self.assertRaises(ValueError):
                self.check(**{key: other})
        self.assertEqual(self.check()["unlinked"], [])
        self.results["candidate"] = ["PLANNED", None]
        self.assertEqual(self.check()["unexpected"], ["candidate"])

    def test_bad_shape(self):
        for invalid in (None, [], {"ink": "RETAINED"}, {"ink": ["PASS", "link"]},
                        {"ink": ["UNRESOLVED", "link"]},
                        {"ink": ["RETAINED", None]}, {"ink": ["UNKNOWN", ""]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.check(results=invalid)

    def test_inspection_does_not_initialize_empty_recovery_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, spec = Path(tmp) / "empty.db", Path(tmp) / "scope.json"
            spec.write_text(json.dumps(self.scope))
            for args in (["export"], ["check", spec], ["coverage", spec], ["handoff", spec, spec]):
                with self.subTest(command=args[0]):
                    db.write_bytes(b"")
                    result = subprocess.run([sys.executable, "-B", "scripts/trials.py", db, *args],
                                            capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(db.read_bytes(), b"")

    def test_hikari_seed_restore_checks_more_than_status_and_reference(self):
        """Synthetic HIKARI exercise. No measurements or viewer judgments."""
        self.add("wash2", "RETAINED", parent="wash")
        self.add("watch", "UNKNOWN")
        report = dict(self.key, results=self.results)
        with tempfile.TemporaryDirectory() as tmp:
            source, stale, restored = (Path(tmp) / name for name in ("source", "stale", "restored"))

            def export(path):
                return subprocess.check_output([sys.executable, "-B", "scripts/trials.py",
                                                path, "export"])

            copy = Ledger(source)
            self.log.db.backup(copy.db)
            copy.close()
            expected = export(source)
            saved = source.read_bytes()
            source.unlink()
            old = Ledger(stale)
            for name, (status, ref) in self.results.items():
                old.plan(name, criterion="motion", **self.key, parent="wash" if name == "wash2" else None)
                old.start(name)
                old.finish(name, status, "old reason" if name == "wash" else "sample", ref)
            self.assertEqual(old.handoff(self.scope, report), self.check())
            old.close()
            wrong = export(stale)
            self.assertNotEqual(wrong, expected)
            self.assertIn(b"old reason", wrong)

            restored.write_bytes(saved)
            actual = export(restored)
            self.assertEqual(actual, expected)
            rows = {r["id"]: r for r in map(json.loads, actual.splitlines())}
            self.assertEqual(rows["wash"]["status"], "REJECTED")
            self.assertEqual(rows["wash2"]["parent"], "wash")
            self.assertEqual(rows["watch"]["status"], "UNKNOWN")

    def test_cli_and_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, scope, report = (Path(tmp) / p for p in ("db", "scope", "report"))
            copy = Ledger(db)
            self.log.db.backup(copy.db)
            copy.close()
            before = db.read_bytes()
            scope.write_text(json.dumps(self.scope))

            def run(raw):
                report.write_text(raw)
                return subprocess.run([sys.executable, "-B", "scripts/trials.py", str(db),
                                       "handoff", str(scope), str(report)],
                                      capture_output=True, text=True)

            raw = json.dumps(dict(self.key, results=self.results))
            self.assertEqual(run(raw).returncode, 0)
            self.assertEqual(run(raw.replace("REJECTED", "RETAINED")).returncode, 1)
            self.assertEqual(run(raw.replace('"ink":', '"ink":[], "ink":')).returncode, 2)
            self.assertEqual(db.read_bytes(), before)
