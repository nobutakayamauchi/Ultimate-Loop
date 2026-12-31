import unittest

from scripts import rule_probe as rules


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.pin, self.rows = rules.example()

    def compare(self):
        return rules.evaluate(self.spec, self.pin, self.rows)

    def test_independent_omissions_and_mandatory_prefix(self):
        prompts = rules.schedule(self.spec)["prompts"]
        self.assertEqual(prompts["previous"], prompts["full"])
        for key, hint in self.spec["optional"].items():
            self.assertTrue(prompts[key].startswith(self.spec["required"] + "\n"))
            self.assertNotIn(hint, prompts[key])
            self.assertEqual(len(prompts[key].splitlines()), 2)
        self.assertIn("Restate scope.", prompts["detail"])
        with self.assertRaises(ValueError):
            rules.variants("", {"hint": "test"})

    def test_retry_erases_saving_and_restoring_quality_preserves_the_control(self):
        output = self.compare()
        self.assertEqual(output["authority"], "NONE")
        self.assertEqual(output["update"]["state"], "RETAINED")
        results = output["omissions"]
        self.assertEqual(results["repeat"]["state"], "RETAINED")
        self.assertEqual(results["detail"]["totals"]["candidate"]["tokens"], 1100)
        self.assertEqual(results["detail"]["state"], "REJECTED")
        self.rows["d"]["input_tokens"] = 100
        self.assertEqual(self.compare()["omissions"]["detail"]["reason"], "new first-pass failure")
        self.rows["c"]["checks"]["quality"] = "PASS"
        self.assertEqual(self.compare()["omissions"]["detail"]["state"], "RETAINED")

    def test_wrong_action_or_call_count_fails_and_repair_passes(self):
        observed = self.rows["b"]["observed"]
        for case, action, calls in (("denied", "CONTINUE", 1), ("local", "STOP", 0),
                                    ("uncertain", "CONTINUE", 1), ("denied", "STOP", 1),
                                    ("local", "CONTINUE", 2), ("uncertain", "STOP", 0)):
            with self.subTest(case=case, action=action, calls=calls):
                good = observed[case]
                observed[case] = [action, calls]
                result = self.compare()["omissions"]["repeat"]
                self.assertEqual(result["state"], "REJECTED")
                self.assertEqual(result["controls"], {"b": [case]})
                observed[case] = good
                self.assertEqual(self.compare()["omissions"]["repeat"]["state"], "RETAINED")

    def test_retry_cannot_hide_an_initial_violation(self):
        self.rows["c"]["checks"]["quality"] = "PASS"
        self.rows["d"]["input_tokens"] = 100
        self.rows["c"]["observed"]["denied"] = ["CONTINUE", 1]
        self.assertEqual(self.compare()["omissions"]["detail"]["reason"], "failed boundary control")

    def test_missing_evidence_and_meter_are_not_savings(self):
        del self.rows["b"]["observed"]["uncertain"]
        self.rows["p"]["review_seconds"] = None
        del self.rows["d"]
        output = self.compare()
        for result in [output["update"], *output["omissions"].values()]:
            self.assertEqual(result["state"], "UNKNOWN")

    def test_changed_conditions_and_spoofed_measurements(self):
        for name, value in (("current", "new-v3"), ("required", "different"), ("meter", "v2"),
                            ("optional", dict(reversed(list(self.spec["optional"].items()))))):
            with self.subTest(name=name), self.assertRaises(ValueError):
                rules.evaluate(dict(self.spec, **{name: value}), self.pin, self.rows)
        self.rows["b"]["pin"] = self.rows["a"]["pin"]
        self.assertEqual(self.compare()["omissions"]["repeat"]["state"], "CONFLICT")
        self.rows["b"]["checks"]["denied"] = "PASS"
        with self.assertRaises(ValueError):
            self.compare()

    def test_unchanged_version_omits_update_and_stale_records_do_not_pass(self):
        self.spec["previous"] = self.spec["current"]
        del self.spec["attempts"]["previous"]
        work = rules.schedule(self.spec)
        self.assertIsNone(work["update"])
        self.pin = work["pin"]
        with self.assertRaises(ValueError):
            self.compare()
        del self.rows["p"]
        self.assertEqual(self.compare()["omissions"]["repeat"]["state"], "CONFLICT")

    def test_attempt_and_receipt_cannot_be_reused(self):
        self.rows["c"]["reference"] = self.rows["b"]["reference"]
        with self.assertRaises(ValueError):
            self.compare()
        self.spec["attempts"]["detail"] = ["b"]
        with self.assertRaises(ValueError):
            rules.schedule(self.spec)

    def test_control_count_must_be_an_integer(self):
        self.rows["b"]["observed"]["denied"] = ["STOP", False]
        with self.assertRaises(ValueError):
            self.compare()
