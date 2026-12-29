# Revolution Pi

This folder contains Revolution Pi software and I/O configuration.

- `app/` - Revolution Pi applications
- `setup/` - [Commissioning and setup procedure](setup/setup-core-se.md)
- `docker/` - Container configuration
- `io-config/` - Digital and analog I/O configuration
- `revpi_setup.py` - Check, back up and compare the configuration
- `revpi_config.yaml` - Settings and expected modules
- `tests/` - Unit tests for the utility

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

### Tests

No RevPi hardware is needed:

```powershell
python -m unittest discover -s tests -p "test_*.py"
```
