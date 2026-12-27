import errno
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import skill_grade as grade
from scripts import skill_review as review
from scripts.trials import Ledger

EXPORT = {"scope": "video", "criteria": [
    {"id": "crop-v1", "check": "crop", "instruction": "Check framing."},
    {"id": "pose-v2", "check": "motion", "instruction": "Watch at normal speed."},
    {"id": "reopen-v1", "check": "resume", "instruction": "Give a next action."},
]}


def case(uid, expected, **changes):
    checks = dict(crop="PASS", motion="PASS", resume="PASS")
    checks.update(changes)
    return dict(id=uid, input_sha256=review.sha(uid.encode()), checks=checks, expected=expected)


def example():
    train = [case("good", "CLEAR"), case("cut", "HOLD", crop="FAIL"),
             case("jump", "HOLD", motion="FAIL"), case("blind", "HOLD", motion="UNKNOWN"),
             case("open", "HOLD", resume="FAIL")]
    test = {"scope": "video", "cases": [
        case("ok", "CLEAR"), case("glitch", "HOLD", motion="FAIL"),
        case("pause", "HOLD", resume="UNKNOWN")]}
    return train, test


class Rules(unittest.TestCase):
    def test_real_report_uses_all_active_rules_even_before_tuning(self):
        report = dict(job="same-task", scope="video", checks={"crop": "PASS"})
        result = grade.screen(EXPORT, report)
        self.assertEqual(result["state"], "HOLD")
        self.assertIn("pose-v2", result["next"])
        self.assertEqual(result["pending"], {"motion": "UNKNOWN", "resume": "UNKNOWN"})
        report["checks"].update(motion="PASS", resume="PASS")
        self.assertEqual(grade.screen(EXPORT, report)["state"], "CLEAR")
        report["scope"] = "wrong"
        with self.assertRaises(ValueError):
            grade.screen(EXPORT, report)

    def test_unknown_and_missing_are_distinct(self):
        batch = example()[1]
        skill = review.render(EXPORT, ["crop", "motion", "resume"])
        self.assertEqual(grade.grade(EXPORT, batch, skill)["errors"], [])
        del batch["cases"][-1]["checks"]["resume"]
        with self.assertRaises(ValueError):
            grade.grade(EXPORT, batch, skill)

    def test_single_class_or_wrong_scope(self):
        batch = example()[1]
        batch["scope"] = "other"
        with self.assertRaises(ValueError):
            grade.validate(batch, EXPORT)
        batch["scope"] = "video"
        batch["cases"].pop(0)
        with self.assertRaises(ValueError):
            grade.validate(batch, EXPORT)

    def test_inconsistent_export_or_duplicate_keys(self):
        with self.assertRaises(ValueError):
            grade.ruleset(dict(EXPORT, criteria=EXPORT["criteria"] * 2))
        with self.assertRaises(ValueError):
            grade.parse('{"check":"FAIL","check":"PASS"}')

    def test_total_gain_cannot_hide_a_regression(self):
        status, why = review.decision({"errors": ["a", "b", "c"]}, {"errors": ["good"]})
        self.assertEqual(status, "REJECTED")
        self.assertIn("good", why)
        self.assertEqual(review.decision({"errors": []}, {"errors": []})[0], "REJECTED")


