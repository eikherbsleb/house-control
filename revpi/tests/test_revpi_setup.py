import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import revpi_setup


PITEST_OUTPUT = """Found 4 devices:

Address: 0 module type: 95 (0x5f) RevPi Core V1.2
Module is present
     input offset: 0 length: 6
    output offset: 6 length: 5

Address: 32 module type: 118 (0x76) RevPi MIO V1.2
Module is present
     input offset: 11 length: 34
    output offset: 45 length: 27

Address: 33 module type: 96 (0x60) RevPi DIO V1.5
Module is present
     input offset: 72 length: 70
    output offset: 142 length: 18

Address: 34 module type: 96 (0x60) RevPi DIO V1.5
Module is present
     input offset: 160 length: 70
    output offset: 230 length: 18
"""
UNCONFIGURED_OUTPUT = PITEST_OUTPUT.replace(
    "Module is present\n     input offset: 160",
    "Module is present, but NOT CONFIGURED!!!\n     input offset: 160",
)


def config_text(*positions: int) -> str:
    devices = [{"name": f"module_{p}", "position": str(p)} for p in positions]
    return json.dumps({"Devices": devices})


FULL_CONFIG = config_text(0, 32, 33, 34)


def settings(directory: Path = Path(".")) -> dict:
    return {
        "system": {"hostname": "test-host", "ip_address": "192.168.86.70", "ssh_user": "pi"},
        "paths": {"pictory_config": "/etc/revpi/config.rsc", "backup_directory": str(directory)},
        "modules": [
            {"name": "core_se", "type": "RevPi Core SE", "address": 0, "type_id": 95},
            {"name": "mio_1", "type": "RevPi MIO", "address": 32, "type_id": 118},
            {"name": "dio_1", "type": "RevPi DIO", "address": 33, "type_id": 96},
            {"name": "dio_2", "type": "RevPi DIO", "address": 34, "type_id": 96},
        ],
        "logging": {"level": "INFO", "log_to_file": False},
    }


def run_main(args, directory, hardware=PITEST_OUTPUT, text=FULL_CONFIG):
    payload = json.dumps({"hardware": hardware, "config_text": text})
    output = io.StringIO()
    with patch("revpi_setup.load_config", return_value=settings(directory)), \
         patch("revpi_setup.shutil.which", return_value="ssh"), \
         patch("revpi_setup.subprocess.run",
               return_value=SimpleNamespace(returncode=0, stdout=payload)), \
         contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = revpi_setup.main([*args, "--remote"])
    return code, output.getvalue()


class HardwareAndReportTests(unittest.TestCase):
    def test_parses_pitest_output(self):
        modules = revpi_setup.parse_pitest_output(UNCONFIGURED_OUTPUT)
        self.assertEqual([m["address"] for m in modules], [0, 32, 33, 34])
        self.assertEqual([m["configured"] for m in modules], [True, True, True, False])

    def test_rejects_partly_understood_output(self):
        with self.assertRaises(revpi_setup.RevPiSetupError):
            revpi_setup.parse_pitest_output(PITEST_OUTPUT.replace("Address: 34", "Address 34x"))

    def test_report_without_problems(self):
        _, problems = revpi_setup.build_report(
            revpi_setup.parse_pitest_output(PITEST_OUTPUT),
            json.loads(FULL_CONFIG),
            settings()["modules"],
        )
        self.assertEqual(problems, [])

    def test_report_lists_each_inconsistency(self):
        _, problems = revpi_setup.build_report(
            revpi_setup.parse_pitest_output(
                UNCONFIGURED_OUTPUT.replace("Address: 33 module", "Address: 35 module")
            ),
            json.loads(config_text(0, 32, 32, 33)),
            settings()["modules"],
        )
        text = "\n".join(problems)
        self.assertIn("Address 32: listed more than once", text)
        self.assertIn("Address 33: not detected.", text)
        self.assertIn("Address 34: missing from PiCtory, not configured in driver.", text)
        self.assertIn("Address 35: not in revpi_config.yaml", text)


