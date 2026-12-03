"""Ledtid för värmen: sänk börvärdet före dyrt (heat_lead_minutes), höj före billigt (heat_lead_up_minutes).
Användning i behållaren (docker exec -it app_9f1cf28e_smartbox sh):
   python3 heat_lead.py /smartbox [--dry] [--undo] [--set /data/energywizard.json]
Idempotent, .heat_lead.orig-backup, avbryter utan ändring om ankarna inte stämmer. --set lägger in 60/60 om nycklarna saknas.
Starta om tillägget efteråt. Patchen försvinner när tillägget byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
dry, undo = "--dry" in args, "--undo" in args
setp = args[args.index("--set") + 1] if "--set" in args else None
root = next(a for a in args if not a.startswith("--") and a != setp)

LEAD = '            # Ledtid (2026-12-03, Lars): NIBE styr på gradminuter och kompressorn svarar 30 min-2 h 40 min efter ett börvärdesbyte.\n            # Utan ledtid byter EW börvärde först när priset byter. heat_lead_minutes sänker börvärdet så många minuter FÖRE dyrt,\n            # heat_lead_up_minutes höjer det FÖRE billigt (rampen styr takten uppåt). Golvvakten gäller som vanligt. Av när 0/saknas.\n            lead = None\n            try:\n                lead_dn = float(state.get(\'heat_lead_minutes\') or 0.0) / 60.0\n                lead_up = float(state.get(\'heat_lead_up_minutes\') or 0.0) / 60.0\n                if actions["pump_mode"] == "CHEAP" and lead_dn > 0 and ml_hz[1] is not None and 0 <= float(ml_hz[1]) <= lead_dn:\n                    lead = ("ned", float(ml_hz[1]))\n                elif actions["pump_mode"] == "EXPENSIVE" and lead_up > 0 and ml_hz[0] is not None and 0 <= float(ml_hz[0]) <= lead_up:\n                    lead = ("upp", float(ml_hz[0]))\n            except (TypeError, ValueError):\n                lead = None\n'
ELIF = '            elif lead and lead[0] == "ned" and indoor_temp >= fb_floor + 0.5:\n                fb_sp, fb_why = fb_lo, f"Ledtid: dyrt om {lead[1] * 60:.0f} min, sänker i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne"\n            elif lead and lead[0] == "upp" and indoor_temp < indoor_max - 0.5:\n                fb_sp, fb_why = fb_hi, f"Ledtid: billigt om {lead[1] * 60:.0f} min, höjer i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne"\n'
A1 = '            if low2 < fb_floor + 0.4 and glide:\n'
A2 = '            elif ml_w and ml_hz[0] is not None:\n'
M_OLD = '\'heat_ramp_minutes\': _ew_settings.get("heat_ramp_minutes"),'
M_INS = '\'heat_lead_minutes\': _ew_settings.get("heat_lead_minutes"), \'heat_lead_up_minutes\': _ew_settings.get("heat_lead_up_minutes"),\n                '
JOBS = {
    "gpm.py": [(A1, LEAD + A1), (A2, ELIF + A2)],
    "main.py": [(M_OLD, M_INS + M_OLD)],
}

plan = {}
for name, reps in JOBS.items():
    p = os.path.join(root, name)
    s = open(p, encoding="utf-8").read()
    if undo:
        if os.path.exists(p + ".heat_lead.orig"):
            plan[p] = open(p + ".heat_lead.orig", encoding="utf-8").read()
        continue
    if "heat_lead_minutes" in s:
        print(name, ": redan patchad")
        continue
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"{name}: ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
        s = s.replace(old, new)
    plan[p] = s
for p, s in plan.items():
    if dry:
        print("torrkörning ok:", p)
        continue
    if not undo and not os.path.exists(p + ".heat_lead.orig"):
        open(p + ".heat_lead.orig", "w", encoding="utf-8").write(open(p, encoding="utf-8").read())
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if setp and not dry and not undo:
    d = json.load(open(setp))
    ch = False
    for k in ("heat_lead_minutes", "heat_lead_up_minutes"):
        if d.get(k) is None:
            d[k], ch = 60, True
    if ch:
        open(setp + ".heat_lead.orig", "w").write(open(setp).read())
        json.dump(d, open(setp, "w"), ensure_ascii=False, indent=1)
        print("inställningar satta: 60/60 min")
print("klart - starta om tillägget" if not dry else "")
