"""Batteriplan: rättad avrundning + bias 0,5 öre (1.2.222)
Användning i behållaren:
   python3 battery_plan_dp.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .bpd.orig-backup, avbryter utan ändring om något ankare inte stämmer.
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
   "# Marginal i planen: planera laddningen i en lägre takt än batteriet kan ta (säkringen, bilen och\n# batteriets egen avtrappning gör att fulla effekten sällan håller), och föredra tidigare timmar när\n# priserna är nästan lika. Planen blir då klar i god tid i stället för att räkna med att allt går perfekt.\n# Beställningen till batteriet påverkas inte: den är fortfarande full effekt.\nDEFAULT_CHARGE_MARGIN = 0.80          # planera med 80 % av laddeffekten\nDEFAULT_EARLY_BIAS = 0.02             # kr per kWh och timme som laddning från nätet skjuts framåt\n\n\ndef _clamped(value, default, lo, hi):\n    try:\n        v = float(value)\n",
   "# Marginal i planen: planera laddningen i en lägre takt än batteriet kan ta (säkringen, bilen och\n# batteriets egen avtrappning gör att fulla effekten sällan håller), och föredra tidigare timmar när\n# priserna är nästan lika. Planen blir då klar i god tid i stället för att räkna med att allt går perfekt.\n# Beställningen till batteriet påverkas inte: den är fortfarande full effekt.\nDEFAULT_CHARGE_MARGIN = 0.80          # planera med 80 % av laddeffekten\nDEFAULT_EARLY_BIAS = 0.005            # kr per kWh och timme som laddning från nätet skjuts framåt (0,5 öre)\n\n\ndef _clamped(value, default, lo, hi):\n    try:\n        v = float(value)\n"
  ],
  [
   "        hours_ahead = slot_index * DT_H\n        surplus_kw = max(0.0, -net)\n\n        def early(b):\n            return early_bias * hours_ahead * max(0.0, b - surplus_kw) * DT_H if early_bias else 0.0\n        cur = [[INF] * P for _ in range(n_states)]\n        ch = [[None] * P for _ in range(n_states)]\n        for i in range(n_states):\n            for prev in range(P):\n                mode_prev, phase = divmod(prev, Q)\n                if balancing and slot_index >= deadline and phase != done:\n                    continue\n                best, arg = INF, None\n                for k in range(A):\n                    t = (normal_trans if phase == done else trans)[i][k]\n                    if t is None:\n                        continue\n                    next_phase = phase\n",
   "        hours_ahead = slot_index * DT_H\n        surplus_kw = max(0.0, -net)\n\n        def early(b):\n            return early_bias * hours_ahead * max(0.0, b - surplus_kw) * DT_H if early_bias else 0.0\n        def drift(i, t, fidx):\n            \"\"\"Nivåstegen är grova (1 % = ca 0,35 kWh): en kvarts laddning avrundas till närmaste steg. Utan\n            rättelse blir avrundningen gratis energi (ladda 6,9 kW lagrar 1,6 kWh men räknas som 1,7) och en\n            liten urladdning (0,5 kW = 0,1 kWh) blir noll, så planen väljer kvartar efter vilken effekt som\n            råkar avrundas fördelaktigt, inte efter pris. Värdera i stället den verkliga energin genom linjär\n            interpolation av framtidskostnaden mellan de två närmaste stegen.\"\"\"\n            b = t[1]\n            exact = i * step + (b * DT_H * eff_c if b >= 0 else b * DT_H / eff_d)\n            frac = exact - t[0] * step\n            if abs(frac) < 1e-9:\n                return 0.0\n            j = t[0] + (1 if frac > 0 else -1)\n            if not 0 <= j < n_states:\n                return 0.0\n            here, there = future[t[0]][fidx], future[j][fidx]\n            if not (math.isfinite(here) and math.isfinite(there)):\n                return 0.0\n            return abs(frac) / step * (there - here)\n        cur = [[INF] * P for _ in range(n_states)]\n        ch = [[None] * P for _ in range(n_states)]\n        dr = [[0.0] * P for _ in range(n_states)]\n        for i in range(n_states):\n            for prev in range(P):\n                mode_prev, phase = divmod(prev, Q)\n                if balancing and slot_index >= deadline and phase != done:\n                    continue\n                best, arg, best_dr = INF, None, 0.0\n                for k in range(A):\n                    t = (normal_trans if phase == done else trans)[i][k]\n                    if t is None:\n                        continue\n                    next_phase = phase\n"
  ],
  [
   "                    if track_direction:\n                        direction = 1 if t[1] > 1e-9 else 2 if t[1] < -1e-9 else 0\n                        last_direction = mode_prev % 3\n                        reversal = bool(direction and last_direction and direction != last_direction)\n                        nxt_prev = k * 3 + (direction or last_direction)\n                        c = t[3] + early(t[1]) + future[t[0]][nxt_prev * Q + next_phase] + (switch_cost if k != mode_prev // 3 else 0.0) + (reversal_cost_sek if reversal else 0.0)\n                    else:\n                        c = t[3] + early(t[1]) + future[t[0]][k * Q + next_phase] + (switch_cost if k != mode_prev else 0.0)\n                    if c < best - 1e-12:\n                        best, arg = c, k\n                cur[i][prev], ch[i][prev] = best, arg\n        future = cur\n        choice.append((ch, trans, normal_trans))\n    choice.reverse()\n\n    rows, i, prev = [], idx(soc0_kwh), acts.index(\"auto\") * direction_states * Q\n    if balancing and not math.isfinite(future[i][prev]):\n        return {\"rows\": [], \"cost\": 0.0, \"baseline_cost\": 0.0, \"saving_kr\": 0.0, \"balance_feasible\": False}\n    last_direction = 0\n    total = wear_total = reversal_total = 0.0\n    for s, (ch, trans, normal_trans) in zip(slots, choice):\n        k = ch[i][prev]\n        phase = prev % Q\n        nxt, b, grid, c, wear = (normal_trans if phase == done else trans)[i][k]\n        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0\n        reversal = bool(direction and last_direction and direction != last_direction)\n        wear_total += wear\n",
   "                    if track_direction:\n                        direction = 1 if t[1] > 1e-9 else 2 if t[1] < -1e-9 else 0\n                        last_direction = mode_prev % 3\n                        reversal = bool(direction and last_direction and direction != last_direction)\n                        nxt_prev = k * 3 + (direction or last_direction)\n                        fidx = nxt_prev * Q + next_phase\n                        d_adj = drift(i, t, fidx)\n                        c = t[3] + early(t[1]) + future[t[0]][fidx] + d_adj + (switch_cost if k != mode_prev // 3 else 0.0) + (reversal_cost_sek if reversal else 0.0)\n                    else:\n                        fidx = k * Q + next_phase\n                        d_adj = drift(i, t, fidx)\n                        c = t[3] + early(t[1]) + future[t[0]][fidx] + d_adj + (switch_cost if k != mode_prev else 0.0)\n                    if c < best - 1e-12:\n                        best, arg, best_dr = c, k, d_adj\n                cur[i][prev], ch[i][prev], dr[i][prev] = best, arg, best_dr\n        future = cur\n        choice.append((ch, trans, normal_trans, dr))\n    choice.reverse()\n\n    rows, i, prev = [], idx(soc0_kwh), acts.index(\"auto\") * direction_states * Q\n    if balancing and not math.isfinite(future[i][prev]):\n        return {\"rows\": [], \"cost\": 0.0, \"baseline_cost\": 0.0, \"saving_kr\": 0.0, \"balance_feasible\": False}\n    last_direction = 0\n    total = wear_total = reversal_total = 0.0\n    drift_total = 0.0\n    for s, (ch, trans, normal_trans, dr) in zip(slots, choice):\n        k = ch[i][prev]\n        drift_total += dr[i][prev]\n        phase = prev % Q\n        nxt, b, grid, c, wear = (normal_trans if phase == done else trans)[i][k]\n        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0\n        reversal = bool(direction and last_direction and direction != last_direction)\n        wear_total += wear\n"
  ],
  [
   "    for row in base_rows:\n        b = row[\"battery_kw\"]\n        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0\n        base_reversals += int(bool(direction and last_direction and direction != last_direction))\n        last_direction = direction or last_direction\n    saving = (base_cost + base_reversals * reversal_cost_sek - end_base * terminal_value) - (total + reversal_total - end_plan * terminal_value)\n    return {\"rows\": rows, \"cost\": total, \"baseline_cost\": base_cost, \"saving_kr\": round(saving, 2),\n            \"wear_cost_sek\": wear_total, \"reversal_cost_sek\": reversal_total}\n\n\nREASON = {\n",
   "    for row in base_rows:\n        b = row[\"battery_kw\"]\n        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0\n        base_reversals += int(bool(direction and last_direction and direction != last_direction))\n        last_direction = direction or last_direction\n    saving = (base_cost + base_reversals * reversal_cost_sek - end_base * terminal_value) - (total + drift_total + reversal_total - end_plan * terminal_value)\n    return {\"rows\": rows, \"cost\": total, \"baseline_cost\": base_cost, \"saving_kr\": round(saving, 2),\n            \"wear_cost_sek\": wear_total, \"reversal_cost_sek\": reversal_total}\n\n\nREASON = {\n"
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
    bak = p + ".bpd.orig"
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
    if not undo and not os.path.exists(p + ".bpd.orig"):
        open(p + ".bpd.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
