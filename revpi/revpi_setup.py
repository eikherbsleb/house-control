#!/usr/bin/env python3
"""Check, back up and compare a Revolution Pi PiCtory configuration.

Every command is read-only on the RevPi. Configure modules in PiCtory.
"""

from __future__ import annotations

import argparse
import difflib
import ipaddress
import json
import logging
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = SCRIPT_DIR / "revpi_config.yaml"
SUPPORTED_TYPE_IDS = {95: "RevPi Core SE", 118: "RevPi MIO", 96: "RevPi DIO"}
MODULE_RE = re.compile(
    r"^\s*Address:\s*(?P<address>\d+)\s+module type:\s*"
    r"(?P<type_id>\d+)\s+\(0x[0-9a-f]+\)\s+(?P<name>[^\r\n]+)\r?\n"
    r"\s*Module is (?P<state>present(?:,\s*but NOT CONFIGURED!!!)?)\s*$",
    re.MULTILINE | re.IGNORECASE,
)
FOUND_RE = re.compile(r"^\s*Found\s+(\d+)\s+devices:", re.MULTILINE | re.IGNORECASE)
HEADER_RE = re.compile(r"^\s*Address\b", re.MULTILINE | re.IGNORECASE)
REMOTE_COLLECT = """\
import json, socket, subprocess, sys
if socket.gethostname().casefold() != sys.argv[2].casefold():
    sys.exit("Remote hostname does not match the configured hostname.")
p = subprocess.run(["piTest", "-d"], capture_output=True, text=True)
if p.returncode:
    sys.exit("piTest -d failed: " + p.stderr.strip())
with open(sys.argv[1], encoding="utf-8", newline="") as f:
    config_text = f.read()
print(json.dumps({"hardware": p.stdout, "config_text": config_text}))
"""

logger = logging.getLogger("revpi_setup")
logger.addHandler(logging.NullHandler())
logger.propagate = False


class RevPiSetupError(RuntimeError):
    """A fatal, user-actionable error."""


