# Ferroamp EnergyHub control mapping

`ferroamp_modbus` adds local battery and grid-export drivers. It uses the existing
`pymodbus` dependency; no MQTT connection or portal account is required. Modbus must
be enabled by Ferroamp support. Writes are opt-in and have not been tested on hardware.

This branch starts from main and is independent of the battery-wear feature branch.
The optimizer, house priorities and existing `cycle_cost` remain unchanged.

## Comparison with existing controls

| EnergyWizard control | Existing implementations | EnergyHub equivalent in this branch |
| --- | --- | --- |
| Battery SOC/power/capacity | Generic HA sensors, including separate charge/discharge sensors | Aggregated Modbus input values; power sign normalized to positive charging |
| Battery `auto` | Inverter's own mode, e.g. Solax Self Use or Solis remote-control release | Default mode, only after the user confirms its release behavior on this firmware |
| Battery `charge` / `discharge` | HA select modes plus power number entities; Solax may need several selects; Growatt an apply button | Signed kW reference, activate power mode, verify mode/reference |
| Battery `hold` | Fronius Block Discharging, HomeWizard charge-only strategy | Unsupported: solar charging without discharge has no verified equivalent here |
| Battery `idle` | Explicit stop/standby where provided by an HA integration | Unsupported: an exact zero reference is not assumed to stay in power mode |
| Solar/export control | SolarEdge percentage, Huawei service, Growatt percentage, Sungrow watts plus enable switch, Fronius register writes through HA | System export boundary in watts, explicit apply, readback |
| Keepalive/release | Solis remote commands are refreshed; battery auto requested at startup/shutdown | No documented lease is assumed. Startup/shutdown release uses the existing battery lifecycle; abrupt process loss is not covered by that lifecycle |
| Fuse/peak protection | House engine uses the configured meter and phase currents | Same engine; forced battery discharge also rechecks device SOC and caps requested power |
| EV/heat pump/spa | Separate HA/local drivers coordinated by the house engine | Those drivers remain in charge; this addition does not configure EnergyHub OCPP or control other loads through it |
| Grid import and metering | HA-connected meter, e.g. Tibber Pulse/P1 | Keep the existing meter. No new direct meter driver, import-limit writer or ACE/phase-balancing control is added |

By default, telemetry and control both use Modbus. A failed Modbus operation is reported without
silently switching to MQTT. Command acceptance is not proof that requested power is physically
delivered: battery limits, temperature and other system controllers can constrain it.

### Explicit MQTT commands

`command_transport: mqtt` selects Ferroamp's External API for battery commands while
retaining Modbus SOC/power telemetry and the existing planning and electrical guards.
Modbus remains the default. There is no automatic transport fallback after an
uncertain command. The selected channel requires its own `mqtt_control_verified: true`
qualification; `default_mode_verified` only authorizes the Modbus channel.

`command_transport: modbus_mqtt_auto` is an explicit split for EnergyHubs where
the MQTT `auto` command restores native self-consumption. EnergyWizard uses Modbus
for charge, discharge and configured standby, and MQTT for `auto`, including
startup, shutdown and release after an ambiguous Modbus write. It requires
`mqtt_control_verified: true` and successful MQTT handback before the first power
write after startup or before another write after uncertain control. A matching
MQTT execution result confirms the handback, with up to 15 seconds after publication.
Set `battery.modbus.verify_timeout_s: 8` if the installation needs a longer
register verification window. This mode allows 100 W of register
rounding in the requested direction for charge/discharge. Once the verified Modbus
setpoint has had 60 seconds to settle, fresh under-delivery and a still-valid planner
decision allow one MQTT retry at the same power. Wrong-direction, excessive or stale
output, or under-delivery after the retry, requests MQTT handback and ends that command.
Standby uses its existing near-zero power tolerance. If measured power drifts while
standby is still requested and SoC permits it, EnergyWizard retries the configured
small discharge reference once via MQTT. Persistent drift requests MQTT handback.

```yaml
battery:
  enabled: true
  driver: ferroamp_modbus
  control: samarbete             # Read only until installation commissioning passes
  command_transport: mqtt
  mqtt_control_verified: false
  mqtt:
    host: 192.0.2.10             # Example only: replace with your MQTT broker address
    port: 1883
    timeout_s: 5                 # Protocol wait, 0.1–10s; not BMS activation timeout
    watchdog_timeout_s: 120      # Optional delay before releasing an unresolved command
    watchdog_retry_s: 300        # Optional interval between unconfirmed release attempts
    username_env: FERROAMP_MQTT_USERNAME
    password_env: FERROAMP_MQTT_PASSWORD
    # tls: true
    # tls_ca: /path/to/ca.pem
  modbus:
    host: 192.0.2.10             # Example only: replace with your EnergyHub address
    port: 502
    unit_id: 1
```

