"""Ledtid för värmen (feat/heat-lead): sänk börvärdet före dyrt, höj före billigt, med fält i webben.
Användning i behållaren:
   python3 heat_lead.py [--dry] [--undo] [--set /data/energywizard.json]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .heat_lead.orig-backup, avbryter utan ändring om något ankare inte stämmer. En tidigare version av patchen byts ut
(originalet återställs ur .heat_lead.orig och den nya läggs på). --set lägger in 60/60 om nycklarna saknas.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB, setp = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard"), opt("--set", None)

JOBS = {
 "smartbox/gpm.py": [
  [
   "\nclass GlobalPriorityManager:\n",
   "\nLEAD_MIN_SPAN_MIN = 60.0   # ledtiden gäller bara när den nya prisperioden är minst så här lång (blippar ska inte räknas)\n\n\ndef lead_change(prices, mode, dyn_limit, hysteresis, lead_down_min, lead_up_min):\n    \"\"\"Ledtid för värmen. prices = [(minuter från nu, planeringspris)] för kommande kvartar.\n    Följer samma regel som grundläget (billigt <= gräns - hysteres, dyrt >= gräns + hysteres, gråzonen behåller läget) och\n    letar upp nästa lägesbyte. Ger (\"ned\", minuter) om det blir dyrt inom lead_down_min, (\"upp\", minuter) om det blir billigt\n    inom lead_up_min, annars None. Bara om den nya perioden varar minst LEAD_MIN_SPAN_MIN (eller över prishorisonten).\"\"\"\n    if not prices or (lead_down_min <= 0 and lead_up_min <= 0) or mode not in (\"CHEAP\", \"EXPENSIVE\"):\n        return None\n    seq = sorted((float(m), float(p)) for m, p in prices)\n    cur, events = mode, []                # lägesbyten enligt grundläget: (minuter, nytt läge)\n    for m, p in seq:\n        nxt = \"CHEAP\" if p <= dyn_limit - hysteresis else \"EXPENSIVE\" if p >= dyn_limit + hysteresis else cur\n        if nxt != cur:\n            events.append((m, nxt))\n            cur = nxt\n    for i, (m, new) in enumerate(events):\n        if new == mode:\n            continue                      # tillbaka till det nuvarande läget: ingen ledtid för det\n        span = events[i + 1][0] - m if i + 1 < len(events) else None\n        if span is not None and span < LEAD_MIN_SPAN_MIN:\n            continue                      # kort blipp, inte ett riktigt skifte\n        if new == \"EXPENSIVE\" and lead_down_min > 0 and m <= lead_down_min:\n            return (\"ned\", max(m, 0.0))\n        if new == \"CHEAP\" and lead_up_min > 0 and m <= lead_up_min:\n            return (\"upp\", max(m, 0.0))\n        return None                       # första riktiga skiftet är för långt bort\n    return None\n\n\nclass GlobalPriorityManager:\n"
  ],
  [
   "                     and low2 >= fb_floor)\n            if low2 < fb_floor + 0.4 and glide:\n",
   "                     and low2 >= fb_floor)\n            # Ledtid: värmepumpen styr på gradminuter och kompressorn svarar först efter en halvtimme till flera timmar efter ett börvärdesbyte.\n            # Utan ledtid byter EW börvärde först när priset byter. heat_lead_minutes sänker börvärdet så många minuter FÖRE dyrt,\n            # heat_lead_up_minutes höjer det FÖRE billigt (rampen styr takten uppåt). Golvvakten gäller som vanligt. Av när 0/saknas.\n            # Följer grundlägets hysteres och räknar bara skiften som varar minst en timme (lead_change), så korta blippar ger ingen ledtid.\n            lead = None\n            try:\n                lead = lead_change(state.get('heat_lead_prices'), actions[\"pump_mode\"], dyn_limit, hysteresis,\n                                   float(state.get('heat_lead_minutes') or 0.0), float(state.get('heat_lead_up_minutes') or 0.0))\n            except (TypeError, ValueError):\n                lead = None\n            if low2 < fb_floor + 0.4 and glide:\n"
  ],
  [
   "                fb_sp, fb_why = fb_floor + 1.0, f\"Nära golvet, de två kallaste rummen {low2:.1f} °C\"\n            elif ml_w and ml_hz[0] is not None:\n",
   "                fb_sp, fb_why = fb_floor + 1.0, f\"Nära golvet, de två kallaste rummen {low2:.1f} °C\"\n            elif lead and lead[0] == \"ned\" and indoor_temp >= fb_floor + 0.5:\n                fb_sp, fb_why = fb_lo, f\"Ledtid: dyrt om {lead[1]:.0f} min, sänker i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne\"\n            elif lead and lead[0] == \"upp\" and indoor_temp < indoor_max - 0.5:\n                fb_sp, fb_why = fb_hi, f\"Ledtid: billigt om {lead[1]:.0f} min, höjer i förväg (kompressorn släpar), {indoor_temp:.1f} °C inne\"\n            elif ml_w and ml_hz[0] is not None:\n"
  ]
 ],
 "smartbox/main.py": [
  [
   "\ndef _heat_horizon(now, dyn_limit):\n",
   "\n_heat_lead_q = {\"q\": None, \"v\": None}\n\n\ndef _heat_lead_prices(now):\n    \"\"\"Kommande kvartspriser till ledtiden (gpm.py). Hämtas bara när en ledtid är satt, och en gång per kvart.\"\"\"\n    if not (float(_ew_settings.get(\"heat_lead_minutes\") or 0) > 0 or float(_ew_settings.get(\"heat_lead_up_minutes\") or 0) > 0):\n        return None\n    q = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)\n    if _heat_lead_q[\"q\"] != q:\n        _heat_lead_q.update(q=q, v=heat_ml.quarter_prices(now))\n    return _heat_lead_q[\"v\"]\n\n\ndef _heat_horizon(now, dyn_limit):\n"
  ],
  [
   "                'heat_feedback_min_sp': _ew_settings.get(\"heat_feedback_min_sp\"), 'heat_feedback_max_sp': _ew_settings.get(\"heat_feedback_max_sp\"),\n                'heat_ramp_minutes': _ew_settings.get(\"heat_ramp_minutes\"), 'heat_ramp_step': _ew_settings.get(\"heat_ramp_step\"), 'heat_ramp_step_cold': _ew_settings.get(\"heat_ramp_step_cold\"),\n",
   "                'heat_feedback_min_sp': _ew_settings.get(\"heat_feedback_min_sp\"), 'heat_feedback_max_sp': _ew_settings.get(\"heat_feedback_max_sp\"),\n                'heat_lead_prices': _heat_lead_prices(now), 'heat_lead_minutes': _ew_settings.get(\"heat_lead_minutes\"), 'heat_lead_up_minutes': _ew_settings.get(\"heat_lead_up_minutes\"),\n                'heat_ramp_minutes': _ew_settings.get(\"heat_ramp_minutes\"), 'heat_ramp_step': _ew_settings.get(\"heat_ramp_step\"), 'heat_ramp_step_cold': _ew_settings.get(\"heat_ramp_step_cold\"),\n"
  ]
 ],
 "smartbox/heat_ml.py": [
  [
   "\nclass Bias:\n",
   "\ndef quarter_prices(now, hours=12):\n    \"\"\"[(minuter från nu, planeringspris)] för kommande kvartar, för ledtiden i gpm.py. Tom lista om priserna saknas.\"\"\"\n    try:\n        import logger\n        import nordpool\n        with logger.get_db() as conn, conn.cursor() as cur:\n            cur.execute(\"SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start > %s AND time_start < %s ORDER BY time_start\",\n                        (now, now + timedelta(hours=hours)))\n            rows = [(t, float(p)) for t, p in cur.fetchall() if p is not None]\n        c = nordpool.cost_settings()\n        return [((t - now).total_seconds() / 60.0, nordpool.planning_buy_price(p, t, c)) for t, p in rows]\n    except Exception:\n        return []\n\n\nclass Bias:\n"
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

def read(p):
    return open(p, encoding="utf-8").read()

plan = {}
for rel, reps in JOBS.items():
    p = target(rel)
    bak = p + ".heat_lead.orig"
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
    if not undo and not os.path.exists(p + ".heat_lead.orig"):
        open(p + ".heat_lead.orig", "w", encoding="utf-8").write(read(p))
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
    print("klart - starta om appen (docker restart)")
