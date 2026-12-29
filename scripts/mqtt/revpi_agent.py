"""Runs on the RevPi; house_mqtt.py sends it over SSH.

Reads one JSON request from the last line of stdin and prints one JSON reply.
"""

import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from configparser import ConfigParser

CONF = "/etc/revpipyload/revpipyload.conf"
PICTORY = "/etc/revpi/config.rsc"
SERVICE = "revpipyload"
# apt does not rewrite its cache when nothing is new, so refresh() leaves its own stamp.
APT_STAMP = "/var/lib/house_mqtt.apt-update"
APT_CACHE = "/var/cache/apt/pkgcache.bin"


def run(*command, check=True):
    process = subprocess.run(command, capture_output=True, text=True)
    if check and process.returncode:
        detail = (process.stderr or process.stdout).strip()[-300:]
        raise RuntimeError(f"{' '.join(command)} failed: {detail}")
    return process


def output(*command):
    return run(*command, check=False).stdout.strip()


def set_mqtt(text, values):
    """Set keys in the [MQTT] section and leave every other line as it is."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == "[MQTT]"), None)
    if start is None:
        lines += ["", "[MQTT]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    missing = dict(values)
    for i in range(start + 1, end):
        match = re.match(r"(\w+)\s*[=:]", lines[i])
        if match and match[1].lower() in values:
            key = match[1].lower()
            lines[i] = f"{key} = {values[key]}".rstrip()
            missing.pop(key, None)
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = [f"{key} = {value}".rstrip() for key, value in missing.items()]
    return "\n".join(lines) + "\n"


def read_mqtt(path):
    parser = ConfigParser(interpolation=None)
    with open(path, encoding="utf-8") as handle:
        parser.read_file(handle)
    return dict(parser["MQTT"]) if parser.has_section("MQTT") else {}


def read_channels(path, names):
    with open(path, encoding="utf-8") as handle:
        devices = json.load(handle)["Devices"]
    found = {}
    for device in devices:
        for section, is_output in (("inp", False), ("out", True)):
            for item in device.get(section, {}).values():
                if item[0] in names:
                    found[item[0]] = {"output": is_output, "exported": bool(item[4])}
    return found


def package_version(name):
    status = output("dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", name).split()
    return status[1] if len(status) == 2 and status[0] == "installed" else None


def has_paho():
    try:
        return importlib.util.find_spec("paho.mqtt") is not None
    except ModuleNotFoundError:
        return False


def lists_age_hours():
    times = [os.path.getmtime(path) for path in (APT_STAMP, APT_CACHE) if os.path.exists(path)]
    return (time.time() - max(times)) / 3600 if times else None


def status(request):
    candidate = re.search(r"Candidate:\s*(\S+)", output("apt-cache", "policy", SERVICE))
    result = {
        "version": package_version(SERVICE),
        "candidate": candidate[1] if candidate and candidate[1] != "(none)" else None,
        "lists_age_hours": lists_age_hours(),
        "paho": has_paho(),
        "active": output("systemctl", "is-active", SERVICE) == "active",
        "enabled": output("systemctl", "is-enabled", SERVICE) == "enabled",
        "sudo": run("sudo", "-n", "true", check=False).returncode == 0,
        "channels": read_channels(PICTORY, set(request.get("names", []))),
    }
    try:
        result["mqtt"] = read_mqtt(CONF)
    except PermissionError:
        result["mqtt"] = None  # ask again with sudo
    except FileNotFoundError:
        result["mqtt"] = {}
    return result


def read(request):
    """Return values from the process image, as piTest shows them."""
    values = {}
    for name in request["names"]:
        text = run("piTest", "-1", "-r", name).stdout
        match = re.search(r"Bit value:\s*([01])", text)
        if not match:
            raise RuntimeError(f"piTest gave no bit value for {name}: {text.strip()[:200]}")
        values[name] = match[1]
    return values


def restart():
    run("systemctl", "restart", SERVICE)
    time.sleep(3)
    return output("systemctl", "is-active", SERVICE) == "active"


def configure(request):
    with open(CONF, encoding="utf-8") as handle:
        text = handle.read()
    backup = CONF + ".house_mqtt.bak"
    shutil.copy2(CONF, backup)
    with open(CONF, "w", encoding="utf-8") as handle:
        handle.write(set_mqtt(text, request["values"]))
    if not restart():
        shutil.copy2(backup, CONF)
        restart()
        raise RuntimeError("The service did not start; the previous settings were restored.")


def apt(*arguments):
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    run("apt-get", "-o", "Dpkg::Options::=--force-confold", *arguments)


def refresh(request):
    apt("update")
    with open(APT_STAMP, "w", encoding="utf-8"):
        pass


def install(request):
    refresh(request)
    apt("install", "-y", SERVICE, "python3-paho-mqtt")
    run("systemctl", "enable", "--now", SERVICE)


def start(request):
    run("systemctl", "enable", "--now", SERVICE)


def upgrade(request):
    apt("install", "-y", "--only-upgrade", SERVICE)


ACTIONS = {f.__name__: f for f in (status, read, configure, install, start, refresh, upgrade)}


def main(hostname):
    try:
        if socket.gethostname().casefold() != hostname.casefold():
            raise RuntimeError("Remote hostname does not match the configured hostname.")
        request = json.loads(sys.stdin.read().strip().splitlines()[-1])
        print(json.dumps({"ok": ACTIONS[request["action"]](request)}))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