Credentials are read from the named environment variables, never from literal YAML
username/password fields. The global shadow and explicit live/exclusive-owner flags
apply to either channel. The existing Settings scope indicator reports MQTT exceptions
as well. Near-zero standby retains its separate verification and power bound.

Each request publishes once, non-retained, with a unique transaction ID. In
MQTT-only mode, matching non-retained response **and** result acknowledgements
establish protocol completion. Split mode requires a matching non-retained execution
result. Protocol completion does not establish physical delivery or Modbus reference
verification. The command
tracker keeps its existing 120-second measured-response settling period, so a delayed
BMS response does not fail after a few seconds.

A private atomic journal and process lock record an attempt before publishing. Late
matching completion can reconcile the same transaction in the running process.
An unresolved command blocks further power commands, including after a restart.
After 2 minutes by default, the control-loop watchdog logs the stall and sends a fresh MQTT
`auto` release once the broker subscriptions are ready. The configured transport's
completion condition must be met before EnergyWizard resumes scheduling. Unconfirmed releases can be retried
at most once per 5 minutes by default, using a new transaction ID each time. Both
intervals are read from `battery.mqtt` on the normal configuration reload. The journal retains
the original blocked transaction ID during recovery. Corrupt journals, mismatched
configuration and storage errors still require operator intervention. The watchdog
never replays a power command or switches transports.

A completed MQTT `auto` returns authority to the native system; it does not
promise that another interface reports a particular mode or that the battery stays
at zero power under native operation. Unresolved installation release evidence still
blocks the personal cutover.

