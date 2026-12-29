# MQTT between Home Assistant and the RevPi

`house_mqtt.py` sets up, deploys, updates and tests the link. Run it on your
computer. In this first version all logic is in Home Assistant (HA); the RevPi
only reports its inputs and sets outputs, using its RevPiPyLoad service.

```text
Button -> RevPi -> MQTT -> HA automation -> MQTT -> RevPi -> light
```

## Before the first run

- Install the packages, from this folder:

  ```powershell
  python -m pip install -r requirements.txt
  ```

- Connect once with `ssh pi@<RevPi address>` and check the host-key
  fingerprint. The script refuses unknown host keys.
- Have an HA administrator login and the RevPi password ready.
- Check the addresses in [mqtt_config.yaml](mqtt_config.yaml).
- Keep field loads disconnected. The tests switch real outputs.

## Run

```powershell
python house_mqtt.py --dry-run   # only check and list what would be done
python house_mqtt.py             # all steps
```

Each step first checks whether it is needed. If it is, the script shows what it
would do and waits for an answer: `y` does it, `n` or Enter skips it, and `q`
stops. Anything else asks again. Steps that depend on a skipped step are not
run.
Running the script again is safe.

| Argument | Steps |
|---|---|
| (none) | All |
| `setup` | Access token, SSH key, MQTT password, broker, MQTT integration, RevPiPyLoad |
| `deploy` | PiCtory check, RevPi settings, lights and switches, button automations |
| `update` | Upgrade RevPiPyLoad and the Mosquitto broker |
| `test` | RevPi reports, outputs, HA button logic, real buttons |

The output and button logic tests switch every light and switch in turn, so
allow a few minutes for all rooms. In the real button test, press any buttons
in any order; it ends 30 seconds after the last press and lists those it did
not receive.

Options: `--unit ha` or `--unit revpi` limits the steps to one unit (tests use
both), `--site NAME` selects a site, and `--config FILE` another config file.

The reachability checks are part of every command. Until the SSH key is
installed, each check on the RevPi asks for its password.

## Configuration

[mqtt_config.yaml](mqtt_config.yaml) lists the sites, channels and button
actions. `io` is the variable name in PiCtory; it must have **Export** ticked
there. The script checks this but does not change PiCtory. After renaming a
variable in PiCtory, change `io` and run `deploy`. Removing a channel or action
and running `deploy` also removes it from HA.

To add a site, copy the `htk59` block under `sites` and change the values.

`test_on_seconds` is how long the output tests keep an output switched before
restoring it. Meanwhile the script reads the RevPi's process image over SSH and
fails if it does not match. To watch yourself, run `piTest -r O_1` on the RevPi.

## What is stored where

| Item | Place |
|---|---|
| HA access token and MQTT password | `secrets.yaml` in this folder, unencrypted, ignored by Git |
| SSH key, without passphrase | `.ssh\house_revpi_ed25519` in your user folder |
| RevPi MQTT settings | `/etc/revpipyload/revpipyload.conf`; previous version in `.house_mqtt.bak` |
| Broker login | Options of the Mosquitto broker app |
| Automations | HA's `automations.yaml`, names starting with the button name |
| Lights and switches | Retained MQTT discovery messages on the broker |

To withdraw access, delete the token in your HA profile under **Security** and
the `house_mqtt` line in `~/.ssh/authorized_keys` on the RevPi.

## Limits

- If HA or the network is down, buttons do nothing and outputs stay as they
  are. Do not connect the water taps until their open time is limited.
- HA is not told when the RevPi goes offline. A light shows the last command,
  corrected by the RevPi's next report.
- Only lights, switches and buttons. Valves, motion sensors, meters, fans and
  temperatures are not supported yet.
- The connections to HA and the broker are unencrypted. Use a trusted LAN only.
- Do not run `revpi\io_test.py` while HA controls the outputs.

## Tests of the script

No hardware is needed. From the repository root:

```powershell
python -m unittest discover -s tests\communication -p "test_*.py"
```
