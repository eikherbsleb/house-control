# Network Plan

This document describes the network architecture for the house-control system: the **current plan** (control units on the existing home LAN) and the **future setup** (a separate control network with its own router and switch).

- Status: Draft
- Last updated: 20261221
- Related: [architecture.md](architecture.md), [handover.md](handover.md)

---

## 1. Existing home network

| Component | Role | Notes |
|---|---|---|
| Nokia fiber modem (ONT) | Internet connection | Provided by the fiber provider (Aura). Not owned by the house owner. |
| Google Nest Wifi Pro 6E | Router, DHCP server, Wi-Fi | Owned by the house owner. LAN is `192.168.86.0/24`, gateway `192.168.86.1`. |
| Zyxel GS1100-16 | Wired distribution switch | 16-port Gigabit switch, appears to be the unmanaged version (verify hardware version on the label). |
| Wired devices | Connected to the Zyxel switch | Distributed through the house. |
| Wi-Fi devices | Phones, PCs, TV, etc. | Connected through the Nest Wifi Pro. |

```text
Internet
   |
Nokia fiber modem (ONT)
   |
Google Nest Wifi Pro 6E  (router, DHCP, Wi-Fi)  192.168.86.1
   |
Zyxel GS1100-16 (unmanaged switch)
   |-- Wired devices in the house
   |-- (planned) Home Assistant / Raspberry Pi 5
   |-- (planned) Revolution Pi Core SE
   `-- (planned) Other control units
```

### Known limitation

The Google Nest Wifi Pro 6E and the Zyxel GS1100-16 (unmanaged version) cannot create and manage separate VLANs on the home LAN. Network isolation therefore requires additional hardware (see section 3).

---

## 2. Current plan: control units on the existing LAN

### 2.1 Principle

All house-control units are connected to the existing home LAN through the existing Zyxel switch. No new network equipment is required.

```text
Google Nest Wifi Pro 6E  192.168.86.1
   |
Zyxel GS1100-16
   |-- Home Assistant (Raspberry Pi 5)
   |-- Revolution Pi Core SE
   |-- Other control units
   `-- Rest of the house (PCs, TV, Wi-Fi access)
```

### 2.2 Addressing and current assignment

Control units should use stable addresses so that configuration remains
predictable. Prefer a **DHCP reservation** in the Google Home app over setting
a static address on the device.

The Home Assistant address below is reserved in Google Home. The other
addresses are proposals; verify they are available before assigning them.

| Unit | Hostname | IP address | Notes |
|---|---|---|---|
| Home Assistant (Raspberry Pi 5) | `homeassistant` | `192.168.86.44` | DHCP reservation confirmed |
| Revolution Pi Core SE | `revpi-io` | `192.168.86.20` | Proposed; I/O unit |
| Control unit 3 | `ctrl-03` | `192.168.86.21` | Proposed; future |
| Control unit 4 | `ctrl-04` | `192.168.86.22` | Proposed; future |

### 2.3 Advantages

- Simple installation with no additional hardware.
- Phones and PCs can reach Home Assistant directly.
- Home Assistant can discover and integrate with other devices on the home LAN.
- Control units communicate directly through the local switch.

### 2.4 Disadvantages

- No network isolation between the control units and other home devices (PCs, phones, TV, guest devices).
- A compromised home device has network-level access to the controllers.
- Control communication shares the network with general household traffic.
- Reaching the controllers depends on the shared home network equipment.

### 2.5 Mitigations while using the shared LAN

- Use strong, unique passwords on all control units.
- Disable unused services on each unit.
- Allow SSH only with key-based authentication where practical.
- Keep operating systems and Home Assistant updated.
- Do not expose control units directly to the internet.
- Use a VPN (for example NetBird) for remote access instead of port forwarding.
- Keep time-critical and fallback control logic local in the Revolution Pi, so that basic functions continue if Home Assistant, the router, or the internet is unavailable.

---

## 3. Future setup: separate control network

### 3.1 Principle

A dedicated router/firewall and a dedicated Ethernet switch are added for the house-control units. The control units move to their own subnet. The existing home network is unchanged.

```text
Internet
   |
Nokia fiber modem (ONT)
   |
Google Nest Wifi Pro 6E  192.168.86.1   (home LAN)
   |
Zyxel GS1100-16 (home switch)
   |-- Rest of the house
   `-- WAN port of the control router
          |
   Control router / firewall
   WAN: 192.168.86.x    LAN: 192.168.20.1   (control LAN)
          |
   Control switch (dedicated Gigabit switch)
          |-- Home Assistant (Raspberry Pi 5)   192.168.20.10
          |-- Revolution Pi Core SE             192.168.20.20
          `-- Other control units               192.168.20.21-29
```

