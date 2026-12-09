"""Export ur batteriet räknas inte som solöverskott (mot 1.2.240)
Användning i behållaren:
   python3 solar_net.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .solar_net.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "smartbox/main.py": [
  [
   "import electric_heat_control  # #431: prisstyrning av elvärme med egen termostat (zoner), skugga tills control är true\nimport night_charge          # #645: laddbox som bara kan på/av, de billigaste timmarna under natten\nimport ev_handshake      # Generisk laddar-handskakning (vilken fysisk laddare hör till vilken bil)\nimport decision_summary  # Vad görs nu och varför, per enhet (ur gpm.py:s logg)\nimport solar_write_guard # Hur ofta exportgränsen får skrivas (flashminnet i växelriktaren)\nimport config_watch      # Startar om motorn när house_config.yaml ändras\nimport battery_control   # Husbatteriet som del av hela systemet (styr / samarbete / av)\nimport sofar_shadow      # Sofar HYD: skuggrecept, skriver inga register (#395)\nimport growatt_shadow    # Growatt hybrid: skuggrecept, skriver inga register (#395)\nimport saj_shadow        # SAJ H2: skuggrecept, skriver inga register (#395)\n",
   "import electric_heat_control  # #431: prisstyrning av elvärme med egen termostat (zoner), skugga tills control är true\nimport night_charge          # #645: laddbox som bara kan på/av, de billigaste timmarna under natten\nimport ev_handshake      # Generisk laddar-handskakning (vilken fysisk laddare hör till vilken bil)\nimport decision_summary  # Vad görs nu och varför, per enhet (ur gpm.py:s logg)\nimport solar_write_guard # Hur ofta exportgränsen får skrivas (flashminnet i växelriktaren)\nimport solar_net  # Export ur batteriet räknas inte som solöverskott\nimport config_watch      # Startar om motorn när house_config.yaml ändras\nimport battery_control   # Husbatteriet som del av hela systemet (styr / samarbete / av)\nimport sofar_shadow      # Sofar HYD: skuggrecept, skriver inga register (#395)\nimport growatt_shadow    # Growatt hybrid: skuggrecept, skriver inga register (#395)\nimport saj_shadow        # SAJ H2: skuggrecept, skriver inga register (#395)\n"
  ],
  [
   "            # ============================================================\n            # 🧠 GPM UTVÄRDERING\n            # ============================================================\n            gpm_state = {\n                'now': now, 'current_price': current_price, 'all_prices': all_prices,\n                'pv_power_w': solar_now, 'avg_net_w': avg_net,\n                'predicted_base_load_kw': dynamic_predicted_base_load_kw,\n                'consumed_kwh_this_hour': float(consumed_kwh_this_hour),\n                'predicted_cooling_rate': predicted_cooling_rate,\n                'peak_shaving_enabled': cfg.get(\"peak_shaving_enabled\", True), 'solar_is_shaky': solar_is_shaky,\n                'solar_auto_export': str(all_overrides.get(\"solar_auto_export\", \"true\")).lower() != \"false\",\n",
   "            # ============================================================\n            # 🧠 GPM UTVÄRDERING\n            # ============================================================\n            gpm_state = {\n                'now': now, 'current_price': current_price, 'all_prices': all_prices,\n                'pv_power_w': solar_now,\n                # Export ur batteriet är inte solöverskott: gpm startar värme, varmvatten, spa och bil på avg_net_w < 0.\n                # grid_net_w är verkligt nät (PI-regulatorn vid minuspris ska se allt som lämnar huset).\n                'avg_net_w': solar_net.solar_attributed_net(avg_net, _bat_w, solar_now), 'grid_net_w': avg_net,\n                'predicted_base_load_kw': dynamic_predicted_base_load_kw,\n                'consumed_kwh_this_hour': float(consumed_kwh_this_hour),\n                'predicted_cooling_rate': predicted_cooling_rate,\n                'peak_shaving_enabled': cfg.get(\"peak_shaving_enabled\", True), 'solar_is_shaky': solar_is_shaky,\n                'solar_auto_export': str(all_overrides.get(\"solar_auto_export\", \"true\")).lower() != \"false\",\n"
  ]
 ],
 "smartbox/gpm.py": [
  [
   "            # --- AI: Auto-Tuning av PI-parametrar ---\n            self.kp, self.ki = learning.get_optimal_pi_params()\n            \n            # PI-regulator för att hålla nettoexporten på 0 W\n            setpoint = 0.0\n            error = setpoint - avg_net\n\n            # Beräkna dt (tidsskillnad sedan senaste körning, antar 60s första gången)\n            dt = (now - self.last_pi_time).total_seconds() if self.last_pi_time is not None else 60.0\n            self.last_pi_time = now\n\n",
   "            # --- AI: Auto-Tuning av PI-parametrar ---\n            self.kp, self.ki = learning.get_optimal_pi_params()\n            \n            # PI-regulator för att hålla nettoexporten på 0 W\n            setpoint = 0.0\n            error = setpoint - (state['grid_net_w'] if 'grid_net_w' in state else avg_net)    # verkligt nät, inte solandelen (solar_net.py)\n\n            # Beräkna dt (tidsskillnad sedan senaste körning, antar 60s första gången)\n            dt = (now - self.last_pi_time).total_seconds() if self.last_pi_time is not None else 60.0\n            self.last_pi_time = now\n\n"
  ]
 ]
}
NEW = {
 "smartbox/solar_net.py": "\"\"\"Nätet sett som solöverskott: export som kommer ur husbatteriet är inte sol.\n\ngpm.py tolkar ett negativt avg_net_w (export) som solöverskott och startar då värmepumpens värmelagring, varmvatten,\nspabad och solladdning av bilen. När batteriet säljer el (planen eller peak-regeln) exporterar huset utan att solen\ngör det, och lasterna startar på batteriets el (2026-12-09: \"Kraftigt solöverskott (7290 W)\" med −5,5 °C ute och\nbatteriet som laddade ur 8,6 kW).\n\"\"\"\n\n\ndef solar_attributed_net(net_w, battery_w, pv_w):\n    \"\"\"Nätets effekt (köp +, export −) räknad bara på exporten som solen står för.\n\n    net_w: elmätarens effekt. battery_w: batteriets effekt, + laddar och − laddar ur. pv_w: solproduktionen.\n    Bara export medan batteriet laddar ur ändras: urladdningen dras bort, och solens andel är aldrig större än vad\n    solcellerna producerar (om produktionen är känd och över 0). Allt annat lämnas orört.\"\"\"\n    try:\n        net = float(net_w)\n    except (TypeError, ValueError):\n        return net_w\n    discharge = max(0.0, -float(battery_w or 0.0))\n    if net >= 0 or discharge <= 0:\n        return net_w\n    from_sun = -net - discharge\n    if pv_w and float(pv_w) > 0:\n        from_sun = min(from_sun, float(pv_w))\n    return -max(0.0, from_sun)\n"
}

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
    bak = p + ".solar_net.orig"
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
    if not undo and not os.path.exists(p + ".solar_net.orig"):
        open(p + ".solar_net.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
