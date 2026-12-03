# NIBE space heating in staging

This controller is disabled unless `heat_pump.nibe_space_heating.enabled` is
explicitly set. It uses the current EW room-temperature plan and full buy price.
For NIBE S-series, select `transport: modbus` to read equipment feedback and
write Heating Offset and Degree Minutes directly over LAN Modbus TCP. This
mode has no Home Assistant or myUplink transport fallback.

```yaml
heat_pump:
  nibe_space_heating:
    enabled: true
    transport: modbus
    modbus:
      host: REPLACE_WITH_PUMP_LAN_HOST
      port: 502
      unit_id: 1
      additional_heat_only_verified: false
    verification: immersion_only
    baseline_control: fixed
    live_control_confirmed: false
    exclusive_owner_confirmed: false
    offset_verified: false
    degree_minutes_verified: false
    degree_minutes_enabled: true
    cheap_price: 0.60  # Examples in the installation's full buy price units.
    peak_price: 2.00
    min_indoor_c: 19.0
    stop_degree_minutes: 0  # Use 100 only if qualified on the pump.
    early_start_enabled: false
    # Example based on an observed site threshold. Confirm it before enabling.
    # start_degree_minutes: -400
    # start_power_kw: 3.0
```

To hold space heat off during the planner's expensive periods while the room is
above target, use `price_source: planner`, `start_degree_minutes: -400`,
`stop_degree_minutes: 100` and `stop_refresh_degree_minutes: -390`. The
price must independently qualify as expensive, and the room must meet the
configured indoor minimum. EW writes +100 to stop heating and refreshes +100
when an idle pump reaches −390 DM during that window. Refreshes stop as soon
as the price or comfort conditions clear. `early_start_enabled` is separate.

Local feedback checks the valve, operating priority, activity and alarm state.
Manual mode requires the pump's manual heating permission. Additional-heat-only
mode requires a separate installation qualification and the immersion-only
profile. Automatic mode grants no write permission in this transport. A lost
Modbus read blocks new commands. In `fixed` mode EW leaves Heating Offset at
the pump's existing setting. Degree Minutes takes priority if both controls are
enabled. An explicitly configured early-start value can be −500 to −30 DM.
The stop value defaults to 0 DM and can be set to +100 DM after qualification.
EW reads back Degree Minutes immediately after issuing a Modbus command because
the accumulator can move before the next tick. Fresh valve and activity
feedback then confirms the physical start or stop separately. This
configuration affects space heating only.

The existing `home_assistant` transport remains available for installations
with explicit entity mappings.
Start with monitoring and inspect `NIBE space heating:` entries in the engine
log. The existing room setpoint path remains available when you leave
`baseline_control` set to `room_setpoint`.

```yaml
heat_pump:
  nibe_space_heating:
    enabled: true
    baseline_control: heating_offset
    verification: immersion_only  # Use compressor for compressor activity feedback.
    routing_entity: sensor.replace_with_reversing_valve
    heating_route: REPLACE_WITH_RAW_SPACE_HEATING_STATE
    activity_entity: sensor.replace_with_active_immersion_stage
    permission_entity: binary_sensor.replace_with_actual_space_heating_permission
    permission_on_state: 'on'
    offset_entity: number.replace_with_heating_offset
    base_offset: 0  # Replace with the normal offset on your pump.
    degree_minutes_entity: number.replace_with_32_bit_degree_minutes
    degree_minutes_enabled: true
    cheap_price: 0.60  # Examples in the installation's full buy price units.
    peak_price: 2.00
    min_indoor_c: 19.0
    early_start_enabled: false
    # Before early starts, verify the pump's threshold and expected input power.
    # start_degree_minutes: -60
    # start_power_kw: 3.0
    live_control_confirmed: false
    exclusive_owner_confirmed: false
    offset_verified: false
    degree_minutes_verified: false
```

Merge the nested block into the existing `heat_pump` section. Attribute-only
readings need HA entities that expose the actual values as their state. Use a
route signal that distinguishes the space circuit from hot water even when idle.
Select the actual space-heating permission independently of the routing signal.
If the device integration does not report fresh timestamps while steady, EW
holds off. No entity names, pressure limits or NIBE thresholds are inferred.

Run in monitoring mode first and compare the proposed actions with the pump's
real behavior. Live offset control requires exclusive ownership and `offset_verified`.
The offset is limited to one step around the configured baseline within −10 to +10.
An endpoint baseline can only move one step toward the center. Early starts
require separate enablement, a verified negative value, and fresh load/fuse
headroom. EW's Heat Off, manual pump mode, away mode,
HA permission, shadow mode and hot-water guards apply before writing.

EW records intent before a write and checks fresh command readback and equipment
response independently. A missed confirmation locks the feature rather than
escalating or repeating the command. If a lock survives restart, disable this
feature, reconcile the device and review the pending
`nibe_space_heating_last_command` entry in EW settings before clearing that entry
with EW stopped. Do not erase it while command delivery is still uncertain.
House-load corroboration and automatic calibration are outside this prototype.
