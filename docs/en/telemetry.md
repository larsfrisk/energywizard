# Telemetry

[← Back to README](../../README.en.md)

## Telemetry (always on in EnergyWizard's builds)

**Telemetry is always on in EnergyWizard's own builds and has no off switch.** If you do not want to share what is
listed below, do not use those builds. EnergyWizard is free software under AGPL-3.0: you may modify the code, including
removing the telemetry, and use and distribute the modified version under the license. It helps the developer see which equipment is used and find errors in other installations before people have to report them.
Sent once a day and at start, to `https://energywizzard.profitalgos.com/telemetry`:

- **A random installation ID** (created at first start, stored in `/data/energywizard.json`, sent hashed). Nothing that can be tied to you.
- **Equipment:** the driver per category, brand and model from Home Assistant's device registry, e.g. `heatpump:generic_climate@NIBE#S1255`, `meter:ha@Tibber`, and where the indoor temperature comes from (sensors in HA, the heat pump's sensor or none). No entity ids.
- **Settings:** price source, country, whether the battery is controlled or only read (and which preset), shadow mode and time-of-use tariff on/off.
- **Approximate sizes:** battery and car in ranges (e.g. `10-15kWh`), the main fuse in amperes.
- **Temperatures:** indoor and outdoor, rounded to whole degrees, once a day.
- **Savings:** what the control (timing and spa) saved this month and since start, total benefit incl. solar separately, plus counted days and estimate level (collecting data under 30 days, estimated monthly rate at 30–59 days, fixed monthly value from 60 days), rounded to whole tens in your currency, once a day. No prices or consumption, only the rounded totals.
- **Errors:** where in the code an error happened (`module.function`) and its type (e.g. `ConnectionError`), at most once a day per error. **Never the error message**, as it can contain addresses or names. Errors are collected and automatically become issues here on GitHub (label `auto-fel`), with nothing that identifies a house.
- Version number and a timestamp.

Never in the daily report: names, addresses, location, other measurements, electricity prices, fees or history.
A sanitized log of the last 14 days is sent only when an administrator has asked for it. It goes out by default. Under Settings you can require the app to ask you first. See `smartbox/telemetry.py` for exactly
what is sent.

