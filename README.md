"# house-control" 

This repo have the purpose to contain files related to my privat home control base on Home Assistant.

I prefer the following configuration:
- Home Assistant SW running on a dedicated Raspberry Pi 5, 4GB RAM (Main Unit)
- SigBee USB adaptor connected to the main unit, for access to wireless devices in the house
- Optional soorage HDD drive connected to the Main Unit
- The Home Assistan shall also enable control acces via mobile phone
- The house have several wired connection to various components:
    - push buttons
    - on/off valves for radistors
    - telestat units for floor heating
- RevPi Core SE 8GB controller (IO unit) for digital and analog inout and output
- I like this repo to include all house control related information:
    - Source of SW to complete rebuild
    - Script for various setup
    - How to do description
    - House cable connection
    - House components and location and interfaces
- HMI for non-mobile app based home assistant interaction (future option)
- 

RS:
- Easy to understand control methods, so everybody visiting the house can act as user
- Easy to take over the system if we decide to hand-over/sell the house to otehr people
- Automatic operation log
- Automatic backup or easy to make a backup of source and operation log
- 




Action and decision to do:
- Decide repo folder setup
- Decide network config, dedicated LAN for home control network or use the existing LAN
- Decide IP address
- Setup Main unit
- Setup RevPi
- Setup connection between Main unit and IO unit
- 
