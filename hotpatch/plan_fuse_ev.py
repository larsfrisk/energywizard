"""Lägger in 'batteriplan med huvudsäkring och elbil' (feat/plan-fuse-ev) i en körande EnergyWizard-installation.
Användning: python3 plan_fuse_ev.py <mapp med battery_plan.py> [--dry]
Idempotent, gör .orig-backup, kontrollerar alla ankare innan något skrivs."""
import os, shutil, sys

d = sys.argv[1]
dry = "--dry" in sys.argv
EDITS = {
    "battery_plan.py": [
        ("charge_efficiency=None, discharge_efficiency=None, standby_kw=0.01, balance_standby=False):",
         "charge_efficiency=None, discharge_efficiency=None, standby_kw=0.01, balance_standby=False,\n             grid_limit_kw=None):"),
        ("""                if not allow_export and b < 0:
                    b = max(b, -max(0.0, net))        # bara husets egen förbrukning, ingen försäljning
                if ev_on""",
         """                if not allow_export and b < 0:
                    b = max(b, -max(0.0, net))        # bara husets egen förbrukning, ingen försäljning
                if grid_limit_kw is not None and b > 0 and net + b > grid_limit_kw:
                    b = max(0.0, grid_limit_kw - net)     # säkringen ger bara plats för det som blir över
                if ev_on"""),
        ("""                  reversal_cost_sek=settings.get("reversal_cost_sek", 0.0))
    balance = settings.get("balance_request") or {}""",
         """                  reversal_cost_sek=settings.get("reversal_cost_sek", 0.0),
                  grid_limit_kw=settings.get("grid_limit_kw"))
    balance = settings.get("balance_request") or {}"""),
    ],
    "battery_control.py": [
        ("""    if s.get("ev_charging_grid"):
        return out("hold", "ev_grid", "Elbilen laddar från nätet - batteriet töms inte i bilen.")""",
         """    if s.get("ev_charging_grid"):
        # Planerad laddning får ta det som blir över av säkringen medan bilen laddar (out() kapar effekten mot
        # fuse_charge_cap_w); utan färsk säkringsdata, eller utan plats, gäller håll som förut.
        _room = s.get("fuse_charge_cap_w")
        if not (s.get("planned_action") == "charge" and _room is not None and _room >= FUSE_MIN_W):
            return out("hold", "ev_grid", "Elbilen laddar från nätet - batteriet töms inte i bilen.")"""),
    ],
    "main.py": [
        ("""dict(battery_learning.apply(battery_cfg, _battery["model"]), balance_request=_balance),""",
         """dict(battery_learning.apply(battery_cfg, _battery["model"]), balance_request=_balance,
                                                                                 grid_limit_kw=_plan_grid_limit_kw()),"""),
        ("""def _battery_fuse_cap_w(battery_w):""",
         '''def _plan_grid_limit_kw():
    """Huvudsäkringens tak i kW för batteriplanen (trefas, jämnt fördelad last): (säkring - marginal) x 230 V x 3.
    None om säkringen inte är känd - planen räknar då som förut."""
    try:
        amps = float(_fuse_cfg["fuse_a"]) - max(0.0, float(_fuse_cfg["margin_a"] or 0.0))
    except (TypeError, ValueError):
        return None
    return amps * 230.0 * 3 / 1000.0 if amps > 0 else None


def _battery_fuse_cap_w(battery_w):'''),
    ],
}
MARK = {"battery_plan.py": "grid_limit_kw", "battery_control.py": "fuse_charge_cap_w\")\n        if not (s.get(\"planned_action\")",
        "main.py": "_plan_grid_limit_kw"}
new = {}
for fn, edits in EDITS.items():
    path = os.path.join(d, fn)
    s = open(path, encoding="utf-8").read()
    if MARK[fn] in s:
        print(f"{fn}: redan patchad, hoppar över"); continue
    for old, rep in edits:
        if s.count(old) != 1:
            sys.exit(f"{fn}: hittar inte ankaret exakt en gång (din version avviker):\n{old[:90]!r}")
        s = s.replace(old, rep, 1)
    compile(s, fn, "exec")
    new[fn] = s
    print(f"{fn}: ok")
if dry:
    print("dry-run klar, inget skrivet"); sys.exit(0)
for fn, s in new.items():
    path = os.path.join(d, fn)
    if not os.path.exists(path + ".orig"):
        shutil.copy2(path, path + ".orig")
    open(path, "w", encoding="utf-8").write(s)
print("klart:", ", ".join(new) or "inget att göra")
