"""Lägger in 'laddeffekten provas upp stegvis' (feat/charge-probe) i en körande EnergyWizard-installation.

Användning (i behållaren):  python3 charge_probe.py <mapp med main.py, t.ex. /smartbox> [--dry | --undo]

  --dry   kontrollerar alla ankare och visar vad som skulle ändras, skriver inget
  --undo  återställer de ändrade filerna från .orig och tar bort charge_probe.py

Idempotent: redan patchade filer hoppas över. .orig-backup görs första gången. Alla ankare kontrolleras innan något
skrivs, så en installation som avviker lämnas orörd. Starta om tillägget efteråt."""
import os
import shutil
import sys

PROBE_SRC = r'''"""charge_probe.py - prova upp batteriets laddeffekt stegvis.

Planen och beställningen använder den inlärda laddeffekten (battery_learning.planning_kw), och den lär sig bara av
de kvartar batteriet faktiskt laddat. Har EnergyWizard själv beställt till exempel 3,2 kW länge blir 3,2 kW det enda
historiken visar, och effekten kan aldrig stiga: den lär sig av sin egen beställning.

Provningen bryter slingan. En gång per kvart, medan planen laddar och batteriet följer beställningen, höjs den effekt
planen räknar med ett steg (standard 1 kW) tills den når effekten i konfigurationen (max_charge_w, annars
max_power_w) eller något stoppar den:
  - säkringen: när laddningen kapas av säkringsskyddet (regeln fuse_cap) eller planen själv kapar effekten mot
    huvudsäkringen höjs inget mer. Själva skyddet i battery_control.decide() är oförändrat och gäller hela tiden.
  - batteriet följer inte: ligger den uppmätta effekten klart under beställningen sätts ett tak vid det batteriet
    visade, och nivån går ned dit.
  - batteriet är nära laddtaket: där avtar laddningen av sig själv, det är inget bevis på en gräns.
Ren logik utan I/O; testas i tests/test_charge_probe.py. Läget hålls i minnet: efter en omstart provar den uppåt
igen, och den inlärda effekten har då hunnit stiga av de snabbare kvartarna.
"""

QUARTER_S = 900
FOLLOW_RATIO = 0.85          # uppmätt effekt minst så här stor andel av beställningen = batteriet följer
STALL_RATIO = 0.70           # under den här andelen = batteriet orkar inte med beställningen
SETTLE_S = 240               # beställningen ska ha gällt så här länge innan vi bedömer den
SOC_MARGIN = 8.0             # procentenheter under laddtaket där laddningen börjar avta av sig själv
MIN_STEP_KW = 0.1
IDLE_RESET_QUARTERS = 48     # 12 timmar utan laddning: glöm nivå och tak, prova om från början nästa gång


class ChargeProbe:
    def __init__(self):
        self.level_kw = None       # effekten planen ska räkna med (och beställa) om den är högre än den inlärda
        self.ceiling_kw = None     # högsta effekt batteriet visat sig klara den här omgången
        self.note = None
        self._quarter = None
        self._idle = 0

    def level(self):
        return self.level_kw

    def reset(self):
        self.level_kw = self.ceiling_kw = self.note = None
        self._idle = 0

    def advance(self, ts, last, measured_w, soc, target_kw, step_kw=1.0, max_soc=100.0,
                since_s=None, available_charge_w=None):
        """Anropas när planen räknas om (en gång per kvart; flera anrop i samma kvart ändrar inget).
        last = senast skrivna beslut (intent, power_w, rule). measured_w = batteriets effekt nu (+ laddar).
        since_s = hur länge det beslutet gällt. Returnerar effekten (kW) planen ska räkna med, eller None."""
        try:
            step = float(step_kw or 0.0)
            target = float(target_kw or 0.0)
        except (TypeError, ValueError):
            step = target = 0.0
        if step < MIN_STEP_KW or target <= 0:
            self.reset()
            return None
        quarter = int(ts // QUARTER_S)
        if quarter == self._quarter:
            return self.level_kw
        self._quarter = quarter

        last = last or {}
        if last.get("intent") != "charge" or not last.get("power_w"):
            self._idle += 1
            if self._idle >= IDLE_RESET_QUARTERS:
                self.reset()
            return self.level_kw
        self._idle = 0

        if last.get("rule") != "plan":
            # Säkringstaket (fuse_cap), minuspris, "toppa nu" m.fl. styr effekten: provningen väntar.
            self.note = "säkringen sätter taket" if last.get("rule") == "fuse_cap" else None
            return self.level_kw
        self.note = None

        cmd_kw = float(last["power_w"]) / 1000.0
        if self.level_kw is not None and cmd_kw + 0.05 < self.level_kw:
            return self.level_kw         # planen kapar själv effekten (säkring/laddtak): inget att höja
        if measured_w is None or (since_s is not None and since_s < SETTLE_S):
            return self.level_kw
        if soc is not None and soc >= float(max_soc) - SOC_MARGIN:
            return self.level_kw
        measured_kw = float(measured_w) / 1000.0

        if measured_kw >= FOLLOW_RATIO * cmd_kw:
            ceiling = target
            if self.ceiling_kw is not None:
                ceiling = min(ceiling, self.ceiling_kw)
            if available_charge_w:
                ceiling = min(ceiling, float(available_charge_w) / 1000.0)
            nxt = min(cmd_kw + step, ceiling)
            if nxt >= cmd_kw + MIN_STEP_KW:
                self.level_kw = round(nxt, 2)
            return self.level_kw
        if measured_kw < STALL_RATIO * cmd_kw and self.level_kw is not None:
            self.ceiling_kw = max(round(measured_kw, 1), MIN_STEP_KW)
            self.level_kw = min(self.level_kw, self.ceiling_kw)
            self.note = f"batteriet klarar bara {self.ceiling_kw:.1f} kW"
        return self.level_kw
'''

