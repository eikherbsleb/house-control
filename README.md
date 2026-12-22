# House Control

This repository contains the documentation, configuration, scripts, and operational information for the private house-control system based on [Home Assistant](https://www.home-assistant.io/).

The goal is to make the system easy to rebuild, operate, maintain, back up, and hand over to another person.

## System overview

| Unit | Purpose |
| --- | --- |
| Main unit | A dedicated Raspberry Pi 5 with 4 GB RAM running Home Assistant |
| Wireless interface | A Zigbee USB adapter for wireless devices in the house |
| IO unit | A Revolution Pi Core SE 8 GB for digital and analog inputs and outputs |
| Storage | An optional HDD connected to the main unit |

The house also contains wired connections to:

- Push buttons
- On/off valves for radiator control
- Thermostat units for floor heating

Mobile access is provided through the Home Assistant interface. A separate non-mobile HMI is a future option.

## Repository contents

The repository should collect:

- Home Assistant configuration and source data needed for a complete rebuild
- Installation and maintenance scripts
- Hardware and network setup instructions
- Cable and terminal connection documentation
- A component and interface inventory
- Device locations and physical installation details
- Operation logs and backup information

## Folder structure

```text
house-control/
├── README.md
├── .gitignore
├── docs/
│   ├── README.md
│   ├── architecture.md
│   ├── handover.md
│   ├── network.md
│   └── hmi.md
├── hardware/
│   ├── README.md
│   ├── main-unit/
│   ├── io-unit/
│   ├── zigbee/
│   └── components/
├── wiring/
│   ├── README.md
│   ├── diagrams/
│   ├── cable-list.md
│   └── connection-table.md
├── inventory/
│   ├── README.md
│   ├── devices.yaml
│   ├── locations.yaml
│   └── interfaces.yaml
├── home-assistant/
│   ├── README.md
│   ├── configuration/
│   └── packages/
├── revpi/
│   ├── README.md
│   ├── app/
│   ├── setup/
│   ├── docker/
│   └── io-config/
├── scripts/
│   ├── README.md
│   ├── install/
│   ├── backup/
│   ├── restore/
│   └── maintenance/
├── tests/
│   ├── README.md
│   ├── configuration/
│   ├── communication/
│   └── io/
├── operations/
│   ├── README.md
│   ├── procedures/
│   ├── troubleshooting.md
│   ├── logs/
│   └── backup-strategy.md
└── assets/
    ├── README.md
    └── photos/
```

Each major folder contains a `README.md` that describes its purpose and contents.

## Requirements

- Control methods must be easy to understand for everyone visiting the house.
- Documentation must make takeover or sale of the house straightforward.
- Operation should be logged automatically where practical.
- Source, configuration, and operation logs must be backed up automatically or with a simple documented procedure.

## Existing documentation

- [Documentation](docs/)
- [Hardware](hardware/)
- [Wiring](wiring/)
- [Inventory](inventory/)
- [Home Assistant](home-assistant/)
- [Revolution Pi](revpi/)
- [Scripts](scripts/)
- [Tests](tests/)
- [Operations](operations/)
- [Assets](assets/)
- [RevPi setup area](revpi/setup/)

## Action list

- [x] Finalize the repository folder structure
- [ ] Decide whether home control uses a dedicated LAN or the existing LAN
- [ ] Define the network IP address plan
- [ ] Set up the main unit
- [ ] Set up the Revolution Pi
- [ ] Configure communication between the main unit and IO unit
- [ ] Document connected components and cable connections
- [ ] Define the backup and restore procedure
- [ ] Add an operation-log procedure
- [ ] Evaluate a future HMI for non-mobile interaction