class CollectionTests(unittest.TestCase):
    def test_remote_collection_requires_known_host_key(self):
        payload = json.dumps({"hardware": PITEST_OUTPUT, "config_text": FULL_CONFIG})
        with patch("revpi_setup.shutil.which", return_value="ssh"), \
             patch("revpi_setup.subprocess.run",
                   return_value=SimpleNamespace(returncode=0, stdout=payload)) as run:
            modules, text = revpi_setup.collect(settings(), remote=True)
        self.assertEqual((len(modules), text), (4, FULL_CONFIG))
        command = run.call_args.args[0]
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_remote_collection_reports_ssh_failure(self):
        with patch("revpi_setup.shutil.which", return_value="ssh"), \
             patch("revpi_setup.subprocess.run",
                   return_value=SimpleNamespace(returncode=255, stdout="", stderr=None)):
            with self.assertRaisesRegex(revpi_setup.RevPiSetupError, "exit 255"):
                revpi_setup.collect(settings(), remote=True)

    def test_local_collection_without_pitest_suggests_remote(self):
        with patch("revpi_setup.shutil.which", return_value=None):
            with self.assertRaisesRegex(revpi_setup.RevPiSetupError, "--remote"):
                revpi_setup.collect(settings(), remote=False)

    def test_remote_script_returns_exact_text_and_checks_hostname(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.rsc"
            path.write_bytes(b'{"Devices": []}\r\n\n')
            output = io.StringIO()
            result = SimpleNamespace(returncode=0, stdout=PITEST_OUTPUT)
            with patch("sys.argv", ["remote", str(path), "test-host"]), \
                 patch("socket.gethostname", return_value="test-host"), \
                 patch("subprocess.run", return_value=result), \
                 contextlib.redirect_stdout(output):
                exec(revpi_setup.REMOTE_COLLECT, {})
            self.assertEqual(json.loads(output.getvalue())["config_text"], '{"Devices": []}\r\n\n')
            with patch("sys.argv", ["remote", str(path), "test-host"]), \
                 patch("socket.gethostname", return_value="other-host"):
                with self.assertRaises(SystemExit):
                    exec(revpi_setup.REMOTE_COLLECT, {})


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def test_check_exit_status_reflects_problems(self):
        self.assertEqual(run_main(["--check"], self.directory)[0], 0)
        self.assertEqual(run_main(["--verify"], self.directory, UNCONFIGURED_OUTPUT)[0], 1)

    def test_backup_keeps_exact_bytes_and_compare_uses_it(self):
        original = FULL_CONFIG + "\r\n"
        self.assertEqual(run_main(["--backup"], self.directory, text=original)[0], 0)
        saved = next(self.directory.glob("*/config.rsc"))
        self.assertEqual(saved.read_bytes(), original.encode("utf-8"))

        self.assertEqual(run_main(["--compare"], self.directory)[0], 0)
        code, output = run_main(["--compare"], self.directory, text=config_text(0, 32))
        self.assertEqual(code, 1)
        self.assertIn('-      "name": "module_33"', output)

    def test_compare_without_backup_does_not_connect(self):
        with patch("revpi_setup.collect") as collect:
            code, output = run_main(["--compare"], self.directory)
        self.assertEqual(code, 1)
        self.assertIn("No backup found", output)
        collect.assert_not_called()

    def test_invalid_active_configuration_is_not_backed_up(self):
        self.assertEqual(run_main(["--backup"], self.directory, text="{bad")[0], 1)
        self.assertEqual(list(self.directory.glob("*/config.rsc")), [])


class SettingsTests(unittest.TestCase):
    def test_rejects_duplicate_address_and_unsupported_type(self):
        for key, value in (("address", 33), ("type", "RevPi AIO")):
            config = settings()
            config["modules"][3][key] = value
            with self.assertRaises(revpi_setup.RevPiSetupError):
                revpi_setup.validate_config(config)

    def test_shipped_configuration_is_valid(self):
        if revpi_setup.yaml is None:
            self.skipTest("PyYAML is not installed")
        self.assertEqual(len(revpi_setup.load_config()["modules"]), 4)


if __name__ == "__main__":
    unittest.main()