args = [a for a in sys.argv[1:] if not a.startswith("--")]
if len(args) != 1:
    sys.exit(__doc__)
d = args[0]
dry, undo = "--dry" in sys.argv, "--undo" in sys.argv
FILES = ("battery_learning.py", "house_config.py", "main.py")

if undo:
    for fn in FILES:
        p = os.path.join(d, fn)
        if os.path.exists(p + ".charge_probe.orig"):
            shutil.copy2(p + ".charge_probe.orig", p)
            print(f"{fn}: återställd från .charge_probe.orig")
    p = os.path.join(d, "charge_probe.py")
    if os.path.exists(p):
        os.remove(p)
        print("charge_probe.py: borttagen")
    sys.exit(0)

IND = " " * 32          # try-blocket i kvartsplaneringen i main.py
EDITS = {
    "battery_learning.py": [
        ("""    kw = float(learned) if learned else nameplate
    return min(kw, cap) if cap else kw
""",
         """    kw = float(learned) if learned else nameplate
    probe = _positive_kw(settings, "charge_probe_w") if direction == "charge" else None
    if probe and probe > kw:          # charge_probe.py: effekten som provats upp stegvis och batteriet följt
        kw = probe
    return min(kw, cap) if cap else kw


def probe_target_kw(settings):
    \"\"\"Högsta laddeffekt provningen (charge_probe.py) får nå: max_charge_w, annars max_power_w.\"\"\"
    return _positive_kw(settings, "max_charge_w") or _positive_kw(settings, "max_power_w") or 5.0
"""),
    ],
    "house_config.py": [
        ("""            "min_change_minutes": f("min_change_minutes", 5.0),
""",
         """            "min_change_minutes": f("min_change_minutes", 5.0),
            # Stegvis provning uppåt av laddeffekten (charge_probe.py): steg per kvart i W, 0 = av.
            "charge_probe_step_w": f("charge_probe_step_w", 1000.0),
"""),
    ],
    "main.py": [
        ("import battery_follow\n", "import battery_follow\nimport charge_probe\n"),
        ("_battery_follow = battery_follow.FollowWatch()\n",
         "_battery_follow = battery_follow.FollowWatch()\n_battery_probe = charge_probe.ChargeProbe()\n"),
        (IND + """_battery["plan"] = battery_plan.plan_from_db(""",
         IND + """_probe_before = _battery_probe.level()
""" + IND + """_probe_kw = _battery_probe.advance(
""" + IND + """    now.timestamp(), _battery.get("last"), battery_state.get("power_w"),
""" + IND + """    battery_state.get("soc_pct"), battery_learning.probe_target_kw(battery_cfg),
""" + IND + """    step_kw=(battery_cfg.get("charge_probe_step_w") or 0.0) / 1000.0,
""" + IND + """    max_soc=battery_cfg["normal_max_soc"],
""" + IND + """    since_s=(now - _battery["at"]).total_seconds() if _battery.get("at") else None,
""" + IND + """    available_charge_w=battery_state.get("available_charge_w"))
""" + IND + """if _probe_kw != _probe_before:
""" + IND + """    print(f"🔋 Laddeffekt: provar {_probe_kw if _probe_kw is not None else '-'} kW "
""" + IND + """          f"(mål {battery_learning.probe_target_kw(battery_cfg):.1f} kW"
""" + IND + """          f"{', ' + _battery_probe.note if _battery_probe.note else ''}).")
""" + IND + """_battery["plan"] = battery_plan.plan_from_db("""),
        ("grid_limit_kw=_plan_grid_limit_kw()),",
         "grid_limit_kw=_plan_grid_limit_kw(),\n"
         + " " * 81 + "charge_probe_w=(_probe_kw * 1000.0 if _probe_kw else None)),"),
    ],
}
MARK = {"battery_learning.py": "def probe_target_kw", "house_config.py": "charge_probe_step_w", "main.py": "_battery_probe"}

new = {}
for fn, edits in EDITS.items():
    path = os.path.join(d, fn)
    if not os.path.exists(path):
        sys.exit(f"{fn}: finns inte i {d} - fel mapp?")
    s = open(path, encoding="utf-8").read()
    if MARK[fn] in s:
        print(f"{fn}: redan patchad, hoppar över")
        continue
    for old, rep in edits:
        n = s.count(old)
        if n != 1:
            sys.exit(f"{fn}: ankaret finns {n} gånger (ska vara 1) - din version avviker, inget ändrat:\n{old.strip()[:100]!r}")
        s = s.replace(old, rep, 1)
    compile(s, fn, "exec")
    new[fn] = s
    print(f"{fn}: ok")
compile(PROBE_SRC, "charge_probe.py", "exec")
target = os.path.join(d, "charge_probe.py")
write_probe = not (os.path.exists(target) and open(target, encoding="utf-8").read() == PROBE_SRC)
print("charge_probe.py:", "ny/uppdaterad" if write_probe else "redan på plats")
if dry:
    print("dry-run klar, inget skrivet")
    sys.exit(0)
for fn, s in new.items():
    path = os.path.join(d, fn)
    if not os.path.exists(path + ".charge_probe.orig"):
        shutil.copy2(path, path + ".charge_probe.orig")
    open(path, "w", encoding="utf-8").write(s)
if write_probe:
    open(target, "w", encoding="utf-8").write(PROBE_SRC)
print("klart:", ", ".join(list(new) + (["charge_probe.py"] if write_probe else [])) or "inget att göra", "- starta om tillägget")
