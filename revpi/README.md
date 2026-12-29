# Revolution Pi

This folder contains Revolution Pi software and I/O configuration.

- `app/` - Revolution Pi applications
- `setup/` - [Commissioning and setup procedure](setup/setup-core-se.md)
- `docker/` - Container configuration
- `io-config/` - Digital and analog I/O configuration
- `revpi_setup.py` - Check, back up and compare the configuration
- `revpi_config.yaml` - Settings and expected modules
- `io_test.py` - [Set and read inputs and outputs](#io-test-script)
- `io_agent.py` - Part of the I/O test that runs on the RevPi
- `io_test.yaml` - Steps for the I/O test
- `tests/` - Unit tests for both scripts

## Configuration utility

Configure modules in PiCtory. This utility then checks the result and keeps
copies of it. It never writes to the RevPi, changes outputs, resets the driver
or reboots.

### Install

On Windows, from this folder:

```powershell
python -m pip install -r requirements.txt
```

Remote use needs the OpenSSH client on the computer and Python 3 on the RevPi.
Nothing has to be copied to the RevPi. Connect once with `ssh` first and verify
the host-key fingerprint; the utility refuses unknown host keys.

### Commands

From this folder:

```powershell
python revpi_setup.py --check --remote
python revpi_setup.py --backup --remote
python revpi_setup.py --compare --remote
python revpi_setup.py --compare .\backups\config_with_dio.rsc --remote
python revpi_setup.py --help
```

| Command | Result | Exit status |
|---|---|---|
| `--check` or `--verify` | Table of expected, configured and detected modules | 1 if there are problems |
| `--backup` | New `backups/YYYYMMDD_HHMMSS/` with `config.rsc` and `report.txt` | 0 when saved |
| `--compare [FILE]` | Differences from `FILE`, or from the latest `--backup` | 1 if different |

Errors also give exit status 1. Without `--remote`, the commands run on the
RevPi itself. Install the requirements there in a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python revpi_setup.py --check
```

### Settings

Edit `revpi_config.yaml`; each setting is commented. Update `ip_address` if the
RevPi's address changes. Supported modules are RevPi Core SE, MIO and DIO.

### Backups and recovery

`backups/` is not committed to Git. Copy it to protected storage too. Before
committing a configuration to [io-config](io-config/), check that it contains
no credentials.

The utility does not restore configurations. To recover, stop with field loads
in a safe state, then recreate or import the saved configuration in PiCtory,
save it as the start configuration and reset the driver. Confirm with
`--check` and `--compare`. This procedure has not been tested yet.

### Limitations

- The check compares module positions and types. It does not check I/O names,
  parameters or process-image mappings; use `--compare` to see changes to them.
- A PiCtory virtual device is reported as a problem, because it is not listed
  as an expected physical module.

## I/O test script

`io_test.py` runs the read, set and wait steps in `io_test.yaml`. **It switches
real outputs**, so keep field loads disconnected, and do not run it while other
software controls the same outputs.

From this folder on your computer:

```powershell
python io_test.py
python io_test.py other.yaml
```

The steps run on your computer. One SSH connection, using the settings in
`revpi_config.yaml`, reads and sets the I/O; SSH asks for the password. Nothing
is copied to the RevPi: `io_agent.py` is sent over the connection and runs only
while the test does.

The computer needs PyYAML and the OpenSSH client. The RevPi needs
`revpimodio2`; if the script reports it missing, run
`sudo apt install python3-revpimodio2` there.

The script lists the outputs and asks before switching them; `--yes` skips the
question. An unknown name or invalid value stops it before anything is switched.

The outputs it set are put back to their earlier state when it finishes. If it
fails, is stopped with Ctrl+C or loses contact, the RevPi does this itself, at
the latest 15 seconds after it last heard from the computer. A RevPi power loss
or forced kill of the agent prevents this.

## Tests

No RevPi hardware is needed. Install the requirements first:

```powershell
python -m unittest discover -s tests -p "test_*.py"
```
