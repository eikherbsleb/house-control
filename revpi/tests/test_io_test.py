import contextlib
import io
import json
import shlex
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import io_test


def channel(name: str, address: int) -> dict:
    return {"0": [name, "0", "1", str(address), True, "0000", "", "0"]}


# One DIO with a single input (byte 0) and output (byte 1).
PICTORY = {
    "App": {},
    "Summary": {"inpTotal": 1, "outTotal": 1},
    "Devices": [{
        "id": "device_1", "type": "LEFT_RIGHT", "productType": "96", "position": "32",
        "name": "dio", "bmk": "dio", "offset": 0, "comment": "",
        "inp": channel("I_1", 0), "out": channel("O_1", 1), "mem": {},
    }],
}

# Starts io_agent.py with plain files in place of the RevPi's I/O.
AGENT_ON_FILES = """\
import functools, socket, sys, revpimodio2
agent, image, config, silence_limit = sys.argv[1:]
revpimodio2.RevPiModIO = functools.partial(
    revpimodio2.RevPiModIO, procimg=image, configrsc=config)
scope = {"__name__": "agent"}
exec(open(agent, encoding="utf-8").read(), scope)
scope["SILENCE_LIMIT"] = float(silence_limit)
scope["main"](socket.gethostname())
"""


class IOTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        self.config = directory / "config.rsc"
        self.config.write_text(json.dumps(PICTORY), encoding="utf-8")
        self.image = directory / "piControl0"
        self.image.write_bytes(bytes(4096))

    def connect(self, silence_limit: float = 15) -> io_test.RevPi:
        revpi = io_test.RevPi([
            sys.executable, "-c", AGENT_ON_FILES, str(io_test.AGENT_PATH),
            str(self.image), str(self.config), str(silence_limit),
        ])
        self.addCleanup(revpi.close)
        revpi.receive()
        return revpi

    def output_byte(self) -> int:
        return self.image.read_bytes()[1]

    def test_sets_reads_and_restores(self):
        revpi, during = self.connect(), []
        with patch.object(io_test, "pause", lambda *_: during.append(self.output_byte())), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            io_test.run_steps(revpi, 1, [("set", {"O_1": True}), ("wait", 1), ("read", ["I_1"])])
        self.assertEqual(during, [1])
        self.assertIn("set   O_1=1", printed.getvalue())
        self.assertIn("read  I_1=0", printed.getvalue())
        self.assertEqual(self.output_byte(), 0)

    def test_disconnecting_restores_outputs(self):
        revpi = self.connect()
        revpi.request(set={"O_1": True})
        self.assertEqual(self.output_byte(), 1)
        revpi.close()
        self.assertEqual(self.output_byte(), 0)

    def test_outputs_stay_on_while_waiting_but_not_when_laptop_goes_silent(self):
        revpi = self.connect(silence_limit=1)
        revpi.request(set={"O_1": True})
        with patch.object(io_test, "KEEPALIVE", 0.1):
            io_test.pause(revpi, 1.5)
        self.assertEqual(self.output_byte(), 1)

        time.sleep(2)
        self.assertEqual(self.output_byte(), 0)
        with self.assertRaises(io_test.IOTestError):
            revpi.request(read=["I_1"])

    def test_rejects_bad_steps_before_switching_anything(self):
        revpi = self.connect()
        for bad in ({"I_1": True}, {"missing": True}, {"O_1": "on"}):
            with self.subTest(bad=bad), self.assertRaises(io_test.IOTestError):
                io_test.check_steps(revpi, [("set", {"O_1": True}), ("set", bad)])
        self.assertEqual(self.output_byte(), 0)

    def test_ssh_command_starts_the_agent(self):
        with patch.object(io_test.shutil, "which", return_value="ssh"):
            remote = shlex.split(io_test.ssh_command()[-1])
        self.assertNotEqual(remote[-1].casefold(), socket.gethostname().casefold())
        revpi = io_test.RevPi([sys.executable, *remote[1:]])
        self.addCleanup(revpi.close)
        with self.assertRaisesRegex(io_test.IOTestError, "hostname does not match"):
            revpi.receive()

    def test_shipped_config_is_valid(self):
        self.assertTrue(io_test.load_config(io_test.DEFAULT_CONFIG)[1])


if __name__ == "__main__":
    unittest.main()
