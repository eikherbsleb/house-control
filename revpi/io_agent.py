"""Read and set RevPi I/O on request. io_test.py starts this over SSH.

Requests and replies are one JSON object per line. Outputs that were set are
restored on request, and when the connection closes or goes silent.
"""

import json
import queue
import signal
import socket
import sys
import threading

SILENCE_LIMIT = 15  # seconds without a request before set outputs are restored


def reply(**message):
    print(json.dumps(message), flush=True)


def describe(io):
    bit = type(io.value) is bool
    return {
        "output": io.type == 301,  # revpimodio2.OUT
        "bit": bit,
        "length": io.length,
        "signed": False if bit else io.signed,
    }


def read(rpi, names):
    if not rpi.readprocimg():
        raise RuntimeError("Could not read the process image.")
    return {name: int(rpi.io[name].value) for name in names}


def write(rpi, values):
    for name, value in values.items():
        rpi.io[name].value = value
    if not rpi.writeprocimg():
        raise RuntimeError("Could not write the outputs.")


def handle(rpi, original, request):
    if "describe" in request:
        return {"io": {n: describe(rpi.io[n]) for n in request["describe"] if n in rpi.io}}
    if "set" in request:
        new = [name for name in request["set"] if name not in original]
        read(rpi, new)
        original.update({name: rpi.io[name].value for name in new})
        write(rpi, request["set"])
        return {"values": read(rpi, request["set"])}
    if "restore" in request:
        write(rpi, original)
        names = list(original)
        original.clear()
        return {"values": read(rpi, names)}
    return {"values": read(rpi, request["read"])}


def serve(rpi):
    requests = queue.Queue()

    def receive():
        for line in sys.stdin:
            requests.put(line)
        requests.put(None)

    threading.Thread(target=receive, daemon=True).start()
    original = {}
    try:
        while True:
            try:
                line = requests.get(timeout=SILENCE_LIMIT if original else None)
            except queue.Empty:
                raise RuntimeError("Nothing heard from the laptop; outputs restored.") from None
            if line is None:
                return
            reply(**handle(rpi, original, json.loads(line)))
    finally:
        if original:
            write(rpi, original)


def main(hostname):
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(1))
    try:
        if socket.gethostname().casefold() != hostname.casefold():
            raise RuntimeError("Remote hostname does not match the configured hostname.")
        try:
            import revpimodio2
        except ImportError:
            raise RuntimeError(
                "revpimodio2 is missing on the RevPi. Run there: "
                "sudo apt install python3-revpimodio2"
            ) from None
        # shared_procimg writes only the outputs set here, not whole modules.
        rpi = revpimodio2.RevPiModIO(shared_procimg=True)
        try:
            reply(ready=True)
            serve(rpi)
        finally:
            rpi.exit()
    except Exception as exc:
        reply(error=str(exc))
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
