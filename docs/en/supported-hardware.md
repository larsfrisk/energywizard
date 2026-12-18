# Supported hardware

[← Back to README](../../README.en.md)

## Supported hardware

Everything goes through the device's own Home Assistant integration or a local API, never our own protocol
code against unknown registers. ✅ = running in real homes. The rest is built against the integrations' source
code and waits for a beta tester with real hardware.

| Area | Supported |
|---|---|
| 🌡️ **Heat pump** | ✅ Thermia via Husdata · ✅ anything with a `climate` entity in HA · NIBE S series (local API) · NIBE/Bosch/Atlantic/Daikin via myUplink · Panasonic Aquarea via HeishaMon · Thermia via ThermIQ (HA integration) · CTC/Daikin/Mitsubishi as a named preset via HA climate (unverified, shadow mode first) |
| 🔋 **Home battery** | controls: Solax Gen4-6 and Growatt (Solax Modbus), Solis (solis_modbus) and Fronius Gen24 (fronius_modbus), e.g. with BYD HVS, FoxESS (local and cloud), HomeWizard Plug-In Battery · reads: Felicity, SolarEdge, GivEnergy, Huawei Luna, Sonnen, Victron and others, plus directly on the network via `driver: ftw` (98 bundled Sourceful FTW drivers): ✅ **SAJ (H2/HS2/HS3**, reading verified on live HS3), **SAJ eManager, Deye/Sunsynk, Sigenergy, Solinteg, Pixii, Atmoce, Sofar, KSTAR, VARTA, AlphaESS, FoxESS H3-Smart** etc. Five planning styles and a choice whether the battery may sell to the grid. |
| ☀️ **Solar** | ✅ SolarEdge · Huawei SUN2000 · Growatt · Sungrow · Fronius · generic export limit (Solis, Solplanet, Sigenergy and others) · directly via `driver: ftw` (SAJ, Deye, Sigenergy, Solinteg, Atmoce, Sofar, KSTAR, AlphaESS, OpenDTU/Hoymiles etc.) |
| ⚡ **Power meter** | ✅ Tibber Pulse · HomeWizard P1 · P1/HAN meters with power in HA |
| 🚗 **EV** | ✅ Tesla · ✅ Nissan · generic (any HA entity) |
| 🔌 **Charger** | ✅ Easee · OCPP (e.g. Charge Amps, cFos, FoxESS) · generic (`switch`/`number`) |
| 🛁 **Spa** | ✅ Gecko · Balboa (the HA integration and BWA Link over MQTT) · Shelly relay |

### All brands

Manufacturers only, no model names. Details on what is controlled and what is only read are in the table above and on the [website](https://murre87.github.io/energywizard/en/#utrustning).

- **🌡️ Heat pump:** Atlantic · Bosch · CTC · Daikin · IVT · Mitsubishi · NIBE · Panasonic · Thermia · anything with a climate entity in Home Assistant
- **🔋 Home battery:** AlphaESS · Deye · Emaldo · Enphase · Ferroamp · Fox ESS · Fronius · GivEnergy · GoodWe · Growatt · HomeWizard · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Sonnen · Sungrow · Sunsynk · Tesla · Varta · Victron
- **☀️ Solar:** AlphaESS · APsystems · Deye · Enphase · Ferroamp · Fox ESS · Fronius · GoodWe · Growatt · Hoymiles · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Solplanet · Sungrow · Victron
- **⚡ Power meter:** HomeWizard · Tibber · any P1/HAN meter in Home Assistant
- **🚗 EV:** Nissan · Tesla · any car in Home Assistant (e.g. Kia, Škoda, Volkswagen, Volvo)
- **🔌 Charger:** Charge Amps · cFos · Easee · Fox ESS · Sungrow · any OCPP charger
- **🛁 Spa:** Balboa · BWA Link (MQTT) · Gecko · Shelly (relay)

How the battery behaves depending on your choices, with pictures:
[Do you have a home battery?](https://murre87.github.io/energywizard/en/kunskapsbank/home-battery.html) ·
heat pumps: [Controlling a heat pump by price](https://murre87.github.io/energywizard/en/kunskapsbank/controlling-a-heat-pump-by-price.html).

**Several inverters?** With the generic solar driver (`driver: generic_number`), `pv_power_w` and `today_kwh` can be a
list. Add `sum_inverters: true` under `entities` to add them up. Without it the list is a fallback in order, e.g. the
same inverter over Modbus first and the cloud as backup.

**"Ready by" from Home Assistant:** each car can have a `ready_by` entity (an `input_datetime` with date and time,
time only, or a timestamp sensor) and optionally `ready_soc` (charge level in %). When the time is ahead it overrides
the weekly schedule, and a change replans charging at once:

```yaml
evs:
  - id: car
    entities:
      ready_by: input_datetime.car_ready_by
      ready_soc: input_number.car_ready_percent   # optional, otherwise 100 %
```

**NIBE without a room setpoint** (e.g. via nibegw and the Nibe Heat Pump integration): the setup wizard maps the heating
curve offset (47011) as `curve_offset`, and EnergyWizard controls the pump with it. Default 2 steps per degree around
20.5 °C within −5…+5 (`offset_steps_per_c`, `offset_base_c`, `offset_min`, `offset_max` under `heat_pump:`).

**Your own loads** (e.g. smart plugs on a washing machine or sauna) show as their own rows in "What is drawing power"
and are subtracted from the unexplained load:

```yaml
loads:
  - name: Washing machine
    power: sensor.washer_power
  - name: Sauna
    power: [sensor.sauna_l1_power, sensor.sauna_l2_power]   # a list is summed
```

Missing your brand? The generic drivers (`generic_*`) already cover most cases as long as the device works in
Home Assistant. For brand-specific control, see `smartbox/drivers/*.py` for the interfaces - contributions welcome.

