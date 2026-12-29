# Set Up the RevPi Core SE and I/O Modules

This guide prepares the Revolution Pi as the house-control I/O unit. It covers
the initial hardware, network, PiCtory, and read-only I/O checks. Home Assistant
is already running at `http://192.168.86.44:8123`. Communication and control
between the two devices still need to be designed and commissioned; this guide
does not install a working control application.

## Current installation

| Item | Value |
|---|---|
| Hostname | `RevPi180216` |
| IP address | `192.168.86.70` (reservation not confirmed) |
| Operating system | Debian 12 Bookworm |
| Position 0 | RevPi Core SE (hardware V1.2) |
| Position 32 | RevPi MIO (V1.2) |
| Position 33 | RevPi DIO (V1.5) |
| Position 34 | RevPi DIO (V1.5) |

Verified on 2026-12-29: the web interface works, both DIO modules have been
added in PiCtory, and all four modules passed the
[configuration utility](../README.md#configuration-utility) check. A backup was
saved as `revpi/backups/20261229_120152/` on the development computer. To
repeat the check, run this from the repository root:

```powershell
python .\revpi\revpi_setup.py --check --remote
```

Field wiring, I/O names and communication with Home Assistant are not yet
done.

## Equipment and plan

| Item | Purpose |
|---|---|
| RevPi Core SE, 8 GB | Base module; 8 GB is eMMC storage, not RAM |
| 1 RevPi MIO | 8 analog voltage inputs, 8 analog voltage outputs, and 4 configurable digital channels |
| 2 RevPi DIO | Each provides 14 digital inputs and 14 digital outputs |
| 3 black PiBridge connectors | Connect the four adjacent modules |
| Suitable 24 V DC supply and protection | Sized for all modules, I/O supplies, and connected loads |
| DIN rail, suitable enclosure, Ethernet cable | Mounting and connection to the home LAN |
| Computer on the home LAN | Initial configuration and checks |

The Core SE supports the MIO and DIO modules on either side. An example physical
order, viewed from the front, is:

```text
RevPi Core SE | RevPi MIO | RevPi DIO 1 | RevPi DIO 2
```

This is only an example: record the actual order and use that order in
PiCtory. Identify the two DIO modules physically so they cannot be confused.
The [network plan](../../docs/network.md) proposes `revpi-io` and
`192.168.86.20`; these are **not yet confirmed or reserved**.

> **Electrical safety:** Work in a cabinet containing mains voltage must be
> carried out by a qualified electrician. Isolate all supplies and verify the
> installation is de-energized before wiring or connecting modules. Follow
> the manufacturer documentation, local electrical regulations, and the
> equipment ratings. This guide is not a wiring diagram or a safety design.
> Do not connect mains directly to RevPi I/O. Use appropriately rated
> interfaces and protection where needed.

## 1. Mount and connect

1. Read the manufacturer [getting started guide](https://revolutionpi.com/en/getting-started/revpi),
   [Core SE documentation](https://revolutionpi.com/en/docs/revpi-core-s),
   [MIO documentation](https://revolutionpi.com/en/docs/revpi-mio), and
   [DIO documentation](https://revolutionpi.com/en/docs/revpi-dio), including
   their safety, power, grounding, and connection requirements.
2. With all supplies off, mount the modules next to each other on a DIN rail in
   a suitable cabinet. Follow the specified orientation, ventilation, and
   clearances. Connect each adjacent pair with a black PiBridge connector.
   Never connect or disconnect modules while powered.
3. Have the supply and protection sized and wired according to each module's
   documentation. The Core SE and MIO require their X4 supplies. **Each DIO
   needs an X4 device supply and a separate X2 connection for its input and
   output supplies**; PiBridge is not a substitute for these connections.
   Check grounding, polarity, fusing, load currents, and any required isolation.
4. For initial commissioning, leave field loads disconnected. Do not assign
   terminals to house devices until their voltages, current requirements,
   grounding, and safe states have been reviewed. The MIO analog channels are
   voltage channels; do not assume they accept current-loop signals.
5. Connect the Core SE's Ethernet port to the home switch. After all supply
   wiring has been checked, power the system and allow it to boot.

Record the actual hardware order, supply arrangement, and later field wiring in
the [connection table](../../wiring/connection-table.md) and
[inventory](../../inventory/). Do not record passwords or keys.

## 2. Find and secure the RevPi

1. Find the RevPi's DHCP address in the Google Home router's connected-device
   list. Match the device by its label and network details; do not use the Home
   Assistant address as the RevPi address.
2. In Google Home, reserve `192.168.86.20` for the RevPi only after confirming
   it is available. If it is not, choose another available address. Record the
   actual address, hostname, and MAC address in the inventory and network plan.
   Verify that the RevPi receives the reservation before using it below.
3. From a computer on the same LAN, open `https://<revpi-ip>` in a browser. On
   RevPi Bookworm or later this opens Cockpit. The manufacturer also documents
   `revpi<serial-number>.local` as an alternative. If there is a certificate
   warning, verify that the address and certificate belong to the intended
   device before accepting it. Older images may use a different web interface;
   consult the manufacturer guide for the installed image.
4. Sign in as `pi` with the device-specific password on its label. Change it
   to a unique strong password and store it in a password manager. Select
   **Limited access** in Cockpit and authenticate when administrative access
   is needed.
5. In Cockpit, check the installed OS version, time zone and time
   synchronization. Use **Software updates** to check for and install updates,
   then reboot as directed. Check free space: the 8 GB eMMC also holds the OS.
   Do not reflash a working device just to follow this guide; reinstallation
   erases its storage.
6. If terminal access is needed, enable SSH in Cockpit and prefer SSH keys.
   Keep management access on trusted networks, disable unused services, and do
   not expose the RevPi directly to the internet.

From a terminal, after SSH has been enabled, replace the placeholder with the
confirmed address:

```sh
ssh pi@<revpi-ip>
```

Verify the SSH host key through a trusted channel before accepting it.

## 3. Configure the modules in PiCtory

Keep field loads disconnected during initial configuration. Resetting the
driver or rebooting can change I/O behavior; do not do this on live equipment
without a planned safe state.

1. In Cockpit, open **Revolution Pi** > **PiCtory** > **Open**.
2. Add the **RevPi Core SE** at position 0. Add one **RevPi MIO** and two
   **RevPi DIO** modules on the correct side and in the same order as the
   physical installation.
3. Give the modules distinct names, for example `mio_1`, `dio_1`, and `dio_2`.
   Give used I/O variables unique, descriptive names and record their mapping.
   Select MIO channel modes and DIO settings only after checking the actual
   connected devices and manufacturer limits. Do not guess safe output values.
4. Select **File > Save as Start-Config.** and then **Tools > Reset driver**.
   Saving alone does not apply the configuration. The saved start
   configuration is loaded on boot.
5. Export the PiCtory project configuration for backup. The active configuration
   is `/etc/revpi/config.rsc`. Store a reviewed, credential-free copy in
   [io-config](../io-config/) and keep a separate protected backup. If it
   contains credentials, do **not** commit it; store it securely instead.

PiCtory configures the module layout; it does not by itself implement house
control. A CODESYS configuration can overwrite the PiCtory configuration, so
do not use both to configure the same system.

## 4. Check the hardware without switching outputs

1. Inspect the module LEDs after boot. Consult the specific module manuals for
   LED meanings. A red Core power LED can indicate a PiBridge configuration
   or communication problem.
2. In an SSH session or Cockpit terminal, list recognized devices:

   ```sh
   piTest -d
   ```

   Confirm the Core, one MIO, and both DIO modules are present and match the
   actual arrangement. Resolve missing devices, PiBridge connections, supplies,
   or configuration mismatches before continuing.
3. Once an input has been safely wired and configured by a qualified person,
   replace `<input-name>` with its exact unique PiCtory variable name and read
   it once:

   ```sh
   piTest -1 -r <input-name>
   ```

   Change the input using the approved test method and repeat the command.
   Confirm both states or the expected analog reading. Check the MIO manual
   for scaling and limits. Do not use `piTest -w` on connected loads as a
   commissioning shortcut.
4. Test outputs only after the load interface, safe state, and independent
   protection have been reviewed. Use a qualified person and a controlled test
   plan; document the results for each channel.

## 5. Plan Home Assistant communication

The RevPi and Home Assistant are separate computers. Being on the same LAN or
configuring PiCtory does **not** automatically create Home Assistant entities.
Verify that Home Assistant remains reachable at
`http://192.168.86.44:8123`, and confirm both devices are on the intended LAN.

MQTT is used for the first test setup; the
[MQTT script](../../scripts/mqtt/README.md) sets it up and tests it, and lists
its limits. The [Home Assistant MQTT documentation](https://www.home-assistant.io/integrations/mqtt/)
describes setting up a broker and integration; the
[RevPi MQTT client documentation](https://revolutionpi.com/en/docs/revpi-mqtt-client)
describes its PiCtory virtual device and prerequisites. A broker, credentials,
topic mapping, and Home Assistant entities or discovery configuration are all
required. The RevPi documentation notes that its MQTT client's TLS accepts all
certificates: evaluate that limitation before relying on it. MQTT credentials
can also be saved in the PiCtory configuration.

Before enabling any remote output control, define and test authorization,
command validation, ownership of each output, restart behavior, loss of
network/broker/Home Assistant, stale commands, and safe fallback states.
Keep essential local control and independent safety protections effective
without Home Assistant. No local control or fallback is implemented by this
guide.

## 6. Back up and verify

- Record module order, firmware and OS versions, actual network settings, I/O
  names, terminal assignments, and test results. Keep credentials out of Git.
- Back up the PiCtory configuration and any subsequently created application
  and service configuration to protected storage separate from the RevPi.
  The repository is not a complete system backup.
- Document and test a restore procedure on suitable hardware before relying on
  it. Recheck module order and safe outputs before reconnecting field loads.
- After any update or reboot, check device recognition, input readings, and
  approved fallback behavior. Verify network-loss and power-recovery behavior
  under controlled conditions once control software exists.

## Troubleshooting

- **RevPi not found:** Check power, Ethernet, DHCP, and the router device list.
  Try the assigned IP rather than `.local`. Verify the installed image if
  Cockpit is unavailable.
- **Module missing or Core LED red:** Isolate power before inspecting
  PiBridge connections. Check the exact PiCtory order, supplies, and module
  status; save and reset the driver only when safe.
- **DIO inputs or outputs not ready:** Check the DIO X4 and X2 supplies,
  polarity, wiring, and module LED meanings against its manual.
- **Input reading unexpected:** Check the selected variable and mode, signal
  type, reference ground, supply, and electrical limits. Do not troubleshoot
  energized cabinet wiring unless qualified.
- **No Home Assistant entity:** Confirm that a broker or other chosen
  communication service, I/O mapping, and Home Assistant entity configuration
  have actually been set up; hardware recognition alone is insufficient.

## References

- [Revolution Pi getting started](https://revolutionpi.com/en/getting-started/revpi)
- [RevPi Core S/SE](https://revolutionpi.com/en/docs/revpi-core-s),
  [RevPi MIO](https://revolutionpi.com/en/docs/revpi-mio), and
  [RevPi DIO](https://revolutionpi.com/en/docs/revpi-dio)
- [PiCtory](https://revolutionpi.com/en/docs/pictory) and
  [piTest](https://revolutionpi.com/en/docs/pitest)
- [Home Assistant MQTT](https://www.home-assistant.io/integrations/mqtt/) and
  [RevPi MQTT client](https://revolutionpi.com/en/docs/revpi-mqtt-client)
