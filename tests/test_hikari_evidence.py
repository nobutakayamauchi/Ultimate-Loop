"""Synthetic observations only. This example never schedules work or scores video."""
import unittest
from dataclasses import dataclass, replace

from scripts.trials import Ledger


SCOPE = ("animation", "H1", "REQ1", "v2")
NEEDED = ("anatomy", "motion", "visual", "qa")


@dataclass(frozen=True)
class Receipt:
    role: str
    run: str
    scope: tuple = SCOPE


def review_calls(selected, receipts, required=NEEDED):
    """Compare a frozen request to independent start evidence from the host."""
    if sorted(selected) != sorted(required):
        return "REJECTED", "wrong selection"
    unique = set(receipts)  # repeated references to one execution
    if any(event.scope != SCOPE for event in unique):
        return "CONFLICT", "different project, work, request or revision"
    roles = {event.role for event in unique}
    if roles - set(required):
        return "REJECTED", "additional role"
    if any(not event.run.strip() for event in unique):
        return "UNKNOWN", "missing run ID"
    if len({event.run for event in unique}) < len(unique):
        return "CONFLICT", "one run ID attributed to multiple roles"
    if len(roles) < len(unique):
        return "REJECTED", "multiple starts for one role"
    if roles != set(required):
        return "UNKNOWN", "missing start evidence"
    return "RETAINED", "one observed start per required role"


def motion(start, report, jump):
    """Toy pixel threshold on a pair of synthetic frames."""
    ref = f"toy/{report.scope[-1]}/{report.run}/4s"
    if (report != start or report.role != "motion" or report.scope != SCOPE
            or not report.run.strip()):
        return "UNKNOWN", "no matching motion finding", ref
    return ("RETAINED" if jump <= 2 else "REJECTED", f"shoulder moved {jump}px", ref)


class HikariEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.events = [Receipt(role, f"run-{i}") for i, role in enumerate(NEEDED)]

    def test_selection_or_ledger_start_does_not_prove_dispatch(self):
        self.assertEqual(review_calls(NEEDED, [])[0], "UNKNOWN")
        self.assertEqual(review_calls(NEEDED, self.events[:-1])[0], "UNKNOWN")
        blank = self.events[:-1] + [Receipt("qa", "  ")]
        self.assertEqual(review_calls(NEEDED, blank)[0], "UNKNOWN")

    def test_single_run_cannot_stand_in_for_four_separate_starts(self):
        shared = [Receipt(role, "one-id") for role in NEEDED]
        self.assertEqual(review_calls(NEEDED, shared)[0], "CONFLICT")
        blank = Receipt("motion", "")
        self.assertEqual(motion(blank, blank, 1)[0], "UNKNOWN")

    def test_two_sources_vs_two_executions(self):
        one = self.events[0]
        self.assertEqual(review_calls(NEEDED, self.events + [one])[0], "RETAINED")
        another = replace(one, run="again")
        self.assertEqual(review_calls(NEEDED, self.events + [another])[0], "REJECTED")

    def test_mixed_work_or_revision(self):
        for bad in (("other", "H1", "REQ1", "v2"), ("animation", "H2", "REQ1", "v2"),
                    ("animation", "H1", "REQ2", "v2"),
                    ("animation", "H1", "REQ1", "v1")):
            stale = replace(self.events[-1], scope=bad)
            self.assertEqual(review_calls(NEEDED, self.events[:-1] + [stale])[0], "CONFLICT")

    def test_check_selection_against_remaining_views(self):
        missing = NEEDED[-1:]
        self.assertEqual(review_calls(NEEDED, self.events[-1:], missing)[0], "REJECTED")
        self.assertEqual(review_calls(missing, self.events)[0], "REJECTED")
        self.assertEqual(review_calls(missing, self.events, missing)[0], "REJECTED")
        self.assertEqual(review_calls(missing, self.events[-1:], missing)[0], "RETAINED")
        self.assertEqual(review_calls((), [], ())[0], "RETAINED")

    def test_bind_motion_report_to_run(self):
        start = self.events[1]
        self.assertEqual(motion(start, start, 2)[0], "RETAINED")
        self.assertEqual(motion(start, replace(start, run="other"), 2)[0], "UNKNOWN")
        self.assertEqual(motion(start, self.events[-1], 2)[0], "UNKNOWN")

    def test_execution_and_output_are_different_trials(self):
        ledger = Ledger(":memory:")
        self.addCleanup(ledger.close)
        manifest = ("calls", "qa", "motion", "motion-recheck")
        for trial, criterion, parent in (
            ("calls", "one host receipt per required role", None),
            ("qa", "automated checks pass", None),
            ("motion", "shoulder jump <= 2px at 4s", None),
            ("motion-recheck", "shoulder jump <= 2px at 4s", "motion"),
        ):
            ledger.plan(trial, "H1", "animation/v2", criterion,
                        origin="SYNTHETIC", parent=parent)
        ledger.run("calls", lambda: (*review_calls(NEEDED, self.events), "toy/starts"))
        ledger.run("qa", lambda: ("RETAINED", "all checks passed", "toy/v2/tests"))
        start = self.events[1]
        stale = replace(start, scope=("animation", "H1", "REQ1", "v1"))
        ledger.run("motion", lambda: motion(start, stale, 1))
        ledger.run("motion-recheck", lambda: motion(start, start, 3))
        self.assertFalse(any(ledger.check(manifest).values()))
        report = ledger.coverage(
            candidate="H1", conditions="animation/v2", origin="SYNTHETIC",
            criteria=["one host receipt per required role", "automated checks pass",
                      "shoulder jump <= 2px at 4s", "natural at normal speed"],
            links=[["one host receipt per required role", "REQ1", "calls"],
                   ["automated checks pass", "REQ1.qa", "qa"],
                   ["shoulder jump <= 2px at 4s", "REQ1.motion", "motion"],
                   ["shoulder jump <= 2px at 4s", "REQ1.motion", "motion-recheck"]])
        self.assertEqual(report["unassigned"], ["natural at normal speed"])
        self.assertEqual(report["unmeasured"], {"motion": "UNKNOWN"})
        self.assertEqual(report["observed"]["motion-recheck"], "REJECTED")
        rows = ledger.rows()
        self.assertEqual([row["status"] for row in rows],
                         ["RETAINED", "RETAINED", "UNKNOWN", "REJECTED"])
        self.assertEqual(rows[-1]["parent"], "motion")
        self.assertEqual(rows[-2]["evidence"], "toy/v1/run-1/4s")