The wire contract follows the [Ferroamp External API RevE, section 5](https://ferroamp.com/wp-content/uploads/2023/04/Ferroamp-External-API-specification-E-1.pdf).
This option does not establish that the installation's unresolved Modbus mode readback
is stale or safe to disregard. Hardware commissioning remains necessary.

## Why hold and idle are not implemented

EnergyWizard defines `hold` as preventing discharge while still allowing solar charging.
A fixed zero-power request would block charging as well, so it cannot implement that intent.
No separate, verified solar-charge-only register sequence is provided by this driver.

`idle` must prevent both charging and discharging. An exact zero reference is not assumed
to remain in forced power mode on every firmware version. A small nonzero discharge
request would still move energy, consume the reserve over time and fail the strict idle
contract. The driver therefore neither emulates idle nor substitutes near-zero discharge.

Only `auto`, `charge` and `discharge` are advertised to the planner. Direct `hold`/`idle`
calls return false without writing. When a house rule requests either unsupported intent,
the existing controller falls back to `auto`, which returns control to the inverter after
default-mode release has been verified. This does not guarantee no discharge: EV isolation,
reserve holding and solar-allocation behavior depend on the native inverter configuration.
Native SOC limits must remain in place. Supporting hold/idle later requires firmware-specific
evidence of actual power behavior, not just successful register readback.

## Wire mapping and limitations

An explicitly verified near-zero `standby` is available as a separate intent,
not hold/idle support. Its nonzero discharge, opt-in policy and scoped ownership
requirements are covered in the [combined cutover](personal-migration-cutover.md).
No installation enables it by default and no physical verification was performed.

Addresses below are zero-based. Floats occupy two registers, low word first.

| Purpose | Holding register writes | Input register readback |
| --- | --- | --- |
| Battery power | 6064: negative kW charge, positive discharge; then 6000 = 1 | 6104: mode; 6106: reference |
| Release battery | 6000 = 0 | 6104 = 0 |
| Battery telemetry | None | 6016: SOC; 6008: rated kWh; 6100: output power |
| Export boundary | 8010: enable; 8012: W threshold; 8016 = 1: apply | 8010/8012: accepted system boundary |
| PV telemetry | None | 5100: output kW; 2000: inverter status |

RevD calls battery mode 0 "Default" but its adjacent instructions also describe it as
disabling charge/discharge. Therefore `default_mode_verified: true` is required before
any battery writes; confirm release behavior on the actual firmware first. Near-zero
discharge is not presented as a true hold/idle mode. Unknown or unavailable SOC blocks
forced power, but does not block release. Failed activation/readback attempts release.
No automatic write retry is made after a transport exception.

EnergyHub battery/PV power is DC-side; battery output is negated for EnergyWizard.
It must not be used as grid-import power. DC measurements also differ from AC throughput
when evaluating learned battery efficiency. The cumulative PV energy register is not
reported as today's energy. Configure usable battery capacity for planning separately.

Export control limits total system grid export, including battery export; it is not a
PV-generation throttle. `0` means a zero-export boundary; `100` disables that boundary.
Intermediate percentages require `max_export_w`. Only accepted system values are returned.
Do not use this dynamic boundary as a replacement for an installer's permanent safety limits.
No import boundary, SOC configuration or phase-balancing register is changed.

## Configuration

Example: read telemetry first. Replace the documentation address; obtain the correct unit
ID and register-map compatibility for the installation. Keep one EMS responsible for writes.

```yaml
battery:
  enabled: true
  driver: ferroamp_modbus
  control: samarbete           # read only; change to styr only after commissioning
  default_mode_verified: false # true only after verifying default-mode release
  capacity_kwh: 10             # usable planning capacity, set for the actual battery
  reserve_soc: 20              # also configure suitable native inverter/BMS protection
  max_soc: 100
  max_power_w: 3000
  cycle_cost: 0.30             # tune to the battery; this branch does not change it
  modbus:
    host: 192.0.2.10
    port: 502
    unit_id: 1
    timeout_s: 3
    verify_timeout_s: 2

solar:
  enabled: true
  driver: ferroamp_modbus
  control_enabled: false      # separate opt-in for grid-export writes
  max_export_w: 7000          # scaling for 1–99%; 0/100 do not need this value
  modbus:
    host: 192.0.2.10
    port: 502
    unit_id: 1
```

Battery cooperation/off modes block driver writes. Solar export has its own opt-in.
Shadow mode records commands without opening a connection for writes. Modbus is a local,
unauthenticated protocol: limit network access to the intended controller. There is no
assumed hardware watchdog; forced settings can persist if the process or host fails.
`hold`/`idle` requests use the existing controller's fallback to `auto`; native SOC
protection remains necessary. No entity-picker preset is installed automatically.

## Verification and sources

### Installation read-only preflight — 2026-11-15

The native EW reader was exercised against the endpoint and unit resolved from
the installation's existing Zenai configuration. EW remained in forced shadow
and cooperation mode; its configured generic battery driver was not changed.
A temporary connection wrapper allowed only the five input-register reads for
SOC, capacity, battery power, mode and power reference and rejected other
operations. All five values were available, SOC/power receipt dates were present,
and no write attempt occurred. No endpoint or raw household values are published.

The probe instantiated the native driver with control disabled and default-mode
verification false; it advertised no control intents. This establishes readable
responses on those addresses, not physical power accuracy, AC measurement
boundaries, firmware-wide compatibility, command delivery or release semantics.
Receipt time remains distinct from device measurement time. No control opt-in,
verified allowlist or runtime configuration was changed. A real-write
commissioning plan still needs installation facts and separate authorization.

Mocked tests cover signed values, word order, write ordering, readback failures, SOC/power
limits, opt-in behavior, shadow mode, transport failures and registry wiring. They do not
establish firmware compatibility, watchdog behavior, physical power or hardware timing.

### FTW shadow-command boundary

For `ftw.driver: ferroamp`, global shadow mode stops command and default-mode
requests before entering Lua. MQTT publication is also intercepted independently,
covering publication from polling/cleanup outside the main command entry point.
Shadow logging excludes MQTT topics/payloads and configuration. Simulated battery
requests do not become keepalive authority when shadow mode is later disabled;
a fresh controller decision is required. Existing control opt-ins remain required.

`tests/test_ferroamp_shadow.py` verifies these boundaries using in-memory sinks,
including balancing, default/release, shadow transitions and command evidence
that never claims physical application. No real broker or EnergyHub is contacted.
The direct Modbus shadow path accepts charge/discharge/auto without creating a
client; hold/idle remain unsupported. Passing a shadow request is not register
readback or physical battery verification. Fresh post-send source telemetry and
hardware commissioning remain necessary before enabling actual control.

- [EnergyWizard inverter guide](https://murre87.github.io/energywizard/kunskapsbank/vaxelriktare.html)
- [Ferroamp APIs](https://ferroamp.com/kundservice/api/)
- [Ferroamp Modbus specification, current support attachment](https://support.ferroamp.com/helpdesk/attachments/47307478898)
- [Ferroamp firmware release notes](https://ferroamp.com/en/kundservice/uppdateringar/)
- [Ferroamp MQTT specification](https://ferroamp.com/wp-content/uploads/2023/04/Ferroamp-External-API-specification-E-1.pdf)
