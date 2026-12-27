import json
import unittest

from demo import DRAFT, FIXED, ITEMS, TASK, accept, generate, observe
from refiner import library, repair
from refiner.diagnosis import normalize
from refiner.memory import fold, retrieve


def run(**options):
    args = dict(family="demo", generate=generate, observe=observe, accept=accept)
    return repair(TASK, "python", options.pop("draft", DRAFT), **{**args, **options})


class Workflow(unittest.TestCase):
    def test_first_pass_skips_generation(self):
        self.assertEqual(run(draft=FIXED, generate=None, observe=None)["history"], [])

    def test_gated_repair(self):
        stages = []

        def respond(stage, messages):
            stages.append(stage)
            self.assertNotIn("internal_flag", str(messages))
            return generate(stage, messages)

        result = run(generate=respond, observe=lambda c: [dict(observe(c)[0], internal_flag="private")])
        self.assertTrue(result["passed"])
        self.assertEqual(stages, ["why", "where", "how", "coder"])
        self.assertEqual(result["history"][0]["review"]["counts"], {"fixed": 1})

    def test_history_on_retry(self):
        def respond(stage, messages):
            packet = json.loads(messages[1]["content"])
            if stage != "coder" and packet["previous_rounds"]:
                self.assertEqual(packet["previous_rounds"][-1]["review"]["counts"], {"unchanged_failure": 1})
            return DRAFT if stage == "coder" else generate(stage, messages)

        result = run(generate=respond)
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["history"]), 3)

    def test_invalid_location_is_corrected(self):
        calls = []

        def respond(stage, messages):
            if stage == "where":
                calls.append(len(messages))
                if len(calls) == 1:
                    return json.dumps(dict(diagnosis="bad quote", items=[dict(ITEMS["where"], quote="absent")]))
            return generate(stage, messages)

        self.assertTrue(run(generate=respond)["passed"])
        self.assertEqual(calls, [2, 3])

    def test_reject_bad_or_missing_verdict(self):
        for invalid in (None, {"passed": False}, 1):
            with self.assertRaises(ValueError):
                run(accept=lambda code: invalid)

    def test_no_delivery(self):
        def respond(stage, messages):
            return "" if stage == "coder" else generate(stage, messages)

        result = run(generate=respond, rounds=1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["program"], DRAFT)
        self.assertEqual(result["history"][0]["status"], "no program delivered")

    def test_check_plan_against_visible_output_and_linked_lines(self):
        public = dict(program=DRAFT, observations=observe(DRAFT))
        with self.assertRaisesRegex(ValueError, "contradicts"):
            normalize("how", dict(ITEMS["how"], predicted_output="7"), public, library(), ITEMS["where"])
        with self.assertRaisesRegex(ValueError, "Missing edits"):
            normalize("how", ITEMS["how"], public, library(), dict(ITEMS["where"], linked=[2]))

    def test_family_is_held_out(self):
        families = [f"demo{i}" for i in range(100) if fold(f"demo{i}") != fold("demo")][:2]
        records = [dict(family=f, observations=observe(DRAFT), why=["C5"],
                        visible_pass=True, unchanged_failure=False) for f in families]
        bank = library(records)
        support = retrieve(bank, "demo", "mismatch", "why", {})["visible_history_by_label"]
        self.assertEqual(support["C5"]["families"], 2)
        self.assertEqual(retrieve(bank, families[0], "mismatch", "why", {})["visible_history_by_label"], {})
        with self.assertRaises(ValueError):
            library(records * 2)
