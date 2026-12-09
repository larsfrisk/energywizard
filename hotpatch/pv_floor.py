"""Solgolvet från exporten: av i mörker och kan stängas av (mot 1.2.240)
Användning i behållaren:
   python3 pv_floor.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .pv_floor.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "smartbox/energy_balance.py": [
  [
   "        return 0.0\n    limit = max(float(max_power_w or 0), 10000.0) * 1.5\n    return 0.0 if abs(power_w) > limit else float(power_w)\n\n\ndef pv_floor_from_export(raw_pv_w, grid_net_w, battery_w) -> float:\n    \"\"\"Solproduktionen kan aldrig vara mindre än den export solen står för (fryst solgivare, t.ex. SolarEdge).\n    grid_net_w: + = köper, - = säljer. battery_w: + = laddar. Ett batteri som laddar ur och säljer står för en del av\n    exporten, och den delen är inte sol (#175: 7,7 kW \"sol\" i mörker när batteriet sålde 7,7 kW).\"\"\"\n    raw = raw_pv_w or 0.0\n    export_from_sun = max(0.0, -(grid_net_w or 0.0) - max(0.0, -(battery_w or 0.0)))\n    return max(raw, export_from_sun)\n\n\ndef pump_el_w(pump_data: dict | None, estimate_w) -> float:\n",
   "        return 0.0\n    limit = max(float(max_power_w or 0), 10000.0) * 1.5\n    return 0.0 if abs(power_w) > limit else float(power_w)\n\n\ndef pv_floor_enabled(setting) -> bool:\n    \"\"\"Inställningen pv_floor_from_export (standard på). Av för den som har en pålitlig solgivare och en annan källa\n    som exporterar bakom samma mätare (t.ex. ett batteri med stödtjänster): då tolkas inte den exporten som sol.\"\"\"\n    return str(setting).strip().lower() not in (\"false\", \"0\", \"nej\", \"no\", \"off\")\n\n\ndef pv_floor_from_export(raw_pv_w, grid_net_w, battery_w, sun_up=True) -> float:\n    \"\"\"Solproduktionen kan aldrig vara mindre än den export solen står för (fryst solgivare, t.ex. SolarEdge).\n    grid_net_w: + = köper, - = säljer. battery_w: + = laddar. Ett batteri som laddar ur och säljer står för en del av\n    exporten, och den delen är inte sol (#175: 7,7 kW \"sol\" i mörker när batteriet sålde 7,7 kW).\n    sun_up=False (solen under horisonten): ingen sol kan finnas, så golvet gäller inte. En liten export i mörkret\n    (mätbrus eller en post som släpar efter när batteriet nyss slutat ladda ur) blev annars \"Sol producerar 113 W\".\"\"\"\n    raw = raw_pv_w or 0.0\n    if not sun_up:\n        return raw\n    export_from_sun = max(0.0, -(grid_net_w or 0.0) - max(0.0, -(battery_w or 0.0)))\n    return max(raw, export_from_sun)\n\n\ndef pump_el_w(pump_data: dict | None, estimate_w) -> float:\n"
  ]
 ],
 "smartbox/main.py": [
  [
   "            # en del av exporten, och den får inte räknas som sol (#175: 7,7 kW \"sol\" mitt i natten).\n            try:\n                _battery_early = battery_driver.read_state() or {}\n            except Exception:\n                _battery_early = {}\n            if solar_data is not None:\n                _raw_pv = solar_data.get('pv_power_w') or 0\n                _bat_pre = energy_balance.plausible_battery_w(_battery_early.get(\"power_w\"),\n                                                              getattr(battery_driver, \"max_power_w\", None))\n                _pv_floor = energy_balance.pv_floor_from_export(_raw_pv, avg_net, _bat_pre)\n                if _raw_pv < _pv_floor:\n                    solar_data['pv_power_w'] = _pv_floor\n            solar_prod_w = (solar_data.get('pv_power_w') or 0) if solar_data else 0  # pv kan vara None → 0\n            solar_is_shaky = False\n            \n",
   "            # en del av exporten, och den får inte räknas som sol (#175: 7,7 kW \"sol\" mitt i natten).\n            try:\n                _battery_early = battery_driver.read_state() or {}\n            except Exception:\n                _battery_early = {}\n            if solar_data is not None and energy_balance.pv_floor_enabled(_ew_settings.get('pv_floor_from_export', True)):\n                _raw_pv = solar_data.get('pv_power_w') or 0\n                _bat_pre = energy_balance.plausible_battery_w(_battery_early.get(\"power_w\"),\n                                                              getattr(battery_driver, \"max_power_w\", None))\n                try:\n                    _sun_up = weather.estimate_solar_w(0.0, now) > 0       # soluppgång-solnedgång: ingen sol finns i mörkret\n                except Exception:\n                    _sun_up = True\n                _pv_floor = energy_balance.pv_floor_from_export(_raw_pv, avg_net, _bat_pre, _sun_up)\n                if _raw_pv < _pv_floor:\n                    solar_data['pv_power_w'] = _pv_floor\n            solar_prod_w = (solar_data.get('pv_power_w') or 0) if solar_data else 0  # pv kan vara None → 0\n            solar_is_shaky = False\n            \n"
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
    bak = p + ".pv_floor.orig"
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
    if not undo and not os.path.exists(p + ".pv_floor.orig"):
        open(p + ".pv_floor.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
