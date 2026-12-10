# Sungrow wallbox through Home Assistant

Applies to Sungrow AC007-00, AC011E-01 and AC22E-01. Install
[TCzerny/ha-modbus-manager](https://github.com/TCzerny/ha-modbus-manager) (HACS custom
repository, MIT) and add a device with the template **Sungrow AC011E Wallbox**. Then rescan
devices in EnergyWizard, select the suggested generic charger and review its entities before
saving.

Connection, from the template's documentation:

| Path | Host | Port | Slave |
| --- | --- | --- | --- |
| Via WiNet-S on the inverter | WiNet-S IP | 502 | Forwarding Modbus ID, often 2 or 3 |
| Charger's own Ethernet (AC22E, HA 2026.9+) | charger IP, TLS on | 516 | 248 |

If remote start/stop has no effect, check the charger's Working Mode (Network, Plug and Play
or EMS). Which mode accepts remote control is not documented by the sources above; record what
works. An AC22E-01 behind an iHomeManager is not covered: iHomeManager already holds the
charger's port 516.

Discovery requires a Sungrow device with all of these entities:

| Entity | Register | Purpose |
| --- | --- | --- |
| Charging Status sensor | 21316 | Idle, Standby (car connected), Charging, ... |
| Output Current number, in A | 21202 | Session current limit, 6 A minimum |
| Start Charging button | 21211 = 0 | Start |
| Stop Charging button | 21211 = 1 | Stop |

Charger Enable (21210, the charger's availability) is switched on before a start and left on
at a stop, the same order as evcc's Sungrow driver. Charging Power (W) and Phase A Charging
Current (A) are optional measurements. A Sungrow inverter, or a wallbox missing any required
entity, is never guessed as a charger. Phase switching is not used.

The same button is pressed at most once per five minutes, so a 0 A limit repeated every loop
does not rewrite the register.

The Modbus YAML package from
[Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant](https://github.com/Louisbertelsmann/Sungrow-Wallbox-Modbus-HomeAssistant)
creates entities without a device, so discovery cannot find it. Map its entities manually in
the generic charger instead. A Sungrow charger connected through OCPP uses the existing OCPP
path.

Verification covers discovery, status normalization, generated configuration and mocked HA
calls. Real charger operation has not been hardware tested, so start in shadow mode.