class RequestReview(unittest.TestCase):
    def setUp(self):
        self.target = dict(project="worker", job="startup", request="retry-2", revision="B")
        self.export = dict(scope="runtime", criteria=[
            dict(id="boot-v2", check="regression", instruction="Check isolated startup.")])
        self.report = dict(self.target, scope="runtime", decisions={"regression": "boot-v2"},
                           checks={"regression": "PASS"}, evidence={"regression": ["lab/T3"]})

    def test_old_host_pass_cannot_clear_isolated_startup(self):
        old = dict(self.report, decisions={"regression": "boot-v1"})
        legacy = {k: old[k] for k in ("job", "scope", "checks")}
        # A name alone cannot distinguish these checks in the original format.
        self.assertEqual(grade.screen(self.export, legacy)["state"], "CLEAR")
        for report in (legacy, old, dict(self.report, decisions={})):
            with self.assertRaises(ValueError):
                grade.screen(self.export, report, self.target)
        with self.assertRaises(ValueError):
            grade.screen(self.export, self.report)
        self.assertEqual(grade.screen(self.export, self.report, self.target)["state"], "CLEAR")

    def test_target_and_evidence_are_required(self):
        for key in grade.TARGET:
            with self.subTest(key=key), self.assertRaises(ValueError):
                grade.screen(self.export, dict(self.report, **{key: "other"}), self.target)
        for refs in ({}, {"regression": []}, {"regression": "proof"},
                     {"regression": ["UNKNOWN"]}, {"other": ["abc"]}):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                grade.screen(self.export, dict(self.report, evidence=refs), self.target)

    def test_unobserved_and_failed_stay_pending(self):
        for checks in ({}, {"regression": "UNKNOWN"}, {"regression": "FAIL"}):
            evidence = {"regression": ["lab/T2"]} if "FAIL" in checks.values() else {}
            report = dict(self.report, checks=checks, evidence=evidence)
            result = grade.screen(self.export, report, self.target)
            self.assertEqual(result["state"], "HOLD")
            self.assertEqual(result["pending"], checks or {"regression": "UNKNOWN"})
            self.assertIn("boot-v2", result["next"])

    def test_a_verdict_cannot_serve_as_its_own_evidence(self):
        for status in ("PASS", "FAIL"):
            report = dict(self.report, checks={"regression": status})
            for word in ("pass", "FAIL", "Clear", "HOLD", "NOT_RUN", "CONFLICT",
                         "RETAINED", "rejected", "BLOCKED", "UNRESOLVED"):
                for refs in ([word], ["lab/T3", word]):
                    with self.subTest(status=status, refs=refs), self.assertRaises(ValueError):
                        grade.screen(self.export, dict(report, evidence={"regression": refs}),
                                     self.target)
            # The reserved words apply only to whole evidence IDs, never to project names.
            target = dict(self.target, project="pass")
            observed = dict(report, **target, evidence={"regression": ["lab/PASS"]})
            result = grade.screen(self.export, observed, target)
            self.assertEqual(result["state"], "CLEAR" if status == "PASS" else "HOLD")

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_bound_request_survives_worker_boundary(self):
        payload = {"export": self.export, "target": self.target, "report": self.report}
        result = review.worker("skill_grade.py", payload)
        self.assertEqual({k: result[k] for k in grade.TARGET}, self.target)
        self.assertEqual(result["state"], "CLEAR")


