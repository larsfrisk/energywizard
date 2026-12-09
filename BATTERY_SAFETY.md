# Battery wear and switching protection

EnergyWizard already accounts for round-trip losses, reserve levels, discharge wear,
mode-switch cost and a five-minute command interval. This addition preserves those
defaults and adds optional charge/discharge wear and physical reversal penalties.

| Battery YAML parameter | Unit | Default |
| --- | --- | --- |
| `cycle_cost` (existing) | SEK per discharged AC kWh | 0.30 |
| `charge_wear_cost_sek_per_kwh` | Extra SEK per stored kWh added | 0 |
| `discharge_wear_cost_sek_per_kwh` | Extra SEK per stored kWh removed | 0 |
| `reversal_cost_sek` | SEK per physical direction reversal | 0 |
| `min_change_minutes` | Minutes between changed commands, minimum 5 | 5 |
| `wear_ore_per_kwh` (#801) | Öre per stored kWh throughput (charge + discharge); replaces `cycle_cost` in the plan when set, also settable in the web UI | unset |

`cycle_cost` keeps its existing meaning and default. Existing configured values,
including zero, remain effective. The two new wear rates are additive, not aliases
or replacements: avoid counting the same battery replacement cost twice. Derive any
extra wear rates from battery cost and expected lifetime throughput. The direct
`optimize()` API keeps its existing `cycle_cost=0.0` default; application configuration
continues to supply 0.30 when no value is configured.

The planner compares full import/export prices, efficiency losses, all wear costs
and reversal penalties. `cost`, row `cost` and `baseline_cost` continue to include
energy and wear costs. `wear_cost_sek` separately reports total plan wear, including
`cycle_cost`; `reversal_cost_sek` reports reversal penalties. Savings apply the same
wear and reversal rates to plan and self-consumption baseline. Terminal valuation,
planning styles and export restrictions retain main's behavior.

Throughput wear (#801, `wear_ore_per_kwh` in YAML or the battery-planning card in
the web UI) prices every stored kWh passing through the battery in both directions.
When set it replaces `cycle_cost` in the day plan so wear is not counted twice; unset
keeps the existing `cycle_cost` default exactly, and 0 turns plan wear off.

Capacity tariff in planning (#781): when `capacity_tariff` is enabled, the month's
weighted limit and night weight (22-06) are sent to both the EV charge plan and the
battery DP. EV slots get limit/weight as their power cap (higher available kW at
night when the weight is below 1). Battery slots carry the same per-quarter limit
and the DP pays a soft penalty (default 5 SEK per kWh imported above the limit), so
it keeps reserve SoC for an expected evening peak instead of spending it on
arbitrage first. The penalty is economic, not a hard wall: load that exceeds the
limit anyway is still covered as far as the battery reaches, and the fuse limit and
realtime peak guard keep their precedence. With the tariff off, no slot carries a
limit and both plans behave exactly as before.

Negative-price charging and no-plan fallback retain their existing behavior, even
when optional wear rates are configured. Changing that policy is outside this PR.
Fuse/peak protection, stale-data fallback, driver refresh and cooperation mode retain
their existing precedence and behavior. Emergency transitions bypass command dwell.

Reversal penalties remember the last physical direction through idle slots and
changes within auto mode. They are economic preferences, not hard physical lockouts.
Each recalculation starts without a previous physical direction. Command dwell limits
writes, not inverter-controlled transitions in auto/hold. A hard lockout would require
measured direction and timestamps persisted across replans/restarts and a supported
neutral mode. Rates, mode mappings and actual transitions still need hardware testing.

## 36-hour runtime

Synthetic 144-quarter horizon, 10 kWh battery, 0.1 kWh energy step (101 levels), five
actions, 3 kW charge/discharge, 90% round-trip efficiency, 20% reserve, 50% initial SOC.
The profile has cheap nights, expensive evenings, midday solar and overnight EV load.
Five timed runs after warmup on Windows 11 / Python 3.13.12, Intel Family 6 Model 198:

| Version | Median | Range |
| --- | --- | --- |
| Original A-state main (`daf9e33`) | 0.0589 s | 0.0571–0.0623 s |
| Addition, new settings at defaults | 0.0616 s | 0.0588–0.0633 s |
| Addition, new costs enabled | 0.1996 s | 0.1980–0.2044 s |

Enabled costs were 0.05 SEK/stored kWh charged, 0.10 discharged and 0.50 per reversal;
all runs used `cycle_cost=0.30`. The original A-state recurrence is used whenever
`reversal_cost_sek` is zero, including with nonzero optional wear rates. Direction
state expands to 3×A only when reversal pricing is enabled. Default runtime is close
to the original planner (about 5% difference in this run), rather than paying for the
expanded state space. Reconstruction still reports physical reversals as diagnostics.
This measures the pure planner, excluding database, forecast and driver I/O. It is
not a target-device benchmark. Golden rows from original main are checked in tests;
an additional offline comparison matched all original output fields across 18
36-hour combinations of terminal percentile, export policy and legacy cycle cost.
