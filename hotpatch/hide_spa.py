"""Dölj Spabad i Årets förbrukning när huset saknar spa (mot 1.2.240)
Användning i behållaren:
   python3 hide_spa.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .hide_spa.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "webdashboard/app.py": [
  [
   "    import year_use\n    role, _ = AUTH.session(request)\n    history = _consumption_history()\n    with ENGINE.connect() as c:\n        out = year_use.load(c, year or None, history=history)\n    out.update(owner=(role == \"owner\"), csv_columns=year_use.CSV_COLUMNS, history_months=len(history))\n    return out\n\n\n@app.post(\"/api/consumption-year/history\")\nasync def api_consumption_year_history(request: Request):\n",
   "    import year_use\n    role, _ = AUTH.session(request)\n    history = _consumption_history()\n    with ENGINE.connect() as c:\n        out = year_use.load(c, year or None, history=history)\n    out.update(owner=(role == \"owner\"), csv_columns=year_use.CSV_COLUMNS, history_months=len(history),\n               has_spa=_house_parts()[1])             # None = okänt -> visa allt, False = inget spa i huset\n    return out\n\n\n@app.post(\"/api/consumption-year/history\")\nasync def api_consumption_year_history(request: Request):\n"
  ]
 ],
 "webdashboard/static/app.js": [
  [
   "    return fmt(kwh, 0, \" kWh\") + (cost && cost.cost_kr != null ? \" · \" + fmt(cost.cost_kr, 2, \" kr\") : \"\");\n  };\n  const parts = d.parts || {};\n  const costs = parts.costs || {};\n  const showHot = (d.months || []).some((m) => m.hot_water_kwh != null) || parts.hot_water_kwh != null;\n  const rows = (d.months || []).map((m) => {\n    const c = m.costs || {};\n    return `<tr>\n    <td>${_MONTHS[m.month - 1]}</td><td>${cell(m.used_kwh)}</td><td>${cell(m.bought_kwh)}</td>\n    <td>${partCell(m.ev_kwh, c.ev)}</td><td>${partCell(m.pump_kwh, c.pump)}</td>${showHot ? `<td>${partCell(m.hot_water_kwh, c.hot_water)}</td>` : \"\"}\n    <td>${partCell(m.spa_kwh, c.spa)}</td><td>${partCell(m.other_kwh, c.other)}</td><td>${m.source ? _YEAR_SOURCE[m.source] || \"\" : \"–\"}</td></tr>`;\n  }).join(\"\");\n  const partKeys = [\"ev_kwh\", \"pump_kwh\", \"spa_kwh\", \"other_kwh\"].concat(showHot ? [\"hot_water_kwh\"] : []);\n  const partSum = partKeys.reduce((s, k) => s + (parts[k] || 0), 0) || 1;\n  const winterMark = (m) => m.source === \"entered\" ? \" inskriven\" : m.source === \"mixed\" ? \" båda\" : \"\";\n  const winter = (d.winters || []).map((w) => `<div class=\"note\">${esc(w.label)}: ${w.months.map((m) => `${_MONTHS[m.month - 1]} ${cell(m.used_kwh)}${winterMark(m)}`).join(\" · \")}</div>`).join(\"\");\n  const written = d.history_months ? ` ${d.history_months} månader är inskrivna.` : \"\";\n  const form = d.owner ? `<details style=\"margin-top:12px\"><summary>Läs in månader från fakturorna</summary>\n",
   "    return fmt(kwh, 0, \" kWh\") + (cost && cost.cost_kr != null ? \" · \" + fmt(cost.cost_kr, 2, \" kr\") : \"\");\n  };\n  const parts = d.parts || {};\n  const costs = parts.costs || {};\n  const showHot = (d.months || []).some((m) => m.hot_water_kwh != null) || parts.hot_water_kwh != null;\n  // Inget spabad i huset: dölj raden och kolumnen, men visa dem om det ändå finns spabadsdata (inskriven eller uppmätt).\n  const showSpa = d.has_spa !== false || (parts.spa_kwh || 0) > 0 || (d.months || []).some((m) => (m.spa_kwh || 0) > 0);\n  const rows = (d.months || []).map((m) => {\n    const c = m.costs || {};\n    return `<tr>\n    <td>${_MONTHS[m.month - 1]}</td><td>${cell(m.used_kwh)}</td><td>${cell(m.bought_kwh)}</td>\n    <td>${partCell(m.ev_kwh, c.ev)}</td><td>${partCell(m.pump_kwh, c.pump)}</td>${showHot ? `<td>${partCell(m.hot_water_kwh, c.hot_water)}</td>` : \"\"}\n    ${showSpa ? `<td>${partCell(m.spa_kwh, c.spa)}</td>` : \"\"}<td>${partCell(m.other_kwh, c.other)}</td><td>${m.source ? _YEAR_SOURCE[m.source] || \"\" : \"–\"}</td></tr>`;\n  }).join(\"\");\n  const partKeys = [\"ev_kwh\", \"pump_kwh\", \"other_kwh\"].concat(showSpa ? [\"spa_kwh\"] : []).concat(showHot ? [\"hot_water_kwh\"] : []);\n  const partSum = partKeys.reduce((s, k) => s + (parts[k] || 0), 0) || 1;\n  const winterMark = (m) => m.source === \"entered\" ? \" inskriven\" : m.source === \"mixed\" ? \" båda\" : \"\";\n  const winter = (d.winters || []).map((w) => `<div class=\"note\">${esc(w.label)}: ${w.months.map((m) => `${_MONTHS[m.month - 1]} ${cell(m.used_kwh)}${winterMark(m)}`).join(\" · \")}</div>`).join(\"\");\n  const written = d.history_months ? ` ${d.history_months} månader är inskrivna.` : \"\";\n  const form = d.owner ? `<details style=\"margin-top:12px\"><summary>Läs in månader från fakturorna</summary>\n"
  ],
  [
   "    <div class=\"note\" style=\"margin-top:8px\">En månad utan uppgift är tom, inte noll. Uppmätt kommer från EnergyWizard. Inskriven kommer från fakturorna och går före mätningen i de fält som är ifyllda. Båda betyder att månaden har både mätning och inskrivna tal. Prognosen är en uppskattning: den jämför årets färdiga månader med samma månader tidigare år och visar lägsta och högsta. Köpt el och kostnad per del följer priset de minuterna EnergyWizard mätte. Saknas priset är kostnaden tom. Varmvatten med egen mätare tas ur övrigt.${written}</div>\n    <div style=\"margin-top:10px\">\n      ${barRow(\"🚗 Elbil\", (parts.ev_kwh || 0) / partSum * 100, partLabel(parts.ev_kwh, costs.ev))}\n      ${barRow(\"♨️ Värmepump\", (parts.pump_kwh || 0) / partSum * 100, partLabel(parts.pump_kwh, costs.pump))}\n      ${showHot ? barRow(\"🚿 Varmvatten\", (parts.hot_water_kwh || 0) / partSum * 100, partLabel(parts.hot_water_kwh, costs.hot_water)) : \"\"}\n      ${barRow(\"🛁 Spabad\", (parts.spa_kwh || 0) / partSum * 100, partLabel(parts.spa_kwh, costs.spa))}\n      ${barRow(\"❓ Övrigt\", (parts.other_kwh || 0) / partSum * 100, partLabel(parts.other_kwh, costs.other))}\n    </div>\n    <div style=\"overflow-x:auto\">\n    <table style=\"width:100%;margin-top:12px;font-size:.85rem;border-collapse:collapse\">\n      <thead><tr><th></th><th>Använt</th><th>Köpt</th><th>Elbil</th><th>Värmepump</th>${showHot ? \"<th>Varmvatten</th>\" : \"\"}<th>Spabad</th><th>Övrigt</th><th>Källa</th></tr></thead>\n      <tbody>${rows}</tbody></table>\n    </div>\n    ${form}\n    <h2 style=\"margin-top:14px\">Vinter, november till mars</h2>\n    ${winter || `<div class=\"note\">Ingen vinter är loggad än.</div>`}\n",
   "    <div class=\"note\" style=\"margin-top:8px\">En månad utan uppgift är tom, inte noll. Uppmätt kommer från EnergyWizard. Inskriven kommer från fakturorna och går före mätningen i de fält som är ifyllda. Båda betyder att månaden har både mätning och inskrivna tal. Prognosen är en uppskattning: den jämför årets färdiga månader med samma månader tidigare år och visar lägsta och högsta. Köpt el och kostnad per del följer priset de minuterna EnergyWizard mätte. Saknas priset är kostnaden tom. Varmvatten med egen mätare tas ur övrigt.${written}</div>\n    <div style=\"margin-top:10px\">\n      ${barRow(\"🚗 Elbil\", (parts.ev_kwh || 0) / partSum * 100, partLabel(parts.ev_kwh, costs.ev))}\n      ${barRow(\"♨️ Värmepump\", (parts.pump_kwh || 0) / partSum * 100, partLabel(parts.pump_kwh, costs.pump))}\n      ${showHot ? barRow(\"🚿 Varmvatten\", (parts.hot_water_kwh || 0) / partSum * 100, partLabel(parts.hot_water_kwh, costs.hot_water)) : \"\"}\n      ${showSpa ? barRow(\"🛁 Spabad\", (parts.spa_kwh || 0) / partSum * 100, partLabel(parts.spa_kwh, costs.spa)) : \"\"}\n      ${barRow(\"❓ Övrigt\", (parts.other_kwh || 0) / partSum * 100, partLabel(parts.other_kwh, costs.other))}\n    </div>\n    <div style=\"overflow-x:auto\">\n    <table style=\"width:100%;margin-top:12px;font-size:.85rem;border-collapse:collapse\">\n      <thead><tr><th></th><th>Använt</th><th>Köpt</th><th>Elbil</th><th>Värmepump</th>${showHot ? \"<th>Varmvatten</th>\" : \"\"}${showSpa ? \"<th>Spabad</th>\" : \"\"}<th>Övrigt</th><th>Källa</th></tr></thead>\n      <tbody>${rows}</tbody></table>\n    </div>\n    ${form}\n    <h2 style=\"margin-top:14px\">Vinter, november till mars</h2>\n    ${winter || `<div class=\"note\">Ingen vinter är loggad än.</div>`}\n"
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
    bak = p + ".hide_spa.orig"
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
    if not undo and not os.path.exists(p + ".hide_spa.orig"):
        open(p + ".hide_spa.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
