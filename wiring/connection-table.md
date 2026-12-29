# Connection Table

Planning draft for the RevPi I/O. Nothing here is wired or verified. Channel
names are those in the PiCtory configuration as of 2026-12-29. New names are
proposals and have not been entered in PiCtory.

## Capacity

| Signal | Needed | Available |
|---|---|---|
| Digital inputs | 29 | 28 (two DIO) |
| Digital outputs | 31 | 28 (two DIO) |
| MIO channels, each digital input or output | 4 (1 input, 3 outputs) | 4 |
| Analog voltage inputs | 3 | 8 (MIO) |
| Analog voltage outputs | 0 | 8 (MIO) |

Using the MIO digital channels for the overflow, all listed devices fit with
**no spare digital channel**. Any further device needs another module.

Heat control, including floor heating, is in another panel with its own I/O and
controller, so it has no outputs here.

## Before wiring

- Record each device's voltage and current, and check them against the module
  manual. Check the MIO digital channel ratings separately from the DIO ones.
- Do not connect mains voltage to RevPi I/O. Lights, sockets, fans and any
  230 V valve actuator need suitably rated relays or contactors, installed by a
  qualified electrician.
- Push buttons and motion sensors must give a signal the input accepts, not
  switched mains.
- The MIO analog inputs measure voltage only. Temperature sensors need a
  converter with a voltage output.
- The water meters are assumed to have pulse outputs. Confirm this.
- For each output, decide the safe state when the controller stops or restarts,
  in particular for the water taps.

## Room sensors (Zigbee)

Room temperature and humidity for all 12 rooms come from Zigbee sensors, so
they use no RevPi inputs. The sensors are expected to reach Home Assistant
through its Zigbee adapter; passing any values on to the RevPi, for example
humidity for the bathroom fans, is not designed yet.

## Naming

`<type>_<room>_<item>`, unique across all modules, without `æ`, `ø` or `å`.

## DIO 1, position 33

| Channel | New name | Device | Room | Cable | Terminal | Notes |
|---|---|---|---|---|---|---|
| `I_1` | `btn_rum1_1` | Push button 1 | Rum1 | | | |
| `I_2` | `btn_rum1_2` | Push button 2 | Rum1 | | | |
| `I_3` | `btn_rum2_1` | Push button 1 | Rum2 | | | |
| `I_4` | `btn_rum2_2` | Push button 2 | Rum2 | | | |
| `I_5` | `btn_rum3_1` | Push button 1 | Rum3 | | | |
| `I_6` | `btn_rum3_2` | Push button 2 | Rum3 | | | |
| `I_7` | `btn_koekken_1` | Push button 1 | Køkken | | | |
| `I_8` | `btn_koekken_2` | Push button 2 | Køkken | | | |
| `I_9` | `btn_alrum_1` | Push button 1 | Alrum | | | |
| `I_10` | `btn_alrum_2` | Push button 2 | Alrum | | | |
| `I_11` | `btn_stue_1` | Push button 1 | Stue | | | |
| `I_12` | `btn_stue_2` | Push button 2 | Stue | | | |
| `I_13` | `btn_sovevaer_1` | Push button 1 | Soveværelse | | | |
| `I_14` | `btn_sovevaer_2` | Push button 2 | Soveværelse | | | |
| `O_1` | `light_rum1` | Ceiling light | Rum1 | | | |
| `O_2` | `light_rum2` | Ceiling light | Rum2 | | | |
| `O_3` | `light_rum3` | Ceiling light | Rum3 | | | |
| `O_4` | `light_koekken` | Ceiling light | Køkken | | | |
| `O_5` | `light_alrum` | Ceiling light | Alrum | | | |
| `O_6` | `light_stue` | Ceiling light | Stue | | | |
| `O_7` | `light_sovevaer` | Ceiling light | Soveværelse | | | |
| `O_8` | `light_boernebad` | Ceiling light | Børnebad | | | |
| `O_9` | `light_voksenbad` | Ceiling light | Voksenbad | | | |
| `O_10` | `light_entre` | Ceiling light | Entre | | | |
| `O_11` | `light_bryggers` | Ceiling light | Bryggers | | | |
| `O_12` | `light_vaerksted` | Ceiling light | Værksted | | | |
| `O_13` | `fan_boernebad` | Fan | Børnebad | | | |
| `O_14` | `fan_voksenbad` | Fan | Voksenbad | | | |

