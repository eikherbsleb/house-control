# Set Up Home Assistant on the Raspberry Pi 5

This guide covers a fresh installation of Home Assistant OS on the planned
Raspberry Pi 5 (4 GB RAM) main unit. Home Assistant OS is the recommended
installation type for a dedicated Home Assistant appliance; it includes the
Supervisor and supports Home Assistant apps.

> **Warning:** Writing the Home Assistant image erases the selected storage
> device. Check the selected device carefully before writing.

## What you need

- Raspberry Pi 5 with its case or suitable ventilation
- A reliable Raspberry Pi 5 power supply
- microSD card of at least 32 GB; an A2-rated card is recommended
- Computer with an SD card reader and [Raspberry Pi Imager](https://www.raspberrypi.com/software/)
- Ethernet cable and access to the existing home network
- A phone or computer on the same network to complete setup

Ethernet is recommended for a stable connection. Do not power the Pi from a
computer USB port or an unsuitable mobile-phone charger.

## 1. Write Home Assistant OS to the card

1. Install and open Raspberry Pi Imager on the computer.
2. Select **Choose Device** and choose **Raspberry Pi 5**.
3. Select **Choose OS** > **Other specific-purpose OS** > **Home automation** >
   **Home Assistant**.
4. Choose the **Home Assistant OS** image for Raspberry Pi 5.
5. Insert the microSD card and select it under **Choose Storage**. Confirm that
   it is the intended card; its contents will be erased.
6. Select **Next**, then **Write**. Wait for the write and verification to
   finish, then safely eject the card.

Do not install Raspberry Pi OS first. The Home Assistant OS image supplies the
operating system for this dedicated appliance.

## 2. Start the Raspberry Pi

1. Insert the prepared microSD card into the Pi.
2. Connect the Pi's Ethernet port to the home router or a network switch on the
   existing home LAN.
3. Connect the power supply to start the Pi.
4. Allow the first boot to finish. The initial preparation can take some time;
   leave the Pi powered and connected to the internet.

## 3. Open Home Assistant

From a device on the same LAN, open:

- `http://homeassistant.local:8123`

If that address does not resolve, find the Pi's assigned address in the router's
connected-device list and open `http://<IP-address>:8123` instead.

The Raspberry Pi is reserved on the network as `homeassistant` at
`192.168.86.44`. See [the network plan](../../docs/network.md).

## 4. Complete first-run setup

Follow the Home Assistant setup screens in the browser:

1. Create the owner account. Use a unique password and store it in a password
   manager. Do not put credentials in this repository.
2. Set the home location, country, time zone, and units correctly.
3. Review the data-sharing choices and finish setup.
4. Sign in and confirm the Home Assistant overview page loads.

## 5. Finish initial configuration

- In the router, create a DHCP reservation for the Pi using its network
  interface details. Record the confirmed hostname, IP address, and MAC address
  in the appropriate inventory files.
- Check for Home Assistant OS and Home Assistant updates in the interface and
  apply them when appropriate.
- Add integrations and devices gradually. Connect the Zigbee adapter only after
  the base installation is reachable, then document its USB device path and
  selected Zigbee integration.
- Set up automatic backups and copy backups to storage separate from the Pi.
  A backup left only on the Pi will not protect against storage failure.
- Verify access from a phone on the home network. Do not expose Home Assistant
  directly to the internet with router port forwarding; use the documented
  remote-access approach instead.

## 6. Keep configuration and credentials safe

Use this repository for reviewed configuration examples and documentation, not
for passwords, private keys, or unencrypted backup archives. Keep secrets out
of Git and follow the repository's `.gitignore`. Keep a separate backup of the
Home Assistant installation using its backup feature; the repository alone is
not a full system backup.

## Troubleshooting

- **The web page does not load:** Check the Ethernet connection and router's
  device list, then try the Pi's IP address with port `8123`.
- **The Pi does not appear on the network:** Check power and Ethernet, allow
  several minutes for first boot, and verify that the Pi 5 image was selected.
- **Still unavailable after five minutes:** Connect a display to inspect boot
  output. If necessary, write the image again or try a different microSD card.
- **Need to power down:** Use Home Assistant's hardware power-off control
  before disconnecting power where possible.

## Official references

- [Home Assistant: Installing Home Assistant OS on Raspberry Pi](https://www.home-assistant.io/installation/raspberrypi/)
- [Home Assistant: Onboarding](https://www.home-assistant.io/getting-started/onboarding/)
- [Home Assistant: Backups](https://www.home-assistant.io/common-tasks/general/backups/)