### 3.2 Proposed addressing

| Item | Proposed value |
|---|---|
| Control LAN subnet | `192.168.20.0/24` |
| Control router (LAN side) | `192.168.20.1` |
| Home Assistant | `192.168.20.10` |
| Revolution Pi Core SE | `192.168.20.20` |
| Other control units | `192.168.20.21` - `192.168.20.29` |
| Control router (WAN side) | Fixed address or reservation on `192.168.86.0/24` |

### 3.3 Equipment required

| Item | Requirement |
|---|---|
| Control router/firewall | At least two Ethernet ports (WAN and LAN), firewall rules, port forwarding, DHCP server, static DHCP leases |
| Control switch | Unmanaged Gigabit switch is sufficient if no VLANs are needed on the control side |
| Cabling | Cat5e or better, documented in [wiring/cable-list.md](../wiring/cable-list.md) |

### 3.4 Advantages

- Control traffic is separated from household traffic.
- Firewall rules decide which devices on the home LAN may reach the controllers.
- Controllers can continue to communicate locally if the Google router is restarted. This requires the control router and control switch to remain powered and the controllers to keep valid addressing.
- Replacing or reconfiguring the home Wi-Fi does not affect the control network.
- Easier fault finding because the control network contains only relevant equipment.

### 3.5 Disadvantages and points to solve

- Additional hardware, configuration, and maintenance.
- **Double NAT:** the control router sits behind the Google router. Devices on the home LAN cannot reach the control LAN directly without additional configuration.
- Home Assistant must remain reachable from phones and PCs. Options:
  - Port forwarding on the control router (WAN side) to the Home Assistant web interface.
  - VPN access (for example NetBird) to the control network.
  - A static route on the home router, if supported.
- Device discovery protocols such as mDNS and SSDP do not normally cross subnets. Integrations that depend on discovery of Wi-Fi devices on the home LAN may need manual configuration or other methods.
- Home Assistant and the control router need internet access for updates and remote services.

### 3.6 Example firewall policy

This is a policy outline, not a complete rule set. Return traffic, DNS, NTP, updates and integration-specific ports must also be considered.

| Source | Destination | Action |
|---|---|---|
| Home LAN (phones, PCs) | Home Assistant web interface | Allow |
| Maintenance PC | Revolution Pi (SSH) | Allow when needed |
| Home LAN (TV, other devices) | Control LAN | Block |
| Guest devices | Control LAN | Block |
| Control LAN | Internet | Allow only required services |
| Control units | Control units | Allow required services |

---

## 4. Comparison

| | Current plan (shared LAN) | Future setup (separate control network) |
|---|---|---|
| Additional hardware | None | Router/firewall + switch |
| Complexity | Low | Medium |
| Isolation from home devices | None | Yes, controlled by firewall |
| Access from phones and PCs | Direct | Through port forwarding, VPN or routing |
| Discovery of home LAN devices | Easy | Limited across subnets |
| Independence from home router | Low | Higher |
| Cost | None | Low to medium |

---

## 5. Migration path

1. **Now:** Connect the control units to the existing Zyxel switch and configure DHCP reservations (section 2.2).
2. Document actual IP addresses, hostnames, and MAC addresses in `inventory/devices.yaml` and `inventory/interfaces.yaml`.
3. Keep control software configurable, so that addresses are defined in one place and can be changed later.
4. Prefer hostnames over hard-coded IP addresses where practical.
5. **Later:** Install the control router and control switch, then move the control units one at a time:
   1. Configure the control router (LAN `192.168.20.1/24`, DHCP reservations, firewall rules).
   2. Connect the control switch to the router's LAN port.
   3. Move Home Assistant to the control LAN and verify access from the home LAN.
   4. Move the Revolution Pi and other units and verify communication.
   5. Update documentation and the backup/restore procedure.
6. Verify the system after migration, including behavior when the home router is restarted and when the internet connection is lost.

---

## 6. Open items

- [ ] Confirm the hardware version of the Zyxel GS1100-16 (unmanaged or VLAN-capable).
- [x] Reserve `192.168.86.44` for Home Assistant; select free addresses for the other control units.
- [ ] Verify whether the Nokia modem operates as a bridge or router.
- [ ] Decide whether Home Assistant needs to control many Wi-Fi devices on the home LAN. This influences the choice of network separation.
- [ ] Select the control router/firewall model for the future setup.
- [ ] Decide on the remote access method (VPN or other) for the control network.
- [ ] Define the backup procedure for router and switch configuration.
