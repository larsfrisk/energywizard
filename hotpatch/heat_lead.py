"""Ledtid för värmen (feat/heat-lead): sänk börvärdet före dyrt, höj före billigt, med fält i webben.
Användning i behållaren:
   python3 heat_lead.py [--dry] [--undo] [--set /data/energywizard.json]
Standard: /smartbox och /webdashboard (så ligger de i tilläggets behållare). Andra platser: --smartbox DIR --web DIR.
Idempotent, .heat_lead.orig-backup, avbryter utan ändring om något ankare inte stämmer. --set lägger in 60/60 om nycklarna saknas.
Starta om tillägget efteråt. Patchen försvinner när tillägget byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB, setp = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard"), opt("--set", None)

JOBS = {
 "smartbox/gpm.py": [
  [
   "                     and low2 >= fb_floor)\n            if low2 < fb_floor + 0.4 and glide:\n",
   "                     and low2 >= fb_floor)\n            # Ledtid (2026-12-03, Lars): NIBE styr på gradminuter och kompressorn svarar 30 min-2 h 40 min efter ett börvärdesbyte.\n            # Utan ledtid byter EW börvärde först när priset byter. heat_lead_minutes sänker börvärdet så många minuter FÖRE dyrt,\n            # heat_lead_up_minutes höjer det FÖRE billigt (rampen styr takten uppåt). Golvvakten gäller som vanligt. Av när 0/saknas.\n            lead = None\n            try:\n                lead_dn = float(state.get('heat_lead_minutes') or 0.0) / 60.0\n                lead_up = float(state.get('heat_lead_up_minutes') or 0.0) / 60.0\n                if actions[\"pump_mode\"] == \"CHEAP\" and lead_dn > 0 and ml_hz[1] is not None and 0 <= float(ml_hz[1]) <= lead_dn:\n                    lead = (\"ned\", float(ml_hz[1]))\n                elif actions[\"pump_mode\"] == \"EXPENSIVE\" and lead_up > 0 and ml_hz[0] is not None and 0 <= float(ml_hz[0]) <= lead_up:\n                    lead = (\"upp\", float(ml_hz[0]))\n            except (TypeError, ValueError):\n                lead = None\n            if low2 < fb_floor + 0.4 and glide:\n"
  ],
  [
   "                fb_sp, fb_why = fb_floor + 1.0, f\"Nära golvet, de två kallaste rummen {low2:.1f} °C\"\n            elif ml_w and ml_hz[0] is not None:\n",
   "                fb_sp, fb_why = fb_floor + 1.0, f\"Nära golvet, de två kallaste rummen {low2:.1f} °C\"\n            elif lead and lead[0] == \"ned\" and indoor_temp >= fb_floor + 0.5:\n                fb_sp, fb_why = fb_lo, f\"Ledtid: dyrt om {lead[1] * 60:.0f} min, sänker i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne\"\n            elif lead and lead[0] == \"upp\" and indoor_temp < indoor_max - 0.5:\n                fb_sp, fb_why = fb_hi, f\"Ledtid: billigt om {lead[1] * 60:.0f} min, höjer i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne\"\n            elif ml_w and ml_hz[0] is not None:\n"
  ]
 ],
 "smartbox/main.py": [
  [
   "                'heat_feedback_min_sp': _ew_settings.get(\"heat_feedback_min_sp\"), 'heat_feedback_max_sp': _ew_settings.get(\"heat_feedback_max_sp\"),\n                'heat_ramp_minutes': _ew_settings.get(\"heat_ramp_minutes\"), 'heat_ramp_step': _ew_settings.get(\"heat_ramp_step\"), 'heat_ramp_step_cold': _ew_settings.get(\"heat_ramp_step_cold\"),\n",
   "                'heat_feedback_min_sp': _ew_settings.get(\"heat_feedback_min_sp\"), 'heat_feedback_max_sp': _ew_settings.get(\"heat_feedback_max_sp\"),\n                'heat_lead_minutes': _ew_settings.get(\"heat_lead_minutes\"), 'heat_lead_up_minutes': _ew_settings.get(\"heat_lead_up_minutes\"),\n                'heat_ramp_minutes': _ew_settings.get(\"heat_ramp_minutes\"), 'heat_ramp_step': _ew_settings.get(\"heat_ramp_step\"), 'heat_ramp_step_cold': _ew_settings.get(\"heat_ramp_step_cold\"),\n"
  ]
 ],
 "webdashboard/app.py": [
  [
   "    st = ew_settings.load()\n    return {\"mode\": st.get(\"heat_feedback\") or \"av\", \"min_sp\": st.get(\"heat_feedback_min_sp\"), \"max_sp\": st.get(\"heat_feedback_max_sp\")}\n\n",
   "    st = ew_settings.load()\n    return {\"mode\": st.get(\"heat_feedback\") or \"av\", \"min_sp\": st.get(\"heat_feedback_min_sp\"), \"max_sp\": st.get(\"heat_feedback_max_sp\"),\n            \"lead_min\": st.get(\"heat_lead_minutes\"), \"lead_up_min\": st.get(\"heat_lead_up_minutes\")}\n\n"
  ],
  [
   "            upd[f\"heat_feedback_{k}\"] = v\n    lo, hi = upd.get(\"heat_feedback_min_sp\", ew_settings.get(\"heat_feedback_min_sp\")), upd.get(\"heat_feedback_max_sp\", ew_settings.get(\"heat_feedback_max_sp\"))\n",
   "            upd[f\"heat_feedback_{k}\"] = v\n    for k, key in ((\"lead_min\", \"heat_lead_minutes\"), (\"lead_up_min\", \"heat_lead_up_minutes\")):   # ledtid i minuter, 0-240 (tomt/0 = av)\n        if k in body:\n            v = body[k]\n            if v in (None, \"\"):\n                upd[key] = None\n                continue\n            try:\n                v = float(v)\n            except (TypeError, ValueError):\n                return JSONResponse({\"detail\": \"Ledtiden ska vara ett tal\"}, status_code=400)\n            if not 0.0 <= v <= 240.0:\n                return JSONResponse({\"detail\": \"Ledtiden ska vara 0–240 minuter\"}, status_code=400)\n            upd[key] = v\n    lo, hi = upd.get(\"heat_feedback_min_sp\", ew_settings.get(\"heat_feedback_min_sp\")), upd.get(\"heat_feedback_max_sp\", ew_settings.get(\"heat_feedback_max_sp\"))\n"
  ]
 ],
 "webdashboard/static/app.js": [
  [
   "      <div class=\"note\">Tomt = standard (en grad under dyrt-temperaturen och en över billigt-temperaturen). Tillåtet 15–25 °C. Innetemperaturen hålls ändå mellan golvet och maxgränsen.</div>\n    </div>`;\n",
   "      <div class=\"note\">Tomt = standard (en grad under dyrt-temperaturen och en över billigt-temperaturen). Tillåtet 15–25 °C. Innetemperaturen hålls ändå mellan golvet och maxgränsen.</div>\n      <div class=\"numfield\" style=\"margin-top:8px\">Ledtid: sänk <input type=\"number\" id=\"hfleaddn\" step=\"5\" min=\"0\" max=\"240\" placeholder=\"0\"> min före dyrt · höj\n        <input type=\"number\" id=\"hfleadup\" step=\"5\" min=\"0\" max=\"240\" placeholder=\"0\"> min före billigt\n        <button class=\"icobtn\" id=\"hfleadsave\">Spara</button></div>\n      <div class=\"note\">Värmepumpen styr på gradminuter och svarar först 30 minuter till flera timmar efter ett börvärdesbyte. Med ledtid byts börvärdet före prisskiftet. Tomt eller 0 = av. Golvvakten gäller som vanligt.</div>\n    </div>`;\n"
  ],
  [
   "  api(\"api/heat-feedback\").then((r) => { document.querySelectorAll(\"#hfseg button\").forEach((b) => b.classList.toggle(\"on\", b.dataset.hf === r.mode));\n    if (r.min_sp != null) document.getElementById(\"hfmin\").value = r.min_sp; if (r.max_sp != null) document.getElementById(\"hfmax\").value = r.max_sp; }).catch(() => {});\n  loadPumpModes();\n",
   "  api(\"api/heat-feedback\").then((r) => { document.querySelectorAll(\"#hfseg button\").forEach((b) => b.classList.toggle(\"on\", b.dataset.hf === r.mode));\n    if (r.min_sp != null) document.getElementById(\"hfmin\").value = r.min_sp; if (r.max_sp != null) document.getElementById(\"hfmax\").value = r.max_sp;\n    if (r.lead_min != null) document.getElementById(\"hfleaddn\").value = r.lead_min; if (r.lead_up_min != null) document.getElementById(\"hfleadup\").value = r.lead_up_min; }).catch(() => {});\n  loadPumpModes();\n"
  ],
  [
   "    catch (e) { toast(e.message); } };\n  document.querySelectorAll(\"#hfseg button\").forEach((b) => b.onclick = async () => {\n",
   "    catch (e) { toast(e.message); } };\n  document.getElementById(\"hfleadsave\").onclick = async () => {\n    try { await postJSON(\"api/heat-feedback\", { lead_min: document.getElementById(\"hfleaddn\").value, lead_up_min: document.getElementById(\"hfleadup\").value }); toast(\"Sparat - gäller från nästa beslut (inom 15 min)\"); }\n    catch (e) { toast(e.message); } };\n  document.querySelectorAll(\"#hfseg button\").forEach((b) => b.onclick = async () => {\n"
  ]
 ],
 "smartbox/i18n/en.json": [
  [
   " \"Börvärde lägst\": \"Lowest setpoint\",\n \"högst:\": \"highest:\",\n",
   " \"Börvärde lägst\": \"Lowest setpoint\",\n \"Ledtid: sänk\": \"Lead time: lower\",\n \"min före dyrt · höj\": \"min before expensive · raise\",\n \"min före billigt\": \"min before cheap\",\n \"Värmepumpen styr på gradminuter och svarar först 30 minuter till flera timmar efter ett börvärdesbyte. Med ledtid byts börvärdet före prisskiftet. Tomt eller 0 = av. Golvvakten gäller som vanligt.\": \"The heat pump is controlled by degree minutes and only responds 30 minutes to several hours after a setpoint change. With a lead time the setpoint changes before the price changes. Empty or 0 = off. The floor guard applies as usual.\",\n \"Ledtiden ska vara ett tal\": \"The lead time must be a number\",\n \"Ledtiden ska vara 0–240 minuter\": \"The lead time must be 0–240 minutes\",\n \"högst:\": \"highest:\",\n"
  ]
 ],
 "smartbox/i18n/cs.json": [
  [
   "  \"Börvärde lägst\": \"Nejnižší požadovaná teplota\",\n  \"högst:\": \"nejvyšší:\",\n",
   "  \"Börvärde lägst\": \"Nejnižší požadovaná teplota\",\n  \"Ledtid: sänk\": \"Předstih: snížit\",\n  \"min före dyrt · höj\": \"min před drahou elektřinou · zvýšit\",\n  \"min före billigt\": \"min před levnou elektřinou\",\n  \"Värmepumpen styr på gradminuter och svarar först 30 minuter till flera timmar efter ett börvärdesbyte. Med ledtid byts börvärdet före prisskiftet. Tomt eller 0 = av. Golvvakten gäller som vanligt.\": \"Tepelné čerpadlo se řídí podle stupňominut a na změnu požadované teploty reaguje až za 30 minut až několik hodin. S předstihem se požadovaná teplota změní před změnou ceny. Prázdné nebo 0 = vypnuto. Ochrana minimální teploty platí jako obvykle.\",\n  \"Ledtiden ska vara ett tal\": \"Předstih musí být číslo\",\n  \"Ledtiden ska vara 0–240 minuter\": \"Předstih musí být 0–240 minut\",\n  \"högst:\": \"nejvyšší:\",\n"
  ]
 ]
}

def target(rel):
    return os.path.join(SB, rel[len("smartbox/"):]) if rel.startswith("smartbox/") else os.path.join(WEB, rel[len("webdashboard/"):])

plan, skipped = {}, 0
for rel, reps in JOBS.items():
    p = target(rel)
    if undo:
        if os.path.exists(p + ".heat_lead.orig"):
            plan[p] = open(p + ".heat_lead.orig", encoding="utf-8").read()
        continue
    s = open(p, encoding="utf-8").read()
    if all(new in s for _, new in reps):
        print(rel, ": redan patchad")
        skipped += 1
        continue
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"{rel}: ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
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
if not dry:
    print("klart - starta om tillägget")
