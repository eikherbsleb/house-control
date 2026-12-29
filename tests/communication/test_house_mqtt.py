import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "mqtt"))

import house_mqtt
import revpi_agent

CONFIG = {
    "sites": {"htk59": {"ha": {"url": "http://10.0.0.5"},
                        "revpi": {"host": "10.0.0.6", "user": "pi", "hostname": "RevPi"}}},
    "mqtt": {"base_topic": "house", "username": "revpi", "send_interval": 5},
    "channels": [{"name": "light_rum1", "type": "light", "io": "O_1"},
                 {"name": "btn_rum1_1", "type": "button", "io": "I_1"}],
    "actions": [{"button": "btn_rum1_1", "toggle": "light_rum1"}],
}
house_mqtt.validate_config(CONFIG)


class Fake:
    """A step that needs doing until its action has run."""

    def __init__(self, needed=True, works=True):
        self.needed, self.works, self.applied = needed, works, 0

    def check(self):
        if not self.needed:
            return None
        return house_mqtt.Plan(["something"], "fix it", self.apply)

    def apply(self):
        self.applied += 1
        self.needed = not self.works


def run(fakes, answers=(), dry_run=False, needs=()):
    """Run the fakes as steps 0, 1, ...; the last one depends on `needs`."""
    steps = [house_mqtt.Step(str(i), f"step {i}", "setup", "both", fake.check,
                             needs if i == len(fakes) - 1 else ())
             for i, fake in enumerate(fakes)]
    answers, asked, lines = iter(answers), [], []

    def ask(question):
        asked.append(question)
        return next(answers)

    code = house_mqtt.run(steps, ask, dry_run, lines.append)
    return code, len(asked), "\n".join(lines)


class RunnerTest(unittest.TestCase):
    def test_acts_only_after_yes(self):
        fake = Fake()
        self.assertEqual(run([fake], ["y"])[:2], (0, 1))
        self.assertEqual(fake.applied, 1)

    def test_enter_and_no_skip(self):
        for answer in ("", "n"):
            fake = Fake()
            self.assertEqual(run([fake], [answer])[0], 1)
            self.assertEqual(fake.applied, 0, answer)

    def test_asks_again_after_an_unknown_answer(self):
        fake = Fake()
        self.assertEqual(run([fake], ["something else", "y"])[:2], (0, 2))
        self.assertEqual(fake.applied, 1)

    def test_quit_stops_the_remaining_steps(self):
        first, second = Fake(), Fake()
        self.assertEqual(run([first, second], ["q"])[:2], (1, 1))
        self.assertEqual((first.applied, second.applied), (0, 0))

    def test_finished_step_is_not_asked(self):
        self.assertEqual(run([Fake(needed=False)])[:2], (0, 0))

    def test_dry_run_never_asks_or_acts(self):
        fake = Fake()
        self.assertEqual(run([fake], dry_run=True)[:2], (1, 0))
        self.assertEqual(fake.applied, 0)

    def test_skipping_blocks_dependent_steps(self):
        first, second = Fake(), Fake()
        code, asked, output = run([first, second], ["n"], needs=("0",))
        self.assertEqual((code, asked, second.applied), (1, 1, 0))
        self.assertIn("Blocked: needs 'step 0'", output)

    def test_stops_when_the_action_did_not_help(self):
        first, second = Fake(works=False), Fake()
        code, asked, output = run([first, second], ["y", "y"])
        self.assertEqual((code, asked, second.applied), (1, 1, 0))
        self.assertIn("still fails", output)


class ConfigFileTest(unittest.TestCase):
    ORIGINAL = ("[DEFAULT]\nautostart = 1\n\n[MQTT]\nmqtt = 0\n# note\n"
                "basetopic = revpi0000\npassword =\n\n[XMLRPC]\nxmlrpc = 1\n")

    def test_changes_only_the_requested_mqtt_keys(self):
        values = {"mqtt": "1", "password": "secret", "write_outputs": "1"}
        self.assertEqual(
            revpi_agent.set_mqtt(self.ORIGINAL, values),
            "[DEFAULT]\nautostart = 1\n\n[MQTT]\nmqtt = 1\n# note\n"
            "basetopic = revpi0000\npassword = secret\nwrite_outputs = 1\n\n"
            "[XMLRPC]\nxmlrpc = 1\n")

    def test_adds_a_missing_section(self):
        text = revpi_agent.set_mqtt("[DEFAULT]\nautostart = 1\n", {"mqtt": "1"})
        self.assertEqual(text, "[DEFAULT]\nautostart = 1\n\n[MQTT]\nmqtt = 1\n")


class DesiredStateTest(unittest.TestCase):
    def test_automation_targets_the_entity_that_discovery_creates(self):
        entities = {m["default_entity_id"]: m for m in house_mqtt.discovery(CONFIG).values()}
        automation, = house_mqtt.automations(CONFIG).values()
        target = automation["actions"][0]["target"]["entity_id"]
        self.assertEqual(entities[target]["command_topic"], "house/set/O_1")
        self.assertEqual(automation["triggers"][0]["topic"], "house/event/I_1")

    def test_revpi_connects_to_the_ha_host_without_the_web_port(self):
        site = {"ha": {"url": "http://10.0.0.5:8123"}}
        settings = house_mqtt.mqtt_settings(CONFIG, site, "pw")
        self.assertEqual((settings["broker_address"], settings["port"]), ("10.0.0.5", "1883"))

    def test_rejects_an_action_on_the_wrong_channel_type(self):
        config = copy.deepcopy(CONFIG)
        config["actions"] = [{"button": "light_rum1", "toggle": "btn_rum1_1"}]
        with self.assertRaisesRegex(house_mqtt.StepError, "not a button"):
            house_mqtt.validate_config(config)

    def test_rejects_two_channels_on_one_io(self):
        config = copy.deepcopy(CONFIG)
        config["channels"].append({"name": "other", "type": "light", "io": "O_1"})
        with self.assertRaisesRegex(house_mqtt.StepError, "used twice"):
            house_mqtt.validate_config(config)


class OutputCheckTest(unittest.TestCase):
    def house(self, pitest_output):
        config = copy.deepcopy(CONFIG)
        config["test_on_seconds"] = 0
        house = house_mqtt.House(config, config["sites"]["htk59"], None)

        def call(action, **request):
            process = SimpleNamespace(stdout=pitest_output)
            with patch.object(revpi_agent, "run", lambda *command: process):
                return revpi_agent.read(request)

        house.revpi.call = call
        return house

    def test_fails_when_the_process_image_did_not_follow(self):
        channel = {"name": "light_rum1", "io": "O_1"}
        with patch("builtins.print"):
            self.house("Bit value: 1\n").hold(channel, "1")
            with self.assertRaisesRegex(house_mqtt.StepError, "O_1 = 0, not 1"):
                self.house("Bit value: 0\n").hold(channel, "1")


if __name__ == "__main__":
    unittest.main()