## DIO 2, position 34

| Channel | New name | Device | Room | Cable | Terminal | Notes |
|---|---|---|---|---|---|---|
| `I_1_i04` | `btn_boernebad_1` | Push button 1 | Børnebad | | | |
| `I_2_i04` | `btn_boernebad_2` | Push button 2 | Børnebad | | | |
| `I_3_i04` | `btn_voksenbad_1` | Push button 1 | Voksenbad | | | |
| `I_4_i04` | `btn_voksenbad_2` | Push button 2 | Voksenbad | | | |
| `I_5_i04` | `btn_entre_1` | Push button 1 | Entre | | | |
| `I_6_i04` | `btn_entre_2` | Push button 2 | Entre | | | |
| `I_7_i04` | `btn_bryggers_1` | Push button 1 | Bryggers | | | |
| `I_8_i04` | `btn_bryggers_2` | Push button 2 | Bryggers | | | |
| `I_9_i04` | `btn_vaerksted_1` | Push button 1 | Værksted | | | |
| `I_10_i04` | `btn_vaerksted_2` | Push button 2 | Værksted | | | |
| `I_11_i04` | `pir_koekken` | Motion sensor | Køkken | | | |
| `I_12_i04` | `pir_entre` | Motion sensor | Entre | | | |
| `I_13_i04` | `pir_bryggers` | Motion sensor | Bryggers | | | |
| `I_14_i04` | `meter_water_hot` | Hot water meter | | | | Pulse count |
| `O_1_i04` | `socket_rum1` | Switched 230 V socket | Rum1 | | | |
| `O_2_i04` | `socket_rum2` | Switched 230 V socket | Rum2 | | | |
| `O_3_i04` | `socket_rum3` | Switched 230 V socket | Rum3 | | | |
| `O_4_i04` | `socket_koekken` | Switched 230 V socket | Køkken | | | |
| `O_5_i04` | `socket_alrum` | Switched 230 V socket | Alrum | | | |
| `O_6_i04` | `socket_stue` | Switched 230 V socket | Stue | | | |
| `O_7_i04` | `socket_sovevaer` | Switched 230 V socket | Soveværelse | | | |
| `O_8_i04` | `socket_boernebad` | Switched 230 V socket | Børnebad | | | |
| `O_9_i04` | `socket_voksenbad` | Switched 230 V socket | Voksenbad | | | |
| `O_10_i04` | `socket_entre` | Switched 230 V socket | Entre | | | |
| `O_11_i04` | `valve_tap_front` | Water tap valve | Front door | | | |
| `O_12_i04` | `valve_tap_back` | Water tap valve | Back door | | | |
| `O_13_i04` | `light_terrace_west` | Outdoor light | West terrace | | | |
| `O_14_i04` | `light_terrace_east` | Outdoor light | East terrace | | | |

## MIO, position 32

| Channel | New name | Device | Location | Cable | Terminal | Notes |
|---|---|---|---|---|---|---|
| `DigitalInput_1` | `meter_water_cold` | Cold water meter | | | | Pulse count |
| `DigitalOutput_2` | `socket_bryggers` | Switched 230 V socket | Bryggers | | | |
| `DigitalOutput_3` | `light_driveway` | Outdoor light | Driveway | | | |
| `DigitalOutput_4` | `socket_vaerksted` | Switched 230 V socket | Værksted | | | |
| `AnalogInput_1` | `temp_floor_supply` | Temperature sensor | Floor heating water inlet | | | |
| `AnalogInput_2` | `temp_district_supply` | Temperature sensor | District heating inlet | | | |
| `AnalogInput_3` | `temp_district_return` | Temperature sensor | District heating outlet | | | |
| `AnalogInput_4` to `AnalogInput_8` | | Spare | | | | |
| `AnalogOutput_1` to `AnalogOutput_8` | | Spare | | | | |