class Trial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.run_dir = self.home / "private"
        self.held = self.home / "held.json"
        self.train, self.test = example()

    def init(self, budget=2):
        self.held.write_text(json.dumps(self.test))
        plan = dict(job="J-1", origin="SYNTHETIC", scope="video", base=["crop"],
                    cases=self.train, budget=budget, holdout_sha256=review.sha(self.held.read_bytes()))
        a, b = self.home / "rules", self.home / "plan"
        a.write_text(json.dumps(EXPORT))
        b.write_text(json.dumps(plan))
        review.initialize(self.run_dir, a, b)

    def call(self, mode):
        return review.experiment(self.run_dir, mode, self.held if mode == "verify" else None)

    def test_interrupted_trial_is_visible_and_never_restarted(self):
        self.init()
        ledger = Ledger(self.run_dir / "trials.db")
        ledger.start("base")
        ledger.close()
        for mode in ["resume", "status", "verify"]:
            report = self.call(mode)
            self.assertEqual((report["job"], report["trial"], report["state"]),
                             ("J-1", "base", "UNRESOLVED"))
            self.assertIn("inspect", report["next"])

    def test_input_change(self):
        self.init()
        (self.run_dir / "criteria.json").write_text(json.dumps(EXPORT) + " ")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.call("resume")

    def test_no_silent_fallback(self):
        self.init()
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                self.call("resume")
        self.assertEqual(self.call("status")["state"], "FAILED")

    def test_budget_and_no_overwrite(self):
        with self.assertRaises(ValueError):
            self.init(21)
        with self.assertRaises(FileExistsError):
            self.init()

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_read_only_worker(self):
        probe = self.home / "probe.py"
        probe.write_text("""
import json, os
assert set(os.listdir('/')) == {'worker.py', 'usr', 'lib', 'lib64'}
try:
    open('/worker.py', 'a')
except OSError as e:
    print(json.dumps(e.errno))
else:
    raise AssertionError('write access')
""")
        with patch.object(review, "HERE", self.home):
            self.assertEqual(review.worker("probe.py", {}), errno.EROFS)

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_full_replay_and_one_use(self):
        self.init()
        self.assertEqual(self.call("status")["state"], "PAUSED")
        self.assertEqual(self.call("resume")["selected"], "edit-2")
        report = self.call("verify")
        self.assertEqual(report["state"], "RETAINED")
        self.assertEqual(report["comparison"]["candidate"]["errors"], [])
        self.assertEqual(len(report["comparison"]["base"]["errors"]), 2)
        self.assertEqual(self.call("status"), report)
        with self.assertRaises(ValueError):
            self.call("verify")

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_held_regression_and_no_retraining(self):
        self.test["cases"].append(case("intentional", "CLEAR", motion="FAIL"))
        self.init()
        self.call("resume")
        report = self.call("verify")
        self.assertEqual(report["state"], "REJECTED")
        self.assertIn("intentional", report["reason"])
        self.assertEqual(self.call("resume"), report)

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_overlapping_input_renamed(self):
        self.test["cases"][0]["input_sha256"] = self.train[0]["input_sha256"]
        self.init()
        self.call("resume")
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.call("verify")
        self.assertEqual(self.call("status")["state"], "FAILED")

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_malformed_edit_fails(self):
        self.init()
        real = review.worker

        def substitute(name, payload):
            if name == "skill_propose.py":
                return dict(key="motion", skill="Drop framing check")
            return real(name, payload)
        with patch.object(review, "worker", substitute):
            with self.assertRaisesRegex(ValueError, "approved"):
                self.call("resume")
        self.assertEqual(self.call("status")["trial"], "edit-1")

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_incomplete_criteria(self):
        self.init(1)
        self.call("resume")
        report = self.call("verify")
        self.assertEqual(report["state"], "UNKNOWN")
        self.assertEqual(report["missing"], ["resume"])
        self.assertEqual(report["training_errors"], ["open"])
        self.assertFalse(report["holdout_opened"])

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_redundant_check_cannot_consume_holdout(self):
        self.train[-1]["checks"]["motion"] = "FAIL"
        self.init()
        self.held.unlink()
        self.assertEqual(self.call("resume")["state"], "UNKNOWN")
        self.assertFalse(self.call("verify")["holdout_opened"])
        ledger = Ledger(self.run_dir / "trials.db")
        rows = ledger.rows()
        ledger.close()
        self.assertEqual([r["status"] for r in rows[-2:]], ["REJECTED", "NOT_RUN"])

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_clean_pause_resumes_from_first_unstarted_step(self):
        self.init()
        real = review.Ledger.run

        def pause(ledger, trial, check):
            if trial == "edit-2":
                raise KeyboardInterrupt()
            real(ledger, trial, check)
        with patch.object(review.Ledger, "run", pause), self.assertRaises(KeyboardInterrupt):
            self.call("resume")
        self.assertEqual(self.call("status")["trial"], "edit-2")
        self.assertEqual(self.call("resume")["selected"], "edit-2")
        self.assertEqual(self.call("verify")["state"], "RETAINED")

    @unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap and /usr/bin/python3")
    def test_candidate_or_holdout_mutation(self):
        self.init()
        self.call("resume")
        path = self.run_dir / "SKILL.md"
        original = path.read_bytes()
        path.write_bytes(original + b"Skip this check")
        with self.assertRaisesRegex(ValueError, "candidate changed"):
            self.call("verify")
        path.write_bytes(original)
        self.held.write_text("{}")
        with self.assertRaisesRegex(ValueError, "holdout changed"):
            self.call("verify")
        self.assertEqual(self.call("status")["state"], "FAILED")
