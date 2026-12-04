"""NIBE: läs driftprioritet (register 1028) så att varmvatten syns som varmvatten, och släck värmeindikeringen under varmvatten (fix/nibe-hot-water-state).
Användning i behållaren:
   python3 nibe_hot_water.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .nibe_hw.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "smartbox/drivers/heatpump_nibe_local.py": [
  [
   "           \"compressor_frequency_hz\", \"compressor_power_w\", \"heat_produced_kwh_1h\", \"electric_used_kwh_1h\",\n           \"hot_water_power_w\")\n# Mätvärden som visas på Värmepump-fliken (aldrig skrivbara). Registren är lästa ur en riktig S1255 (2026-11-06):\n",
   "           \"compressor_frequency_hz\", \"compressor_power_w\", \"heat_produced_kwh_1h\", \"electric_used_kwh_1h\",\n           \"hot_water_power_w\", \"operating_priority\")\n# Pumpens driftprioritet (NIBE Modbus S-serie, gemensamma register: \"Operating prioritisation\", 1028, FC04, u8):\n# 10 = av, 20 = varmvatten, 30 = värme, 40 = pool, 60 = kyla. Ger hotwater_valve (1 = varmvatten) som översikten och\n# värmemodellen använder för att skilja varmvattenladdning från husvärme.\n_PRIORITY_REGISTER = 1028\n_PRIORITY_VALUES = {10: \"off\", 20: \"hot_water\", 30: \"heat\", 40: \"pool\", 60: \"cooling\"}\n# Mätvärden som visas på Värmepump-fliken (aldrig skrivbara). Registren är lästa ur en riktig S1255 (2026-11-06):\n"
  ],
  [
   "            bindings[\"compressor_running\"] = {\"register\": 1100}\n            bindings.update(_METRIC_REGISTERS)\n",
   "            bindings[\"compressor_running\"] = {\"register\": 1100}\n            bindings[\"operating_priority\"] = {\"register\": _PRIORITY_REGISTER}\n            bindings.update(_METRIC_REGISTERS)\n"
  ],
  [
   "                    value = bool(value) if value in (0, 1) else None\n                elif field == \"operating_mode\":\n",
   "                    value = bool(value) if value in (0, 1) else None\n                elif field == \"operating_priority\":\n                    value = int(value) if value == int(value) and int(value) in _PRIORITY_VALUES else None\n                elif field == \"operating_mode\":\n"
  ],
  [
   "                pass\n        result.update(_raw_point_count=len(points), _received_at=datetime.now(timezone.utc).isoformat(),\n",
   "                pass\n        prio = result.get(\"operating_priority\")\n        result[\"hotwater_valve\"] = None if prio is None else int(prio == 20)\n        result.update(_raw_point_count=len(points), _received_at=datetime.now(timezone.utc).isoformat(),\n"
  ]
 ],
 "smartbox/live_flow.py": [
  [
   "            aux = (f\"tillsats {' + '.join(steps)}\" + (f\" {apct:.0f} %\" if apct else \"\")) if steps else \"ingen tillsats\"\n        add(\"varmepump\", \"Värmepump\", \"🌡️\", kw * 1000.0, (comp or 0) > 0 or kw > 0.1,\n            # #184: utan kompressorgivare vet vi inte om pumpen går - då står inget läge (förut \"Vilar\")\n            \" · \".join(p for p in (\"Går\" if (comp or 0) > 0 or kw > 0.1 else \"Vilar\" if comp is not None else \"\",\n                                   f\"inne {indoor:.1f} °C\" if indoor is not None else \"\", aux) if p),\n",
   "            aux = (f\"tillsats {' + '.join(steps)}\" + (f\" {apct:.0f} %\" if apct else \"\")) if steps else \"ingen tillsats\"\n        # Pumpen rapporterar vad den gör (NIBE: driftprioritet, Thermia: växelventil). Går kompressorn på varmvatten står det så,\n        # annars ser det ut som husvärme.\n        hw_valve = _f(r.get(\"hotwater_valve\"))\n        running_hw = hw_valve is not None and hw_valve > 0 and ((comp or 0) > 0 or kw > 0.1)\n        # Går pumpen på varmvatten värmer den inte huset: Värmepump-rutan släcks och säger \"varmvatten\", elen visas på Varmvatten-rutan.\n        add(\"varmepump\", \"Värmepump\", \"🌡️\", kw * 1000.0, ((comp or 0) > 0 or kw > 0.1) and not running_hw,\n            # #184: utan kompressorgivare vet vi inte om pumpen går - då står inget läge (förut \"Vilar\")\n            \" · \".join(p for p in (\"varmvatten\" if running_hw else\n                                   \"Går\" if (comp or 0) > 0 or kw > 0.1 else \"Vilar\" if comp is not None else \"\",\n                                   f\"inne {indoor:.1f} °C\" if indoor is not None else \"\", aux) if p),\n"
  ],
  [
   "        if wt is not None:\n            heating_water = (comp or 0) > 0 and _f(r.get(\"water_mode\")) == WATER_ON\n            add(\"varmvatten\", \"Varmvatten\", \"💧\", None, heating_water,\n                f\"{wt:.0f} °C\" + (\" · värms\" if heating_water else \"\"), \"varmepump\")\n",
   "        if wt is not None:\n            # Uppmätt läge går före EW:s egen begäran när pumpen rapporterar det\n            heating_water = (comp or 0) > 0 and (hw_valve > 0 if hw_valve is not None else _f(r.get(\"water_mode\")) == WATER_ON)\n            add(\"varmvatten\", \"Varmvatten\", \"💧\", kw * 1000.0 if running_hw else None, heating_water,\n                f\"{wt:.0f} °C\" + (\" · värms\" if heating_water else \"\"), \"varmepump\")\n"
  ]
 ],
 "smartbox/i18n/en.json": [
  [
   " \"vad panelerna gav\": \"what the panels gave\",\n \"vilar\": \"idle\",\n",
   " \"vad panelerna gav\": \"what the panels gave\",\n \"varmvatten\": \"hot water\",\n \"vilar\": \"idle\",\n"
  ]
 ],
 "smartbox/i18n/cs.json": [
  [
   "  \"vad panelerna gav\": \"výroba panelů\",\n  \"vilar\": \"v klidu\",\n",
   "  \"vad panelerna gav\": \"výroba panelů\",\n  \"varmvatten\": \"teplá voda\",\n  \"vilar\": \"v klidu\",\n"
  ]
 ]
}

def target(rel):
    return os.path.join(SB, rel[len("smartbox/"):]) if rel.startswith("smartbox/") else os.path.join(WEB, rel[len("webdashboard/"):])

def read(p):
    return open(p, encoding="utf-8").read()

plan = {}
for rel, reps in JOBS.items():
    p = target(rel)
    bak = p + ".nibe_hw.orig"
    if undo:
        if os.path.exists(bak):
            plan[p] = read(bak)
        continue
    s = read(p)
    if all(new in s for _, new in reps):
        print(rel, ": redan patchad")
        continue
    if os.path.exists(bak):                 # tidigare version: börja om från originalet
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
    if not undo and not os.path.exists(p + ".nibe_hw.orig"):
        open(p + ".nibe_hw.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
