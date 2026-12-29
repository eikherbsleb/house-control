#!/usr/bin/env python3
"""Set up, update, deploy and test MQTT between Home Assistant and the RevPi.

Runs on your computer. Every step first checks whether it is needed, then
shows what it would do and asks before doing it.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import secrets as random_secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence
from urllib.parse import urlsplit

try:
    import yaml

    import ha_side
except ImportError as exc:  # pragma: no cover
    sys.exit(f"Missing package ({exc.name}). Run: python -m pip install -r requirements.txt")


SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = SCRIPT_DIR / "mqtt_config.yaml"
AGENT_PATH = SCRIPT_DIR / "revpi_agent.py"
SSH_KEY = Path.home() / ".ssh" / "house_revpi_ed25519"
TYPES = ("light", "switch", "button")
DISCOVERY_FILTER = "homeassistant/+/house_revpi/+/config"
AUTOMATION_PREFIX = "house_mqtt_"


class StepError(RuntimeError):
    """A step could not be checked or done."""


# Configuration and the state it describes

def load_config(path: Path) -> dict[str, Any]:
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise StepError(f"Could not load {path}: {exc}") from exc
    validate_config(config)
    return config


def validate_config(config: Any) -> None:
    def require(condition: Any, message: str) -> None:
        if not condition:
            raise StepError(f"Configuration: {message}")

    def word(value: Any, pattern: str = r"[A-Za-z0-9_]+") -> bool:
        return isinstance(value, str) and re.fullmatch(pattern, value) is not None

    require(isinstance(config, dict), "the file is empty or not a mapping.")
    require(isinstance(config.get("sites"), dict) and config["sites"], "'sites' is missing.")
    for name, site in config["sites"].items():
        require(isinstance(site, dict), f"site '{name}' is empty.")
        ha, revpi = site.get("ha") or {}, site.get("revpi") or {}
        require(str(ha.get("url", "")).startswith(("http://", "https://")),
                f"site '{name}' needs ha.url starting with http:// or https://.")
        require(all(revpi.get(key) for key in ("host", "user", "hostname")),
                f"site '{name}' needs revpi.host, revpi.user and revpi.hostname.")
    settings = config.get("mqtt") or {}
    require(word(settings.get("base_topic")), "mqtt.base_topic must be one word.")
    require(word(settings.get("username")), "mqtt.username must be one word.")
    require(type(settings.get("send_interval")) is int and settings["send_interval"] >= 1,
            "mqtt.send_interval must be a whole number of at least 1.")
    on_seconds = config.setdefault("test_on_seconds", 3)
    require(type(on_seconds) in (int, float) and 0 <= on_seconds <= 60,
            "test_on_seconds must be a number from 0 to 60.")

    require(isinstance(config.get("channels"), list) and config["channels"],
            "'channels' is missing.")
    types: dict[str, str] = {}
    ios: set[str] = set()
    for channel in config["channels"]:
        require(isinstance(channel, dict) and word(channel.get("name"), r"[a-z0-9_]+"),
                "each channel needs a name of a-z, 0-9 and _.")
        name = channel["name"]
        io = channel.setdefault("io", name)
        require(channel.get("type") in TYPES, f"{name}: type must be one of {', '.join(TYPES)}.")
        require(word(io), f"{name}: invalid io name.")
        require(name not in types and io not in ios, f"{name}: name or io is used twice.")
        types[name] = channel["type"]
        ios.add(io)
    config["actions"] = config.get("actions") or []
    for action in config["actions"]:
        require(types.get(action.get("button")) == "button",
                f"action: '{action.get('button')}' is not a button channel.")
        require(types.get(action.get("toggle")) in ("light", "switch"),
                f"action: '{action.get('toggle')}' is not a light or switch channel.")


def channel_map(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {channel["name"]: channel for channel in config["channels"]}


def mqtt_settings(config: dict[str, Any], site: dict[str, Any], password: str) -> dict[str, str]:
    """The [MQTT] section of revpipyload.conf."""
    return {
        "mqtt": "1",
        "basetopic": config["mqtt"]["base_topic"],
        "sendinterval": str(config["mqtt"]["send_interval"]),
        "send_on_event": "1",
        "write_outputs": "1",
        "broker_address": urlsplit(site["ha"]["url"]).hostname,
        "port": str(site["ha"].get("mqtt_port", 1883)),
        "tls_set": "0",
        "username": config["mqtt"]["username"],
        "password": password,
    }


def discovery(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """MQTT discovery messages that create the lights and switches in HA."""
    base = config["mqtt"]["base_topic"]
    messages = {}
    for channel in config["channels"]:
        kind, name, io = channel["type"], channel["name"], channel["io"]
        if kind == "button":
            continue
        messages[f"homeassistant/{kind}/house_revpi/{name}/config"] = {
            "unique_id": f"house_{name}",
            "name": channel.get("label", name),
            "default_entity_id": f"{kind}.{name}",
            "command_topic": f"{base}/set/{io}",
            "state_topic": f"{base}/io/{io}",
            "payload_on": "1",
            "payload_off": "0",
            # Show a command at once; the periodic report corrects it.
            "optimistic": True,
            "device": {"identifiers": ["house_revpi"], "name": "RevPi"},
        }
    return messages


def automations(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    base, channels = config["mqtt"]["base_topic"], channel_map(config)
    result = {}
    for action in config["actions"]:
        button, target = channels[action["button"]], channels[action["toggle"]]
        result[f"{AUTOMATION_PREFIX}{button['name']}_{target['name']}"] = {
            "alias": f"{button['name']} toggles {target['name']}",
            "description": "Managed by house_mqtt.py",
            "triggers": [{"trigger": "mqtt", "topic": f"{base}/event/{button['io']}",
                          "payload": "1"}],
            "conditions": [],
            "actions": [{"action": f"{target['type']}.toggle",
                         "target": {"entity_id": f"{target['type']}.{target['name']}"}}],
            "mode": "queued",
        }
    return result


class Secrets:
    """Tokens and passwords per site, in a file that Git ignores."""

    def __init__(self, path: Path, site: str) -> None:
        self.path, self.site = path, site
        self.data = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) \
            if path.exists() else {}

    def get(self, key: str) -> str | None:
        return self.data.get(self.site, {}).get(key)

    def set(self, key: str, value: str) -> None:
        self.data.setdefault(self.site, {})[key] = value
        self.path.write_text(yaml.safe_dump(self.data), encoding="utf-8")


# RevPi over SSH

class RevPi:
    def __init__(self, settings: dict[str, Any]) -> None:
        self.settings = settings
        self.sudo_is_free: bool | None = None
        self.sudo_password: str | None = None

    def command(self, *options: str) -> list[str]:
        ssh = shutil.which("ssh")
        if ssh is None:
            raise StepError("OpenSSH was not found in PATH.")
        key = ["-i", str(SSH_KEY)] if SSH_KEY.exists() else []
        return [ssh, "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
                *options, *key, "-l", self.settings["user"], self.settings["host"]]

    def key_works(self) -> bool:
        process = subprocess.run(
            [*self.command("-o", "BatchMode=yes"), "true"], capture_output=True, timeout=60)
        if process.returncode == 0:
            return True
        error = process.stderr.decode("utf-8", "replace").strip()
        if "Permission denied" in error:
            return False
        raise StepError(f"SSH failed: {error}\nConnect once with ssh and check the host key.")

    def install_key(self) -> None:
        if not SSH_KEY.exists():
            SSH_KEY.parent.mkdir(exist_ok=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                            "-C", "house_mqtt", "-f", str(SSH_KEY)], check=True)
        public = SSH_KEY.with_name(SSH_KEY.name + ".pub").read_bytes().strip()
        add = "umask 077; mkdir -p .ssh; { echo; cat; } >> .ssh/authorized_keys"
        process = subprocess.run([*self.command(), add], input=public + b"\n", timeout=300)
        if process.returncode:
            raise StepError("The key could not be copied to the RevPi.")

    def call(self, action: str, sudo: bool = False, **arguments: Any) -> Any:
        """Run one action of revpi_agent.py on the RevPi."""
        agent = AGENT_PATH.read_text(encoding="utf-8")
        remote = ["python3", "-c", agent, self.settings["hostname"]]
        payload = json.dumps({"action": action, **arguments}) + "\n"
        if sudo:
            if self.sudo_is_free is None:
                self.call("status")
            if self.sudo_is_free:
                remote = ["sudo", "-n", *remote]
            else:
                if self.sudo_password is None:
                    self.sudo_password = getpass.getpass("  sudo password on the RevPi: ")
                remote = ["sudo", "-S", "-p", "", *remote]
                payload = self.sudo_password + "\n" + payload
        # Bytes, so Windows does not add carriage returns to the password.
        process = subprocess.run(
            [*self.command(), shlex.join(remote)], input=payload.encode("utf-8"),
            stdout=subprocess.PIPE, timeout=900,
        )
        try:
            reply = json.loads(process.stdout.decode("utf-8").strip().splitlines()[-1])
        except (IndexError, ValueError):
            self.sudo_password = None
            raise StepError("SSH or sudo failed on the RevPi.") from None
        if "error" in reply:
            raise StepError(reply["error"])
        if action == "status" and not sudo:
            self.sudo_is_free = reply["ok"]["sudo"]
        return reply["ok"]


# Steps

@dataclass
class Plan:
    """What a step found and what it would do about it."""

    found: list[str]
    action: str
    apply: Callable[[], None]
    verify: bool = True  # check again afterwards


@dataclass
class Step:
    key: str
    title: str
    group: str  # all (always run), setup, deploy, update or test
    unit: str  # ha, revpi or both
    check: Callable[[], Plan | None]  # read-only; None means nothing to do
    needs: tuple[str, ...] = ()


def run(steps: Sequence[Step], ask: Callable[[str], str], dry_run: bool = False,
        out: Callable[[str], None] = print) -> int:
    """Check each step and ask before acting. Return 1 if anything is left undone."""
    unmet: set[str] = set()
    for number, step in enumerate(steps, 1):
        out(f"\n[{number}/{len(steps)}] {step.title}")
        blockers = [s.title for s in steps if s.key in step.needs and s.key in unmet]
        if blockers:
            out(f"  Blocked: needs '{blockers[0]}'.")
            unmet.add(step.key)
            continue
        acting = False
        try:
            plan = step.check()
            if plan is None:
                out("  OK, nothing to do.")
                continue
            for line in plan.found:
                out(f"  Found:  {line}")
            out(f"  Action: {plan.action}")
            if dry_run:
                out("  Dry run: not done.")
                unmet.add(step.key)
                continue
            while True:
                answer = ask("  Proceed? [y]es / [N]o, skip / [q]uit: ").strip().lower()
                if answer in ("", "y", "yes", "n", "no", "q", "quit"):
                    break
                out("  Please answer y, n or q.")
            if answer in ("q", "quit"):
                out("Stopped.")
                return 1
            if answer not in ("y", "yes"):
                out("  Skipped.")
                unmet.add(step.key)
                continue
            acting = True
            plan.apply()
            if plan.verify and step.check() is not None:
                raise StepError("The check still fails after the action.")
            out("  Done.")
        except EOFError:
            out("\nNo answer available. Stopped.")
            return 1
        except Exception as exc:  # any failure is reported against its step
            out(f"  FAILED: {exc or type(exc).__name__}")
            unmet.add(step.key)
            if acting:
                out("Stopped.")
                return 1
    if unmet:
        out(f"\n{len(unmet)} step(s) not completed.")
        return 1
    out("\nAll steps OK.")
    return 0


def wait_until(done: Callable[[], Any], seconds: float, message: str) -> None:
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise StepError(message)
        time.sleep(2)


def check_reach(host: str, port: int) -> None:
    try:
        socket.create_connection((host, port), timeout=10).close()
    except OSError as exc:
        raise StepError(f"{host}:{port} does not answer ({exc}).") from None


class House:
    """The checks and actions for one site."""

    def __init__(self, config: dict[str, Any], site: dict[str, Any], secrets: Secrets) -> None:
        self.config, self.site, self.secrets = config, site, secrets
        self.url = site["ha"]["url"].rstrip("/")
        self.host = urlsplit(self.url).hostname
        self.mqtt_port = site["ha"].get("mqtt_port", 1883)
        self.revpi = RevPi(site["revpi"])
        self.base = config["mqtt"]["base_topic"]
        self.channels = channel_map(config)

    def ha(self) -> ha_side.HomeAssistant:
        token = self.secrets.get("ha_token")
        if not token:
            raise StepError("No access token is saved. Run setup.")
        return ha_side.HomeAssistant(self.url, token)

    def password(self) -> str:
        password = self.secrets.get("mqtt_password")
        if not password:
            raise StepError("No MQTT password is saved. Run setup.")
        if "%" in password:
            raise StepError("RevPiPyLoad cannot read a password containing %.")
        return password

    def broker(self) -> ha_side.Broker:
        return ha_side.Broker(self.host, self.mqtt_port,
                              self.config["mqtt"]["username"], self.password())

    def status(self) -> dict[str, Any]:
        return self.revpi.call("status", names=[c["io"] for c in self.config["channels"]])

    def revpi_action(self, action: str) -> Callable[[], None]:
        return lambda: self.revpi.call(action, sudo=True)

    # setup

    def reach_ha(self) -> None:
        parts = urlsplit(self.url)
        check_reach(self.host, parts.port or (443 if parts.scheme == "https" else 80))

    def reach_revpi(self) -> None:
        check_reach(self.site["revpi"]["host"], 22)

    def token(self) -> Plan | None:
        saved = self.secrets.get("ha_token")
        if saved:
            try:
                if not ha_side.HomeAssistant(self.url, saved).is_admin():
                    raise StepError("The saved token does not belong to an administrator.")
                return None
            except ha_side.HAError:
                pass

        def apply() -> None:
            user = input("  HA user name (empty to paste a token instead): ").strip()
            if user:
                token = ha_side.create_token(
                    self.url, user, getpass.getpass("  HA password: "),
                    lambda: input("  Two-factor code: ").strip())
            else:
                token = getpass.getpass("  Long-lived access token: ").strip()
            if not ha_side.HomeAssistant(self.url, token).is_admin():
                raise StepError("Use an administrator account.")
            self.secrets.set("ha_token", token)

        return Plan(["no working access token is saved"],
                    "log in to HA, create a token and save it in secrets.yaml", apply)

    def ssh_key(self) -> Plan | None:
        if self.revpi.key_works():
            return None
        return Plan(["SSH asks for a password"],
                    f"create {SSH_KEY.name} (without passphrase) if missing and add it "
                    "to the RevPi; asks for the RevPi password", self.revpi.install_key)

    def mqtt_password(self) -> Plan | None:
        if self.secrets.get("mqtt_password"):
            return None
        return Plan(["no MQTT password is saved"],
                    "generate one and save it in secrets.yaml (you type nothing)",
                    lambda: self.secrets.set("mqtt_password", random_secrets.token_urlsafe(18)))

    def wait_for_broker(self) -> None:
        """An app counts as started slightly before the broker accepts connections."""
        def listening() -> bool:
            try:
                check_reach(self.host, self.mqtt_port)
            except StepError:
                return False
            app = self.ha().broker_app()
            return bool(app) and app["state"] == "started"

        wait_until(listening, 90, "The broker did not start. See its log in HA.")

    def broker_app(self) -> Plan | None:
        ha = self.ha()
        app = ha.broker_app()
        if app and app["state"] == "started":
            return None

        def apply() -> None:
            if not app:
                ha.install_broker()
            ha.start_broker()
            self.wait_for_broker()

        if app:
            return Plan(["the broker app is not running"], "start it", apply)
        return Plan(["the broker app is not installed"],
                    "install and start the Mosquitto broker app", apply)

    def broker_login(self) -> Plan | None:
        def accepted() -> bool:
            try:
                self.broker().close()
                return True
            except (ha_side.LoginRejected, OSError):
                return False

        try:
            self.broker().close()
            return None
        except ha_side.LoginRejected as exc:
            reason = str(exc)

        def apply() -> None:
            ha = self.ha()
            ha.set_broker_login(self.config["mqtt"]["username"], self.password())
            ha.restart_broker()
            wait_until(accepted, 90, "The broker still rejects the login.")

        return Plan([f"the broker rejects '{self.config['mqtt']['username']}' ({reason})"],
                    "add this login to the broker app and restart it "
                    "(HA loses MQTT for a moment)", apply)

    def integration(self) -> Plan | None:
        ha = self.ha()
        entries = ha.mqtt_entries()
        if entries:
            if entries[0].get("state") != "loaded":
                raise StepError("The MQTT integration is added but not loaded. Check it in HA.")
            return None
        return Plan(["the MQTT integration is not added"], "add it, using the broker app",
                    ha.add_mqtt_integration)

    def revpipyload(self) -> Plan | None:
        status = self.status()
        if not status["version"] or not status["paho"]:
            return Plan(["RevPiPyLoad or its MQTT library is missing"],
                        "install revpipyload and python3-paho-mqtt",
                        self.revpi_action("install"))
        if not status["active"] or not status["enabled"]:
            return Plan(["the revpipyload service is stopped or not enabled"],
                        "enable and start it (this also runs any PLC program it has)",
                        self.revpi_action("start"))
        return None

    # deploy

    def pictory(self) -> None:
        found = self.status()["channels"]
        problems = []
        for channel in self.config["channels"]:
            io, output = channel["io"], channel["type"] != "button"
            if io not in found:
                problems.append(f"{io} does not exist")
            elif found[io]["output"] != output:
                problems.append(f"{io} is not an {'output' if output else 'input'}")
            elif not found[io]["exported"]:
                problems.append(f"{io} is not marked Export")
        if problems:
            raise StepError("Fix in PiCtory or in mqtt_config.yaml: " + "; ".join(problems))

    def revpi_settings(self) -> Plan | None:
        desired = mqtt_settings(self.config, self.site, self.password())
        current = self.status()["mqtt"]
        if current is None:
            current = self.revpi.call("status", sudo=True)["mqtt"]
        changed = {k: v for k, v in desired.items() if current.get(k, "") != v}
        if not changed:
            return None
        found = [f"{k}: (hidden, differs)" if k == "password"
                 else f"{k}: {current.get(k) or '(empty)'} -> {v}" for k, v in changed.items()]
        return Plan(found, "back up revpipyload.conf, write these settings and restart the "
                    "service (this also restarts any PLC program it runs)",
                    lambda: self.revpi.call("configure", sudo=True, values=desired))

    def entities(self) -> Plan | None:
        desired = discovery(self.config)
        with self.broker() as broker:
            broker.subscribe(DISCOVERY_FILTER)
            current = {t: p for t, p in broker.collect(2).items() if p}
        changes = {t: json.dumps(p) for t, p in desired.items()
                   if t not in current or json.loads(current[t]) != p}
        changes.update({t: "" for t in current if t not in desired})
        if not changes:
            return None
        found = [f"{'remove' if not p else 'change' if t in current else 'add'}: "
                 f"{t.split('/')[1]}.{t.split('/')[3]}" for t, p in changes.items()]

        def apply() -> None:
            ha = self.ha()
            with self.broker() as broker:
                for topic, payload in changes.items():
                    broker.publish(topic, payload, retain=True)
            wanted = {p["default_entity_id"] for p in desired.values()}
            wait_until(lambda: wanted <= {s["entity_id"] for s in ha.states()}, 20,
                       f"HA did not create: {', '.join(sorted(wanted))}. "
                       "Check MQTT discovery and the entity names in HA.")

        return Plan(found, "publish these definitions to the broker for HA", apply)

    def button_automations(self) -> Plan | None:
        ha = self.ha()
        desired = automations(self.config)

        def loaded() -> set[str]:
            return {s["attributes"].get("id") or "" for s in ha.states()
                    if s["entity_id"].startswith("automation.")}

        save = {}
        for key, body in desired.items():
            current = ha.automation(key)
            if current is None or {k: v for k, v in current.items() if k != "id"} != body:
                save[key] = body
        present = loaded()
        stale = [key for key in present
                 if key.startswith(AUTOMATION_PREFIX) and key not in desired]
        not_loaded = ("configuration.yaml needs the line "
                      "'automation: !include automations.yaml'.")
        if not save and not stale:
            if set(desired) - present:
                raise StepError(f"Saved but not loaded. {not_loaded}")
            return None

        def apply() -> None:
            for key, body in save.items():
                ha.save_automation(key, body)
            for key in stale:
                ha.delete_automation(key)
            wait_until(lambda: set(desired) <= loaded(), 20,
                       f"HA did not load the automations. {not_loaded}")

        found = [f"create or change: {body['alias']}" for body in save.values()]
        return Plan(found + [f"remove: {key}" for key in stale],
                    "update the automations in HA", apply)

    # update

    def package_lists(self) -> Plan | None:
        age = self.status()["lists_age_hours"]
        if age is not None and age < 24:
            return None
        return Plan(["the RevPi's package lists are more than a day old"],
                    "run apt-get update", self.revpi_action("refresh"))

    def revpipyload_update(self) -> Plan | None:
        status = self.status()
        if not status["version"]:
            raise StepError("RevPiPyLoad is not installed. Run setup.")
        if status["candidate"] in (None, status["version"]):
            return None
        return Plan([f"RevPiPyLoad {status['version']} -> {status['candidate']}"],
                    "upgrade it (the service restarts)", self.revpi_action("upgrade"))

    def broker_update(self) -> Plan | None:
        ha = self.ha()
        app = ha.broker_app()
        if not app:
            raise StepError("The broker app is not installed. Run setup.")
        if not app.get("update_available"):
            return None

        def apply() -> None:
            ha.update_broker()
            self.wait_for_broker()

        return Plan([f"Mosquitto {app.get('version')} -> {app.get('version_latest')}"],
                    "upgrade the broker app (HA loses MQTT for a moment)", apply)

    # test

    def read_output(self, broker: ha_side.Broker, io: str) -> str:
        broker.publish(f"{self.base}/get/{io}")
        reply = broker.wait(f"{self.base}/got/{io}")
        if reply is None:
            raise StepError(f"The RevPi did not answer a request for {io}.")
        return reply[0]

    def output_becomes(self, broker: ha_side.Broker, io: str, value: str) -> bool:
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if self.read_output(broker, io) == value:
                return True
            time.sleep(0.05)
        return False

    def hold(self, channel: dict[str, Any], value: str) -> None:
        """Keep a switched output long enough to see, and check the process image."""
        io, seconds = channel["io"], self.config["test_on_seconds"]
        print(f"  {channel['name']}: {io} = {value} for {seconds} s", flush=True)
        end = time.monotonic() + seconds
        actual = self.revpi.call("read", names=[io])[io]
        if actual != value:
            raise StepError(f"The RevPi's process image shows {io} = {actual}, not {value}.")
        time.sleep(max(0, end - time.monotonic()))

    def test_reports(self) -> Plan:
        def apply() -> None:
            wanted = {f"{self.base}/io/{c['io']}": c["name"] for c in self.config["channels"]}
            with self.broker() as broker:
                broker.subscribe(f"{self.base}/io/+")
                received = broker.collect(self.config["mqtt"]["send_interval"] + 3)
            for topic, name in wanted.items():
                print(f"  {name}: {received.get(topic, 'no report')}")
            if set(wanted) - set(received):
                raise StepError("The RevPi does not report all channels.")

        return Plan([], "listen for the RevPi's reports (changes nothing)", apply, False)

    def test_outputs(self) -> Plan | None:
        outputs = [c for c in self.config["channels"] if c["type"] != "button"]
        if not outputs:
            return None
        names = ", ".join(f"{c['name']} ({c['io']})" for c in outputs)

        def apply() -> None:
            with self.broker() as broker:
                broker.subscribe(f"{self.base}/got/+")
                for channel in outputs:
                    io = channel["io"]
                    original = self.read_output(broker, io)
                    other = "0" if original == "1" else "1"
                    try:
                        broker.publish(f"{self.base}/set/{io}", other)
                        changed = self.output_becomes(broker, io, other)
                        if changed:
                            self.hold(channel, other)
                    finally:
                        broker.publish(f"{self.base}/set/{io}", original)
                    if not changed or not self.output_becomes(broker, io, original):
                        raise StepError(f"{channel['name']} did not follow the command.")
                    print(f"  {channel['name']}: switched and restored")

        return Plan([], f"SWITCH REAL OUTPUTS and restore them: {names}", apply, False)

    def test_logic(self) -> Plan | None:
        actions = self.config["actions"]
        if not actions:
            return None

        def apply() -> None:
            with self.broker() as broker:
                broker.subscribe(f"{self.base}/set/+", f"{self.base}/got/+")
                for action in actions:
                    button = self.channels[action["button"]]["io"]
                    light = self.channels[action["toggle"]]["io"]
                    original = self.read_output(broker, light)
                    broker.drain()
                    try:
                        broker.publish(f"{self.base}/event/{button}", "1")
                        broker.publish(f"{self.base}/event/{button}", "0")
                        command = broker.wait(f"{self.base}/set/{light}")
                        if command is None:
                            raise StepError(f"HA did not react to {action['button']}.")
                        if not self.output_becomes(broker, light, command[0]):
                            raise StepError(f"{action['toggle']} did not follow HA's command.")
                        print(f"  {action['button']}: HA set {action['toggle']} to {command[0]}")
                        self.hold(self.channels[action["toggle"]], command[0])
                    finally:
                        broker.publish(f"{self.base}/set/{light}", original)
            # Let HA learn the restored state before anything else toggles it.
            time.sleep(self.config["mqtt"]["send_interval"] + 1)

        names = ", ".join(a["toggle"] for a in actions)
        return Plan([], "simulate button presses; HA then SWITCHES REAL OUTPUTS, which "
                    f"are restored: {names}", apply, False)

    def test_buttons(self) -> Plan | None:
        actions = self.config["actions"]
        if not actions:
            return None

        def apply() -> None:
            untested: dict[str, list[dict[str, str]]] = {}
            for action in actions:
                io = self.channels[action["button"]]["io"]
                untested.setdefault(f"{self.base}/event/{io}", []).append(action)
            with self.broker() as broker:
                broker.subscribe(f"{self.base}/event/+", f"{self.base}/set/+",
                                 f"{self.base}/got/+")
                broker.drain()
                print("  Press the buttons you want to test, one at a time, in any order.\n"
                      "  The test ends 30 seconds after the last press.", flush=True)
                while untested:
                    pressed = broker.wait(untested, "1", 30)
                    if pressed is None:
                        break
                    expected = {f"{self.base}/set/{self.channels[a['toggle']]['io']}": a
                                for a in untested.pop(pressed[2])}
                    commands = []
                    while expected:
                        command = broker.wait(expected)
                        if command is None:
                            raise StepError("HA did not react to the press.")
                        commands.append((expected.pop(command[2]), command))
                    for action, command in commands:
                        light = self.channels[action["toggle"]]["io"]
                        if not self.output_becomes(broker, light, command[0]):
                            raise StepError(f"{action['toggle']} did not follow HA's command.")
                        total = (time.perf_counter() - pressed[1]) * 1000
                        print(f"  {action['button']} -> {action['toggle']}: HA answered in "
                              f"{(command[1] - pressed[1]) * 1000:.0f} ms; output confirmed "
                              f"after {total:.0f} ms.", flush=True)
            if untested:
                names = ", ".join(group[0]["button"] for group in untested.values())
                raise StepError(f"No press received from: {names}")

        return Plan([], "wait for you to press buttons and time the response; this "
                    "SWITCHES REAL OUTPUTS", apply, False)

    def steps(self) -> list[Step]:
        return [
            Step("reach_ha", "Home Assistant reachable", "all", "ha", self.reach_ha),
            Step("reach_revpi", "RevPi reachable", "all", "revpi", self.reach_revpi),
            Step("token", "HA access token", "setup", "ha", self.token, ("reach_ha",)),
            Step("ssh_key", "SSH key on the RevPi", "setup", "revpi", self.ssh_key,
                 ("reach_revpi",)),
            Step("password", "MQTT password", "setup", "both", self.mqtt_password),
            Step("app", "Mosquitto broker", "setup", "ha", self.broker_app,
                 ("reach_ha", "token")),
            Step("login", "Broker login", "setup", "ha", self.broker_login,
                 ("reach_ha", "token", "password", "app")),
            Step("integration", "MQTT integration in HA", "setup", "ha", self.integration,
                 ("reach_ha", "token", "app")),
            Step("service", "RevPiPyLoad service", "setup", "revpi", self.revpipyload,
                 ("reach_revpi",)),
            Step("pictory", "PiCtory channels", "deploy", "revpi", self.pictory,
                 ("reach_revpi",)),
            Step("settings", "RevPi MQTT settings", "deploy", "revpi", self.revpi_settings,
                 ("reach_revpi", "password", "service", "pictory")),
            Step("entities", "Lights and switches in HA", "deploy", "ha", self.entities,
                 ("reach_ha", "token", "password", "login", "integration")),
            Step("automations", "Button automations", "deploy", "ha", self.button_automations,
                 ("reach_ha", "token", "integration")),
            Step("lists", "RevPi package lists", "update", "revpi", self.package_lists,
                 ("reach_revpi",)),
            Step("update_revpi", "RevPiPyLoad update", "update", "revpi",
                 self.revpipyload_update, ("reach_revpi", "service")),
            Step("update_ha", "Mosquitto update", "update", "ha", self.broker_update,
                 ("reach_ha", "token", "app")),
            Step("test_reports", "Test: RevPi reports", "test", "both", self.test_reports,
                 ("password", "login", "settings")),
            Step("test_outputs", "Test: outputs", "test", "both", self.test_outputs,
                 ("password", "login", "settings", "test_reports")),
            Step("test_logic", "Test: HA button logic", "test", "both", self.test_logic,
                 ("password", "login", "entities", "automations", "test_outputs")),
            Step("test_buttons", "Test: real buttons", "test", "both", self.test_buttons,
                 ("password", "login", "entities", "automations", "test_reports")),
        ]


def select_steps(steps: Sequence[Step], command: str, unit: str) -> list[Step]:
    return [s for s in steps
            if (command == "all" or s.group in (command, "all"))
            and (unit == "all" or s.unit in (unit, "both"))]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Set up MQTT between Home Assistant and the RevPi, asking before "
                    "every action.")
    parser.add_argument("command", nargs="?", default="all",
                        choices=("all", "setup", "deploy", "update", "test"),
                        help="which steps to go through (default: all)")
    parser.add_argument("--site", help="site in the config file (default: default_site)")
    parser.add_argument("--unit", choices=("all", "ha", "revpi"), default="all")
    parser.add_argument("--dry-run", action="store_true",
                        help="only check and list what would be done")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        name = args.site or config.get("default_site")
        if name not in config["sites"]:
            raise StepError(f"Unknown site '{name}'. Known: {', '.join(config['sites'])}")
        secrets = Secrets(args.config.resolve().with_name("secrets.yaml"), name)
        house = House(config, config["sites"][name], secrets)
        print(f"Site {name}: HA {house.url}, RevPi {config['sites'][name]['revpi']['host']}")
        return run(select_steps(house.steps(), args.command, args.unit), input, args.dry_run)
    except (StepError, OSError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
