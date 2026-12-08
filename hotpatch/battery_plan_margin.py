"""Batteriplan: laddmarginal och tidig start (mot 1.2.238)
Användning i behållaren:
   python3 battery_plan_margin.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .margin238.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "smartbox/battery_plan.py": [
  [
   "LIVE_CHARGE_MIN_SAMPLES = 3\nLIVE_CHARGE_MIN_SPAN_S = 300.0\nLIVE_CHARGE_MIN_W = 400.0\nLIVE_CHARGE_ON_W = 150.0\n\n\ndef live_charge_kw(planned_kw, samples):\n    \"\"\"kW som dygnets schema ska räkna med när en pågående laddning är långsammare än planen.\n\n    samples = [(ts_sekunder, power_w)] med + som laddning, från ett fönster där planen redan\n",
   "LIVE_CHARGE_MIN_SAMPLES = 3\nLIVE_CHARGE_MIN_SPAN_S = 300.0\nLIVE_CHARGE_MIN_W = 400.0\nLIVE_CHARGE_ON_W = 150.0\n\n# Marginal i planen: planera laddningen i en lägre takt än batteriet kan ta (säkringen, bilen och\n# batteriets egen avtrappning gör att fulla effekten sällan håller), och föredra tidigare timmar när\n# priserna är nästan lika. Planen blir då klar i god tid i stället för att räkna med att allt går perfekt.\n# Beställningen till batteriet påverkas inte: den är fortfarande full effekt.\nDEFAULT_CHARGE_MARGIN = 0.80          # planera med 80 % av laddeffekten\nDEFAULT_EARLY_BIAS = 0.005            # kr per kWh och timme som laddning från nätet skjuts framåt\n\n\ndef _clamped(value, default, lo, hi):\n    try:\n        v = float(value)\n    except (TypeError, ValueError):\n        return default\n    return min(hi, max(lo, v)) if math.isfinite(v) else default\n\n\ndef live_charge_kw(planned_kw, samples):\n    \"\"\"kW som dygnets schema ska räkna med när en pågående laddning är långsammare än planen.\n\n    samples = [(ts_sekunder, power_w)] med + som laddning, från ett fönster där planen redan\n"
  ],
  [
   "             eff=0.9, allowed=ACTIONS, step_kwh=None, switch_cost=0.10, cycle_cost=0.0,\n             terminal_pct=25, allow_export=True, charge_wear_cost_sek_per_kwh=0.0,\n             discharge_wear_cost_sek_per_kwh=0.0, reversal_cost_sek=0.0, ev_mode=\"block\",\n             balance_target_kwh=0.0, balance_hold_slots=0, balance_deadline_slots=0,\n             charge_efficiency=None, discharge_efficiency=None, standby_kw=0.01, balance_standby=False,\n             grid_limit_kw=None):\n    \"\"\"ev_mode: vad batteriet får göra medan elbilen laddar - \"block\" (ladda inte ur alls, som förut),\n    \"offload\" (Martins förslag 2026-11-07: täck bara husets egen förbrukning, aldrig bilen) eller \"free\" (även bilen).\n    slots: [{'t', 'buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw'}] (kvartar, i tidsordning).\n    cycle_cost: kr per urladdad kWh - batteriets slitage (cellernas pris / livslängd i kWh). Planen\n    laddar då bara ur när prisskillnaden täcker förluster OCH slitage.\n    switch_cost: kr per lägesbyte - håller planen sammanhängande (färre skrivningar till\n",
   "             eff=0.9, allowed=ACTIONS, step_kwh=None, switch_cost=0.10, cycle_cost=0.0,\n             terminal_pct=25, allow_export=True, charge_wear_cost_sek_per_kwh=0.0,\n             discharge_wear_cost_sek_per_kwh=0.0, reversal_cost_sek=0.0, ev_mode=\"block\",\n             balance_target_kwh=0.0, balance_hold_slots=0, balance_deadline_slots=0,\n             charge_efficiency=None, discharge_efficiency=None, standby_kw=0.01, balance_standby=False,\n             grid_limit_kw=None, early_bias=0.0):\n    \"\"\"early_bias: kr per kWh och timme som laddning från nätet kostar extra för varje timme bort från nu.\n    Bryter oavgjort mellan nästan lika billiga timmar till förmån för de tidigare, så planen börjar ladda\n    så snart priset gått ner. Räknas bara i valet, aldrig i den redovisade kostnaden eller besparingen.\n    ev_mode: vad batteriet får göra medan elbilen laddar - \"block\" (ladda inte ur alls, som förut),\n    \"offload\" (Martins förslag 2026-11-07: täck bara husets egen förbrukning, aldrig bilen) eller \"free\" (även bilen).\n    slots: [{'t', 'buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw'}] (kvartar, i tidsordning).\n    cycle_cost: kr per urladdad kWh - batteriets slitage (cellernas pris / livslängd i kWh). Planen\n    laddar då bara ur när prisskillnaden täcker förluster OCH slitage.\n    switch_cost: kr per lägesbyte - håller planen sammanhängande (färre skrivningar till\n"
  ],
  [
   "                            + max(0.0, soc - new) * discharge_wear_cost_sek_per_kwh)\n                    x = new / step\n                    lower, weight = (0, 0.0) if x <= 0 else (n_states - 1, 0.0) if x >= n_states - 1 else (int(x), x - int(x))\n                    normal_row.append((idx(new), b, net + b, _cost(net + b, s[\"buy\"], s[\"sell\"]) + wear, wear, lower, weight))\n                normal_trans.append(normal_row)\n        # Utan balansering och riktningsprissättning beror framtidsindexet bara på\n        # åtgärden, så interpolationen per (nivå, åtgärd) räknas en gång per kvart\n        # i stället för en gång per föregående läge.\n        interp = None\n        if Q == 1 and not track_direction:\n",
   "                            + max(0.0, soc - new) * discharge_wear_cost_sek_per_kwh)\n                    x = new / step\n                    lower, weight = (0, 0.0) if x <= 0 else (n_states - 1, 0.0) if x >= n_states - 1 else (int(x), x - int(x))\n                    normal_row.append((idx(new), b, net + b, _cost(net + b, s[\"buy\"], s[\"sell\"]) + wear, wear, lower, weight))\n                normal_trans.append(normal_row)\n        hours_ahead = slot_index * DT_H\n        surplus_kw = max(0.0, -net)\n\n        def early(b):\n            return early_bias * hours_ahead * max(0.0, b - surplus_kw) * DT_H if early_bias else 0.0\n        # Utan balansering och riktningsprissättning beror framtidsindexet bara på\n        # åtgärden, så interpolationen per (nivå, åtgärd) räknas en gång per kvart\n        # i stället för en gång per föregående läge.\n        interp = None\n        if Q == 1 and not track_direction:\n"
  ],
  [
   "                    else:\n                        fidx = k * Q + next_phase\n                        extra = switch_cost if k != mode_prev else 0.0\n                    if interp is not None:\n                        value, drift = interp[i][k]\n                        c = t[3] + value + extra\n                        if c < best - 1e-12:\n                            best, arg, arg_drift = c, k, drift\n                        continue\n                    # future_value inlinad: det här är planerarens innersta loop.\n                    lower, weight = t[5], t[6]\n",
   "                    else:\n                        fidx = k * Q + next_phase\n                        extra = switch_cost if k != mode_prev else 0.0\n                    if interp is not None:\n                        value, drift = interp[i][k]\n                        c = t[3] + early(t[1]) + value + extra\n                        if c < best - 1e-12:\n                            best, arg, arg_drift = c, k, drift\n                        continue\n                    # future_value inlinad: det här är planerarens innersta loop.\n                    lower, weight = t[5], t[6]\n"
  ],
  [
   "                            drift = value - rounded if math.isfinite(rounded) else 0.0\n                        else:\n                            value, drift = future[t[0]][fidx], 0.0\n                    else:\n                        value, drift = future[lower][fidx], 0.0\n                    c = t[3] + value + extra\n                    if c < best - 1e-12:\n                        best, arg, arg_drift = c, k, drift\n                cur[i][prev], ch[i][prev], ch_drift[i][prev] = best, arg, arg_drift\n        future = cur\n        choice.append((ch, trans, normal_trans, ch_drift))\n",
   "                            drift = value - rounded if math.isfinite(rounded) else 0.0\n                        else:\n                            value, drift = future[t[0]][fidx], 0.0\n                    else:\n                        value, drift = future[lower][fidx], 0.0\n                    c = t[3] + early(t[1]) + value + extra\n                    if c < best - 1e-12:\n                        best, arg, arg_drift = c, k, drift\n                cur[i][prev], ch[i][prev], ch_drift[i][prev] = best, arg, arg_drift\n        future = cur\n        choice.append((ch, trans, normal_trans, ch_drift))\n"
  ],
  [
   "        water_background = hot_water_reservations.off_profile(engine, now)\n        slots = hot_water_reservations.apply(slots, hot_water, water_background, now.timestamp())\n        forecast = [(t, slots[i]['load_kw'], solar) for i, (t, _, solar) in enumerate(forecast)]\n    slots = apply_import_discount(slots, now, support_rate)\n    command_kw = battery_learning.planning_kw(settings, \"charge\")\n    schedule_kw = command_kw if comparison else live_charge_kw(command_kw, _charge_samples(engine, now))\n    params = dict(soc0_kwh=soc_pct / 100.0 * cap, capacity_kwh=cap,\n                  reserve_kwh=settings[\"discharge_floor_soc\"] / 100.0 * cap,\n                  max_kwh=settings[\"normal_max_soc\"] / 100.0 * cap,\n                  charge_kw=schedule_kw,\n                  discharge_kw=battery_learning.planning_kw(settings, \"discharge\"),\n",
   "        water_background = hot_water_reservations.off_profile(engine, now)\n        slots = hot_water_reservations.apply(slots, hot_water, water_background, now.timestamp())\n        forecast = [(t, slots[i]['load_kw'], solar) for i, (t, _, solar) in enumerate(forecast)]\n    slots = apply_import_discount(slots, now, support_rate)\n    command_kw = battery_learning.planning_kw(settings, \"charge\")\n    live_kw = command_kw if comparison else live_charge_kw(command_kw, _charge_samples(engine, now))\n    margin = 1.0 if comparison else _clamped(_st.get(\"battery_plan_charge_margin\"), DEFAULT_CHARGE_MARGIN, 0.5, 1.0)\n    early_bias = 0.0 if comparison else _clamped(_st.get(\"battery_plan_early_bias\"), DEFAULT_EARLY_BIAS, 0.0, 0.2)\n    schedule_kw = min(live_kw, round(command_kw * margin, 2))\n    params = dict(soc0_kwh=soc_pct / 100.0 * cap, capacity_kwh=cap,\n                  reserve_kwh=settings[\"discharge_floor_soc\"] / 100.0 * cap,\n                  max_kwh=settings[\"normal_max_soc\"] / 100.0 * cap,\n                  charge_kw=schedule_kw,\n                  discharge_kw=battery_learning.planning_kw(settings, \"discharge\"),\n"
  ],
  [
   "                  cycle_cost=settings.get(\"cycle_cost\", 0.30), terminal_pct=terminal_pct,\n                  allow_export=allow_export,\n                  charge_wear_cost_sek_per_kwh=settings.get(\"charge_wear_cost_sek_per_kwh\", 0.0),\n                  discharge_wear_cost_sek_per_kwh=settings.get(\"discharge_wear_cost_sek_per_kwh\", 0.0),\n                  reversal_cost_sek=settings.get(\"reversal_cost_sek\", 0.0),\n                  grid_limit_kw=settings.get(\"grid_limit_kw\"))\n    balance = settings.get(\"balance_request\") or {}\n    support_credit = 0.0\n    if use_lab_support and allow_export and complete_prices and not balance.get(\"request\"):\n        import battery_support\n        quote = battery_support.estimated_quote(engine, nordpool.cost_settings(), now)\n",
   "                  cycle_cost=settings.get(\"cycle_cost\", 0.30), terminal_pct=terminal_pct,\n                  allow_export=allow_export,\n                  charge_wear_cost_sek_per_kwh=settings.get(\"charge_wear_cost_sek_per_kwh\", 0.0),\n                  discharge_wear_cost_sek_per_kwh=settings.get(\"discharge_wear_cost_sek_per_kwh\", 0.0),\n                  reversal_cost_sek=settings.get(\"reversal_cost_sek\", 0.0),\n                  grid_limit_kw=settings.get(\"grid_limit_kw\"), early_bias=early_bias)\n    balance = settings.get(\"balance_request\") or {}\n    support_credit = 0.0\n    if use_lab_support and allow_export and complete_prices and not balance.get(\"request\"):\n        import battery_support\n        quote = battery_support.estimated_quote(engine, nordpool.cost_settings(), now)\n"
  ],
  [
   "    r[\"balance_now\"] = bool(r[\"rows\"] and r[\"rows\"][0].get(\"balance\"))\n    r[\"balance_target_soc\"] = balance.get(\"target_soc\") if r[\"balance_now\"] else None\n    r[\"balance_hold_now\"] = bool(r[\"rows\"] and r[\"rows\"][0].get(\"balance_hold\"))\n    sim_kw = r[\"rows\"][0][\"battery_kw\"] if r[\"rows\"] else None\n    r[\"power_now_w\"] = command_power_w(r[\"action_now\"], sim_kw, command_kw, schedule_kw)\n    if schedule_kw + 0.05 < command_kw:\n        r[\"live_charge_note\"] = (\n            f\"Pågående laddning håller {schedule_kw:.1f} kW, så resten av dygnet planeras i den takten. \"\n            f\"Beställningen är fortfarande upp till {command_kw:.1f} kW.\"\n        )\n        print(f\"🔋 {r['live_charge_note']}\")\n    if not allow_export and r[\"action_now\"] == \"discharge\":\n        r[\"action_now\"] = \"auto\"        # självförbrukning täcker huset exakt och säljer aldrig från batteriet\n",
   "    r[\"balance_now\"] = bool(r[\"rows\"] and r[\"rows\"][0].get(\"balance\"))\n    r[\"balance_target_soc\"] = balance.get(\"target_soc\") if r[\"balance_now\"] else None\n    r[\"balance_hold_now\"] = bool(r[\"rows\"] and r[\"rows\"][0].get(\"balance_hold\"))\n    sim_kw = r[\"rows\"][0][\"battery_kw\"] if r[\"rows\"] else None\n    r[\"power_now_w\"] = command_power_w(r[\"action_now\"], sim_kw, command_kw, schedule_kw)\n    if live_kw + 0.05 < command_kw:\n        r[\"live_charge_note\"] = (\n            f\"Pågående laddning håller {live_kw:.1f} kW, så resten av dygnet planeras i den takten. \"\n            f\"Beställningen är fortfarande upp till {command_kw:.1f} kW.\"\n        )\n        print(f\"🔋 {r['live_charge_note']}\")\n    if not allow_export and r[\"action_now\"] == \"discharge\":\n        r[\"action_now\"] = \"auto\"        # självförbrukning täcker huset exakt och säljer aldrig från batteriet\n"
  ]
 ],
 "smartbox/plan_snapshot.py": [
  [
   "    'soc0_kwh', 'capacity_kwh', 'reserve_kwh', 'max_kwh', 'charge_kw', 'discharge_kw',\n    'eff', 'step_kwh', 'switch_cost', 'cycle_cost', 'terminal_pct', 'allow_export',\n    'charge_wear_cost_sek_per_kwh', 'discharge_wear_cost_sek_per_kwh',\n    'reversal_cost_sek', 'ev_mode', 'allowed',\n    'balance_target_kwh', 'balance_hold_slots', 'balance_deadline_slots', 'balance_standby',\n    'charge_efficiency', 'discharge_efficiency', 'standby_kw', 'grid_limit_kw',\n}\nSLOT_NUMBERS = ('buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw')\n_queue = Queue(maxsize=1)\n_lock = threading.Lock()\n_worker = None\n",
   "    'soc0_kwh', 'capacity_kwh', 'reserve_kwh', 'max_kwh', 'charge_kw', 'discharge_kw',\n    'eff', 'step_kwh', 'switch_cost', 'cycle_cost', 'terminal_pct', 'allow_export',\n    'charge_wear_cost_sek_per_kwh', 'discharge_wear_cost_sek_per_kwh',\n    'reversal_cost_sek', 'ev_mode', 'allowed',\n    'balance_target_kwh', 'balance_hold_slots', 'balance_deadline_slots', 'balance_standby',\n    'charge_efficiency', 'discharge_efficiency', 'standby_kw', 'grid_limit_kw', 'early_bias',\n}\nSLOT_NUMBERS = ('buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw')\n_queue = Queue(maxsize=1)\n_lock = threading.Lock()\n_worker = None\n"
  ],
  [
   "        bound.arguments.pop('standby_kw', None)  # Irrelevant new option must not rewrite old capture identities.\n    if bound.arguments.get('balance_standby') is False:\n        bound.arguments.pop('balance_standby', None)\n    if bound.arguments.get('grid_limit_kw') is None:\n        bound.arguments.pop('grid_limit_kw', None)    # ingen säkringsgräns känd: som före alternativet fanns, så äldre fångster behåller sin identitet\n    from battery_efficiency import resolve\n    resolve(bound.arguments['eff'], bound.arguments['charge_efficiency'], bound.arguments['discharge_efficiency'])\n    clean = {k: (sorted(v) if k == 'allowed' else v) for k, v in bound.arguments.items() if k != 'slots'}\n    return {'slots': out, 'params': clean}\n\n",
   "        bound.arguments.pop('standby_kw', None)  # Irrelevant new option must not rewrite old capture identities.\n    if bound.arguments.get('balance_standby') is False:\n        bound.arguments.pop('balance_standby', None)\n    if bound.arguments.get('grid_limit_kw') is None:\n        bound.arguments.pop('grid_limit_kw', None)    # ingen säkringsgräns känd: som före alternativet fanns, så äldre fångster behåller sin identitet\n    if not bound.arguments.get('early_bias'):\n        bound.arguments.pop('early_bias', None)       # utan tidig-start-bias: som före alternativet fanns, äldre fångster behåller sin identitet\n    from battery_efficiency import resolve\n    resolve(bound.arguments['eff'], bound.arguments['charge_efficiency'], bound.arguments['discharge_efficiency'])\n    clean = {k: (sorted(v) if k == 'allowed' else v) for k, v in bound.arguments.items() if k != 'slots'}\n    return {'slots': out, 'params': clean}\n\n"
  ]
 ]
}
NEW = {}

def target(rel):
    return os.path.join(SB, rel[len("smartbox/"):]) if rel.startswith("smartbox/") else os.path.join(WEB, rel[len("webdashboard/"):])

def read(p):
    return open(p, encoding="utf-8").read()

plan = {}
for rel, content in NEW.items():
    p = target(rel)
    if undo:
        if os.path.exists(p) and not dry:
            os.remove(p); print("borttagen:", p)
        continue
    if dry:
        print("torrkörning ok (ny fil):", p)
    else:
        open(p, "w", encoding="utf-8").write(content); print("skriven:", p)
for rel, reps in JOBS.items():
    p = target(rel)
    bak = p + ".margin238.orig"
    if undo:
        if os.path.exists(bak):
            plan[p] = read(bak)
        continue
    s = read(p)
    if all(new in s for _, new in reps):
        print(rel, ": redan patchad")
        continue
    if os.path.exists(bak):
        s = read(bak)
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"{rel}: ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
        s = s.replace(old, new)
    plan[p] = s
for p, s in plan.items():
    if dry:
        print("torrkörning ok:", p)
        continue
    if not undo and not os.path.exists(p + ".margin238.orig"):
        open(p + ".margin238.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