def resolve_path(value: str) -> Path:
    """Resolve a configured path, treating relative paths as script-relative."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else (SCRIPT_DIR / path).resolve()


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Load and validate the YAML configuration."""
    if yaml is None:
        raise RevPiSetupError("PyYAML is not installed. Install requirements.txt.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RevPiSetupError(f"Could not read {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise RevPiSetupError(f"Invalid YAML in {path}: {exc}") from exc
    validate_config(data)
    return data


def validate_config(config: Any) -> None:
    """Reject missing or invalid settings before they are used."""
    if not isinstance(config, dict):
        raise RevPiSetupError("The configuration root must be a mapping.")
    for section in ("system", "paths", "logging"):
        if not isinstance(config.get(section), dict):
            raise RevPiSetupError(f"Section '{section}' must be a mapping.")

    system = config["system"]
    user = system.get("ssh_user")
    if not isinstance(user, str) or not re.fullmatch(r"[a-z_][a-z0-9_-]*", user, re.IGNORECASE):
        raise RevPiSetupError("system.ssh_user must be a valid SSH account name.")
    if not isinstance(system.get("hostname"), str) or not system["hostname"]:
        raise RevPiSetupError("system.hostname must be a non-empty string.")
    try:
        ipaddress.IPv4Address(str(system.get("ip_address")))
    except ValueError as exc:
        raise RevPiSetupError("system.ip_address must be a valid IPv4 address.") from exc
    for key in ("pictory_config", "backup_directory"):
        if not isinstance(config["paths"].get(key), str) or not config["paths"][key]:
            raise RevPiSetupError(f"paths.{key} must be a non-empty string.")

    modules = config.get("modules")
    if not isinstance(modules, list) or not modules:
        raise RevPiSetupError("'modules' must be a non-empty list.")
    names: set[str] = set()
    addresses: set[int] = set()
    for module in modules:
        if not isinstance(module, dict):
            raise RevPiSetupError("Each module entry must be a mapping.")
        name, address, type_id = module.get("name"), module.get("address"), module.get("type_id")
        if not isinstance(name, str) or not name or name in names:
            raise RevPiSetupError(f"Module name is missing or duplicated: {name}")
        if type(address) is not int or address < 0 or address in addresses:
            raise RevPiSetupError(f"Module address is invalid or duplicated: {address}")
        if type(type_id) is not int or SUPPORTED_TYPE_IDS.get(type_id) != module.get("type"):
            raise RevPiSetupError(f"Unsupported or mismatched module type for {name}.")
        names.add(name)
        addresses.add(address)

    if config["logging"].get("level") not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise RevPiSetupError("logging.level is invalid.")
    if not isinstance(config["logging"].get("log_to_file"), bool):
        raise RevPiSetupError("logging.log_to_file must be true or false.")


def setup_logging(config: Mapping[str, Any]) -> None:
    """Append to a log file in the backup directory when enabled."""
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)
    logger.setLevel(config["logging"]["level"])
    if not config["logging"]["log_to_file"]:
        logger.addHandler(logging.NullHandler())
        return
    directory = resolve_path(config["paths"]["backup_directory"])
    directory.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(directory / "revpi_setup.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)


def parse_pitest_output(output: str) -> list[dict[str, Any]]:
    """Parse `piTest -d` output, rejecting anything only partly understood."""
    modules = [
        {
            "address": int(match["address"]),
            "type_id": int(match["type_id"]),
            "name": match["name"].strip(),
            "configured": "NOT CONFIGURED" not in match["state"].upper(),
        }
        for match in MODULE_RE.finditer(output)
    ]
    if not modules or len(HEADER_RE.findall(output)) != len(modules):
        raise RevPiSetupError("piTest output was incomplete or unrecognized.")
    count = FOUND_RE.search(output)
    if count and int(count[1]) != len(modules):
        raise RevPiSetupError("piTest device count does not match parsed hardware.")
    if len({module["address"] for module in modules}) != len(modules):
        raise RevPiSetupError("piTest reported duplicate module addresses.")
    return modules


def run_command(command: Sequence[str], *, capture_errors: bool = True) -> str:
    """Run a command without a shell and return its standard output."""
    try:
        result = subprocess.run(
            list(command),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if capture_errors else None,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RevPiSetupError(f"Could not run {command[0]}: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or "").strip() if capture_errors else "see error above"
        raise RevPiSetupError(f"{command[0]} failed (exit {result.returncode}): {detail}")
    return result.stdout


def collect(config: Mapping[str, Any], *, remote: bool) -> tuple[list[dict[str, Any]], str]:
    """Return the detected hardware and the exact active configuration text."""
    path = config["paths"]["pictory_config"]
    if not remote:
        pitest = shutil.which("piTest")
        if pitest is None:
            raise RevPiSetupError(
                "piTest was not found. Run this on the RevPi, or add --remote "
                "to connect from another computer."
            )
        hardware = run_command([pitest, "-d"])
        try:
            text = resolve_path(path).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise RevPiSetupError(f"Could not read {path}: {exc}") from exc
        return parse_pitest_output(hardware), text

    if not path.startswith("/"):
        raise RevPiSetupError("paths.pictory_config must be an absolute RevPi path.")
    ssh = shutil.which("ssh")
    if ssh is None:
        raise RevPiSetupError("OpenSSH was not found in PATH.")
    system = config["system"]
    remote_command = shlex.join(
        ["python3", "-c", REMOTE_COLLECT, path, system["hostname"]]
    )
    output = run_command(
        [ssh, "-o", "StrictHostKeyChecking=yes", "-l", system["ssh_user"],
         system["ip_address"], remote_command],
        capture_errors=False,  # keeps the SSH password prompt and errors visible
    )
    try:
        payload = json.loads(output)
        hardware, text = payload["hardware"], payload["config_text"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RevPiSetupError("SSH returned invalid inspection data.") from exc
    return parse_pitest_output(hardware), text


def parse_config(text: str, source: str) -> dict[str, Any]:
    """Parse PiCtory JSON and check the part this utility relies on."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RevPiSetupError(f"Invalid JSON in {source}: {exc}") from exc
    devices = data.get("Devices") if isinstance(data, dict) else None
    if not isinstance(devices, list) or not all(isinstance(d, dict) for d in devices):
        raise RevPiSetupError(f"{source} has no valid Devices array.")
    return data


def device_address(device: Mapping[str, Any]) -> int | None:
    for key in ("position", "Position", "address", "Address"):
        value = str(device.get(key, ""))
        if value.isascii() and value.isdecimal():
            return int(value)
    return None


def build_report(
    detected: Sequence[Mapping[str, Any]],
    current: Mapping[str, Any],
    expected: Sequence[Mapping[str, Any]],
) -> tuple[str, list[str]]:
    """Compare expected, configured and detected modules."""
    hardware = {module["address"]: module for module in detected}
    wanted = {module["address"]: module for module in expected}
    configured: dict[int, str] = {}
    problems: list[str] = []
    for device in current["Devices"]:
        name = str(device.get("name", device.get("Name", "<unnamed>")))
        address = device_address(device)
        if address is None:
            problems.append(f"PiCtory device without a readable position: {name}")
        elif address in configured:
            problems.append(f"Address {address}: listed more than once in PiCtory.")
        else:
            configured[address] = name

    rows = [("Address", "PiCtory", "Detected", "Status")]
    for address in sorted(wanted.keys() | hardware.keys() | configured.keys()):
        module = hardware.get(address)
        issues = []
        if address not in wanted:
            issues.append("not in revpi_config.yaml")
        if module is None:
            issues.append("not detected")
        elif address in wanted and module["type_id"] != wanted[address]["type_id"]:
            issues.append("wrong module type")
        if address not in configured:
            issues.append("missing from PiCtory")
        if module and not module["configured"]:
            issues.append("not configured in driver")
        status = ", ".join(issues) or "OK"
        if issues:
            problems.append(f"Address {address}: {status}.")
        rows.append(
            (str(address), configured.get(address, "-"), module["name"] if module else "-", status)
        )

    widths = [max(len(row[column]) for row in rows) for column in range(3)]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)) + "  " + row[3]
        for row in rows
    ]
    lines.append("")
    lines.extend(["Problems:", *(f"- {p}" for p in problems)] if problems else ["Problems: none"])
    return "\n".join(lines), problems


def create_backup(backup_directory: Path, config_text: str, report: str) -> Path:
    """Store the configuration byte for byte, with the report, in a new folder."""
    directory = backup_directory / datetime.now().strftime("%Y%m%d_%H%M%S")
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "config.rsc").write_bytes(config_text.encode("utf-8"))
    (directory / "report.txt").write_text(report + "\n", encoding="utf-8")
    return directory


def latest_backup(backup_directory: Path) -> Path:
    backups = sorted(
        path for path in backup_directory.glob("*/config.rsc")
        if re.fullmatch(r"\d{8}_\d{6}", path.parent.name)
    )
    if not backups:
        raise RevPiSetupError("No backup found. Run --backup first or name a file.")
    return backups[-1]


def config_diff(reference: Mapping[str, Any], current: Mapping[str, Any]) -> str:
    """Return a unified diff that ignores formatting and key order."""
    before, after = (
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False).splitlines()
        for data in (reference, current)
    )
    return "\n".join(
        difflib.unified_diff(before, after, fromfile="backup", tofile="active", lineterm="")
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check, back up and compare a RevPi configuration (read-only on the RevPi).",
        epilog="Example: python revpi_setup.py --check --remote",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", "--verify", action="store_true",
                        help="report modules; exit 1 if there are problems")
    action.add_argument("--backup", action="store_true",
                        help="save a timestamped copy of the active configuration")
    action.add_argument("--compare", nargs="?", const="", metavar="FILE",
                        help="diff the active configuration against FILE or the latest backup")
    parser.add_argument("--remote", action="store_true",
                        help="connect to the RevPi over SSH")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config()
        setup_logging(config)
        backup_directory = resolve_path(config["paths"]["backup_directory"])

        reference_path = reference = None
        if args.compare is not None:
            # Read before connecting so a bad file fails without a password prompt.
            reference_path = Path(args.compare) if args.compare else latest_backup(backup_directory)
            reference = parse_config(
                reference_path.read_text(encoding="utf-8"), str(reference_path)
            )

        detected, text = collect(config, remote=args.remote)
        current = parse_config(text, "the active PiCtory configuration")

        if reference is not None:
            difference = config_diff(reference, current)
            print(difference or f"No differences from {reference_path}")
            logger.info("Compared with %s; different=%s", reference_path, bool(difference))
            return 1 if difference else 0

        report, problems = build_report(detected, current, config["modules"])
        print(report)
        logger.info("Report:\n%s", report)
        if args.backup:
            directory = create_backup(backup_directory, text, report)
            print(f"\nBackup created: {directory}")
            logger.info("Backup created: %s", directory)
            return 0
        return 1 if problems else 0
    except (RevPiSetupError, OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
