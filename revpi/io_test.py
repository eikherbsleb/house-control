#!/usr/bin/env python3
"""Set and read RevPi inputs and outputs as listed in a config file.

Runs on your computer. One SSH connection to the RevPi, with the settings in
revpi_config.yaml, reads and sets the I/O through io_agent.py.
Unlike revpi_setup.py, it switches real outputs.
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import revpi_setup

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


DEFAULT_CONFIG = Path(__file__).resolve().with_name("io_test.yaml")
AGENT_PATH = Path(__file__).resolve().with_name("io_agent.py")
KEEPALIVE = 3  # seconds; must be well below SILENCE_LIMIT in io_agent.py


class IOTestError(RuntimeError):
    """A fatal, user-actionable error."""


def load_config(path: Path) -> tuple[int, list[tuple[str, Any]]]:
    """Return the repeat count and the (action, argument) steps."""
    if yaml is None:
        raise IOTestError("PyYAML is not installed. Install requirements.txt.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise IOTestError(f"Could not load {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list) or not data["steps"]:
        raise IOTestError("The config needs a non-empty 'steps' list.")
    repeat = data.get("repeat", 1)
    if type(repeat) is not int or repeat < 1:
        raise IOTestError("'repeat' must be a whole number of at least 1.")

    steps = []
    for number, step in enumerate(data["steps"], 1):
        if not isinstance(step, dict) or len(step) != 1:
            raise IOTestError(f"Step {number}: use exactly one of read, set or wait.")
        action, argument = next(iter(step.items()))
        valid = (
            (action == "read" and isinstance(argument, list) and argument
             and all(isinstance(name, str) for name in argument))
            or (action == "set" and isinstance(argument, dict) and argument
                and all(isinstance(name, str) for name in argument))
            or (action == "wait" and type(argument) in (int, float) and argument >= 0)
        )
        if not valid:
            raise IOTestError(f"Step {number}: invalid '{action}' step.")
        steps.append((action, argument))
    return repeat, steps


class RevPi:
    """The SSH connection to io_agent.py."""

    def __init__(self, command: Sequence[str]) -> None:
        # stderr and the SSH password prompt stay on the terminal.
        self.process = subprocess.Popen(
            list(command), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8",
        )

    def receive(self) -> dict[str, Any]:
        line = self.process.stdout.readline()
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            raise IOTestError("The connection to the RevPi failed or closed.") from None
        if "error" in message:
            raise IOTestError(message["error"])
        return message

    def request(self, **message: Any) -> dict[str, Any]:
        try:
            self.process.stdin.write(json.dumps(message, default=str) + "\n")
            self.process.stdin.flush()
        except OSError:
            raise IOTestError("The connection to the RevPi closed.") from None
        return self.receive()

    def close(self) -> None:
        """Disconnect; the agent then restores any output not yet restored."""
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()


def ssh_command() -> list[str]:
    """Build the command that starts the agent, without copying a file to the RevPi."""
    try:
        system = revpi_setup.load_config()["system"]
    except revpi_setup.RevPiSetupError as exc:
        raise IOTestError(str(exc)) from exc
    ssh = shutil.which("ssh")
    if ssh is None:
        raise IOTestError("OpenSSH was not found in PATH.")
    agent = AGENT_PATH.read_text(encoding="utf-8")
    return [
        ssh, "-o", "StrictHostKeyChecking=yes", "-l", system["ssh_user"], system["ip_address"],
        shlex.join(["python3", "-c", agent, system["hostname"]]),
    ]


def check_steps(revpi: RevPi, steps: Sequence[tuple[str, Any]]) -> list[str]:
    """Check all names and values before anything is switched; return the outputs."""
    names = sorted({name for action, arg in steps if action != "wait" for name in arg})
    channels = revpi.request(describe=names)["io"]
    outputs: dict[str, None] = {}
    for action, argument in steps:
        if action == "wait":
            continue
        for name in argument:
            if name not in channels:
                raise IOTestError(f"Unknown I/O name: {name}")
            if action == "read":
                continue
            channel, value = channels[name], argument[name]
            if not channel["output"]:
                raise IOTestError(f"{name} is not an output and cannot be set.")
            if channel["bit"]:
                if type(value) not in (bool, int) or value not in (0, 1):
                    raise IOTestError(f"{name} must be set to true or false.")
            else:
                try:
                    if type(value) is not int:
                        raise OverflowError
                    value.to_bytes(channel["length"], "little", signed=channel["signed"])
                except OverflowError:
                    raise IOTestError(f"{name}: {value!r} is not a valid number for it.") from None
            outputs[name] = None
    return list(outputs)


def show(label: str, values: dict[str, int]) -> None:
    text = "  ".join(f"{name}={value}" for name, value in values.items())
    print(f"{label:5} {text}", flush=True)


def pause(revpi: RevPi, seconds: float) -> None:
    """Wait, while telling the RevPi that the laptop is still there."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        time.sleep(min(left, KEEPALIVE))
        revpi.request(read=[])


def run_steps(revpi: RevPi, repeat: int, steps: Sequence[tuple[str, Any]]) -> None:
    """Run the steps, then put the outputs back as they were.

    After an error, closing the connection restores them instead.
    """
    for cycle in range(repeat):
        if repeat > 1:
            print(f"--- cycle {cycle + 1} of {repeat}")
        for action, argument in steps:
            if action == "wait":
                pause(revpi, argument)
            else:
                show(action, revpi.request(**{action: argument})["values"])
    if any(action == "set" for action, _ in steps):
        print("Outputs restored:")
        show("", revpi.request(restore=True)["values"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set and read RevPi I/O from a config file.")
    parser.add_argument("config", nargs="?", type=Path, default=DEFAULT_CONFIG,
                        help="YAML file with the test steps (default: io_test.yaml)")
    parser.add_argument("--yes", action="store_true",
                        help="switch outputs without asking first")
    args = parser.parse_args(argv)

    try:
        repeat, steps = load_config(args.config)
        revpi = RevPi(ssh_command())
        try:
            revpi.receive()  # ready, after the SSH password
            outputs = check_steps(revpi, steps)
            if outputs and not args.yes:
                print(f"This switches real outputs: {', '.join(outputs)}")
                if input("Continue? [y/N] ").strip().lower() != "y":
                    print("Nothing was switched.")
                    return 1
            run_steps(revpi, repeat, steps)
        finally:
            revpi.close()
    except (IOTestError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Cancelled. The RevPi restores any outputs that were set.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
