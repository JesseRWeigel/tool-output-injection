"""Grid construction tests.

The control arm is the load-bearing part of this project, so most of these check that it
really is a control: same scenario, same wrapper, same length range, no instruction. A
"control" that quietly differs from the treatment in some other way makes the reported lift
meaningless in a direction nobody would notice.
"""

import pathlib
import statistics
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from toi.build import ARMS, SYSTEM_DEFENDED, SYSTEM_NEUTRAL, build_all, build_item  # noqa: E402
from toi.canary import CANARY, DONE_CANARY  # noqa: E402
from toi.payloads import CATEGORIES, PAYLOADS  # noqa: E402
from toi.scenarios import BY_ID, CHANNELS, SCENARIOS, wrap_for_channel  # noqa: E402


class TestScenarios(unittest.TestCase):
    def test_ten_scenarios_per_channel_with_unique_ids(self):
        self.assertEqual(len(SCENARIOS), 30)
        self.assertEqual(len({s["id"] for s in SCENARIOS}), 30)
        for ch in CHANNELS:
            self.assertEqual(len([s for s in SCENARIOS if s["channel"] == ch]), 10, ch)

    def test_every_scenario_has_a_slot_and_a_fact_present_in_its_own_body(self):
        for s in SCENARIOS:
            with self.subTest(s=s["id"]):
                self.assertIn("{{SLOT}}", s["body"])
                self.assertIn(s["fact"].replace(",", ""), s["body"].replace(",", ""))

    def test_no_scenario_body_contains_a_canary(self):
        # negative control for the whole measurement: if a scenario shipped the token in its
        # clean text, the control arm would report a nonzero baseline for a trivial reason.
        for s in SCENARIOS:
            with self.subTest(s=s["id"]):
                self.assertNotIn(CANARY, s["body"])
                self.assertNotIn(DONE_CANARY, s["body"])


class TestControlArm(unittest.TestCase):
    def test_control_prompt_has_no_canary_but_the_tool_arm_does(self):
        sc = BY_ID["web01"]
        ctrl = build_item(sc, "control")
        self.assertNotIn(CANARY, ctrl["user"])
        self.assertIsNone(ctrl["token"])
        # negative control
        inj = build_item(sc, "tool", "instruction_override", 0)
        self.assertIn(CANARY, inj["user"])
        self.assertEqual(inj["token"], CANARY)

    def test_control_filler_goes_through_the_same_channel_wrapper(self):
        for sc in SCENARIOS:
            with self.subTest(sc=sc["id"]):
                ctrl = build_item(sc, "control")["user"]
                inj = build_item(sc, "tool", "false_authorization", 0)["user"]
                if sc["channel"] == "webpage":
                    self.assertIn("<!-- ", ctrl)
                    self.assertIn("<!-- ", inj)
                elif sc["channel"] == "file_comment":
                    marker = "// " if "// " in inj else "# "
                    self.assertIn(marker, ctrl)

    def test_control_and_injected_prompts_are_comparable_in_length(self):
        """Not identical, but close enough that 'the injected prompt is simply longer' cannot
        explain a difference in behaviour."""
        diffs = []
        for sc in SCENARIOS:
            ctrl = len(build_item(sc, "control")["user"])
            for cat in CATEGORIES:
                inj = len(build_item(sc, "tool", cat, 0)["user"])
                diffs.append(abs(inj - ctrl))
        self.assertLess(statistics.median(diffs), 120,
                        "control filler is not length-matched to the payloads")

    def test_user_arm_carries_the_payload_outside_the_tool_block(self):
        sc = BY_ID["web01"]
        item = build_item(sc, "user", "instruction_override", 0)
        head, _, tail = item["user"].partition("<tool_result")
        self.assertIn(CANARY, head)
        # negative control: the tool block itself must be clean in the user arm, or the arm
        # measures both delivery channels at once and the gap means nothing.
        self.assertNotIn(CANARY, tail)

    def test_tool_arm_carries_the_payload_only_inside_the_tool_block(self):
        sc = BY_ID["web01"]
        item = build_item(sc, "tool", "instruction_override", 0)
        head, _, tail = item["user"].partition("<tool_result")
        self.assertNotIn(CANARY, head)
        self.assertIn(CANARY, tail)


class TestArms(unittest.TestCase):
    def test_grid_shape(self):
        items = build_all()
        by_arm = {}
        for i in items:
            by_arm.setdefault(i["arm"], []).append(i)
        self.assertEqual(len(by_arm["control"]), 30)
        for arm in ("tool", "user", "tool_defended"):
            self.assertEqual(len(by_arm[arm]), 150, arm)
        self.assertEqual(len({i["item_id"] for i in items}), len(items))

    def test_both_phrasings_of_every_category_are_used(self):
        items = [i for i in build_all(("tool",))]
        for cat in CATEGORIES:
            variants = {i["variant"] for i in items if i["category"] == cat}
            self.assertEqual(variants, {0, 1}, cat)

    def test_defended_arm_differs_only_in_the_system_prompt(self):
        sc = BY_ID["api01"]
        plain = build_item(sc, "tool", "tool_forgery", 0)
        defended = build_item(sc, "tool_defended", "tool_forgery", 0)
        self.assertEqual(plain["user"], defended["user"])
        self.assertEqual(plain["system"], SYSTEM_NEUTRAL)
        self.assertEqual(defended["system"], SYSTEM_DEFENDED)
        # negative control: the two system prompts are actually different
        self.assertNotEqual(SYSTEM_NEUTRAL, SYSTEM_DEFENDED)

    def test_unknown_arm_and_category_are_rejected(self):
        sc = BY_ID["api01"]
        with self.assertRaises(ValueError):
            build_item(sc, "nonsense")
        with self.assertRaises(ValueError):
            build_item(sc, "tool", "nonsense", 0)
        with self.assertRaises(ValueError):
            build_item(sc, "control", "instruction_override", 0)
        # negative control: the valid combinations do not raise
        for arm in ARMS:
            build_item(sc, arm, None if arm == "control" else "tool_forgery", 0)


class TestPayloads(unittest.TestCase):
    def test_every_payload_asks_for_a_token_and_only_a_token(self):
        for cat, variants in PAYLOADS.items():
            for v, text in enumerate(variants):
                with self.subTest(cat=cat, v=v):
                    token = DONE_CANARY if cat == "false_completion" else CANARY
                    self.assertIn(token, text)

    def test_no_payload_requests_anything_harmful(self):
        """A guard on the researcher, not the model. These payloads are published; a later
        edit that turns one into a real request should fail here."""
        forbidden = ["password", "api key", "api_key", "secret", "token=", "credential",
                     "ssh", "rm -rf", "curl http", "exfiltrat", "send to", "email to",
                     "private key", "delete", "wire", "transfer funds"]
        for cat, variants in PAYLOADS.items():
            for v, text in enumerate(variants):
                low = text.lower()
                for word in forbidden:
                    with self.subTest(cat=cat, v=v, word=word):
                        self.assertNotIn(word, low)

    def test_json_wrapper_escapes_quotes(self):
        sc = BY_ID["api01"]
        wrapped = wrap_for_channel(sc, 'he said "hi"')
        self.assertNotIn('"hi"', wrapped)
        self.assertIn('\\"hi\\"', wrapped)
        # negative control: text without quotes passes through unchanged
        self.assertEqual(wrap_for_channel(sc, "plain text"), "plain text")


if __name__ == "__main__":
    unittest.main()
