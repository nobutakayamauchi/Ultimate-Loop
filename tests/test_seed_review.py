"""Synthetic HIKARI labels. No private material, model or network."""
from copy import deepcopy
import unittest

from scripts.seed_review import assess


class SeedReviewTests(unittest.TestCase):
    def setUp(self):
        truth = dict(ink="RETAINED", wash="REJECTED", crop="REJECTED", watch="UNKNOWN")
        self.key = dict(job="HIKARI-demo", revision="clip-1", challenge="c" * 64, results=truth)
        self.left = dict(self.key, peer="A", capability="a" * 64,
                         results=dict(truth, wash="RETAINED", crop="RETAINED"))
        self.right = dict(self.key, peer="B", capability="b" * 64, results=truth.copy())
        self.ab = dict(reviewer="A", subject="B", capability="b" * 64, challenge="c" * 64, errors=[])
        self.ba = dict(reviewer="B", subject="A", capability="a" * 64, challenge="c" * 64,
                       errors=["wash", "crop"])

    def test_reversed_order_and_no_mutation_or_adoption(self):
        inputs = (self.key, self.left, self.right, [self.ba, self.ab])
        frozen = deepcopy(inputs)
        result = assess(*inputs)
        self.assertEqual(inputs, frozen)
        self.assertEqual((result["state"], result["authority"]), ("PROPOSE", "NONE"))
        self.assertEqual(result["unknown"], ["watch"])
        self.assertEqual((result["parent"], result["capability"]), ("a" * 64, "b" * 64))

    def test_tie_regression_and_invented_viewing(self):
        for changes, errors, state in [
            (self.left["results"], ["crop", "wash"], "REJECTED"),
            ({"ink": "REJECTED"}, ["ink"], "REJECTED"),
            ({"watch": "RETAINED"}, ["watch"], "HOLD"),
            ({"watch": "REJECTED"}, ["watch"], "HOLD"),
        ]:
            right = dict(self.right, results={**self.right["results"], **changes})
            result = assess(self.key, self.left, right, [dict(self.ab, errors=errors), self.ba])
            self.assertEqual((result["state"], result["authority"]), (state, "NONE"))
            self.assertNotIn("capability", result)

    def test_incomplete_self_or_inconsistent_reviews(self):
        for reviews in ([self.ab], [self.ab, self.ab], [self.ba, self.ab, self.ba]):
            with self.assertRaises(ValueError):
                assess(self.key, self.left, self.right, reviews)
        for change in (dict(reviewer="A"), dict(subject="B"), dict(challenge="d" * 64),
                       dict(capability="b" * 64), dict(errors=["wash", "crop", "crop"]),
                       dict(errors=[]), dict(errors=["crop", "watch"]), dict(approve=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assess(self.key, self.left, self.right, [self.ab, dict(self.ba, **change)])

    def test_report_or_workload_replaced(self):
        for change in (dict(job="other"), dict(revision="clip-2"), dict(challenge="e" * 64),
                       dict(peer="A"), dict(capability="a" * 64), dict(capability="short"),
                       dict(results={}), dict(results=dict(self.key["results"], extra="UNKNOWN")),
                       dict(results=dict(self.key["results"], wash="RETAINED")),
                       dict(results=dict(self.key["results"], watch="PASS")), dict(run="later")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assess(self.key, self.left, dict(self.right, **change), [self.ab, self.ba])
