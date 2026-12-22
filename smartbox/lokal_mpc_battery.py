"""lokal_mpc_battery.py - låter den lokala MPC:n styra husbatteriet, som ett val. Av från början. Lokal utgåva.

Det här är den enda vägen från MPC:n till styrningen, och den är smal: modulen lämnar en avsikt och en effekt till main.py,
som ersätter samma två värden ur dagens batteriplan (battery_plan.py). Allt därefter är oförändrat. battery_control.decide()
prövar säkring, effekttak, gammal mätdata, reservnivå, laddtak, minuspris och elbil FÖRE planen, oavsett vem som gjort den,
och main.py skickar kommandot. Modulen känner inte till några drivrutiner och skickar inga kommandon.

Planen för batteriet räknas för sig, inte ur skuggans plan. Skuggan har ett eget batteri, en egen innetemperatur och en egen
bil som glider ifrån husets. Här gäller batteriets verkliga laddnivå, husets vanliga förbrukning med värmepumpen inräknad och
bilarnas verkliga laddplan (ev_plan_slots), eftersom det är så pumpen och bilen faktiskt körs.

Utan en färsk plan svarar choose() None, och då gäller dagens batteriplan.
"""
import json
from datetime import datetime, timedelta

from sqlalchemy import text

import lokal_mpc as mpc

SETTING = "lokal_mpc_battery"          # bara ett uttryckligt True slår på styrningen
STATUS_OVERRIDE = "lokal_mpc_battery_status"
MAX_AGE = timedelta(minutes=25)        # en ny plan kommer varje kvart; uteblir en omgång tar dagens batteriplan över
Q = timedelta(minutes=15)
_plan = None                           # senaste planen, ersätts i ett steg av MPC:ns tråd
_steered = set()                       # kvartar då planen faktiskt gällde (för jämförelsen)
_published = None


def wanted():
    import ew_settings
    return ew_settings.load().get(SETTING) is True


def limits(cfg):
    """Gränserna planen bygger på. Ändras de gäller planen inte längre."""
    import ew_settings
    export = ew_settings.load().get("battery_allow_export", cfg.get("allow_export", True)) is not False
    return (float(cfg["discharge_floor_soc"]), float(cfg["normal_max_soc"]), export)


def ev_kw(conn, times):
    """Bilarnas planerade effekt (kW) per kvart ur EW:s laddplan. t_slot är lokal tid utan zon."""
    if conn.execute(text("SELECT to_regclass('ev_plan_slots')")).scalar() is None:
        return [0.0] * len(times)                      # inga bilar har planerats i huset
    rows = conn.execute(text("SELECT t_slot, SUM(kw) FROM ev_plan_slots GROUP BY t_slot")).fetchall()
    by = {t.replace(tzinfo=None): max(0.0, float(kw or 0)) for t, kw in rows}
    return [by.get(t.replace(tzinfo=None), 0.0) for t in times]


def peak_limits(peak, times):
    """Effekttariffens gräns (kW) per kvart, None där ingen gäller. Samma gräns som batteriplanen använder."""
    if not peak:
        return None
    import capacity_tariff
    today = peak.get("capacity_peak_limit_today_weighted_kw")
    later = peak.get("capacity_peak_limit_weighted_kw", today)
    out = []
    for t in times:
        v = capacity_tariff.slot_limit_kw(today if t.date() == times[0].date() else later, t.hour,
                                          peak.get("capacity_peak_night_weight", 1.0))
        out.append(v if v != float("inf") else None)
    return out


def make(now, times, prices, load_kw, solar_kw, ev, battery, cfg, *, grid_limit_kw=None, peak=None):
    """Räknar batteriets plan från dess verkliga laddnivå. times: kvartarnas början i lokal tid. prices: [(t, köp, sälj, känt, spot)].
    battery: lokal_mpc_run.battery_params() med 'cap_kwh'. Planeringsstilen gäller även här."""
    import battery_plan
    import ew_settings
    sun, use, _ = battery_plan.style_params(ew_settings.load().get("battery_plan_style") or cfg.get("plan_style"))
    solved = mpc.solve([p[1] for p in prices], [p[2] for p in prices], [l * use + e for l, e in zip(load_kw, ev)],
                       [s * sun for s in solar_kw], battery={**battery, "no_discharge": [e > 0.1 for e in ev]},
                       grid_limit_kw=grid_limit_kw, peak_limits_kw=peak, first_quarter=times[0].minute // 15)
    rows = []
    for t, p, r in zip(times, prices, solved):
        action = mpc.battery_intent(r)
        if action == "discharge" and not battery["allow_export"]:
            action = "auto"                            # självförbrukning täcker huset och säljer aldrig från batteriet
        rows.append({"t": t, "action": action, "battery_kw": r["battery_kw"], "grid_kw": r["grid_kw"],
                     "soc_pct": round(100.0 * r["soc_kwh"] / battery["cap_kwh"], 1), "spot": p[4], "known": p[3]})
    return {"made_at": now, "limits": limits(cfg), "rows": rows}


def keep(plan):
    global _plan
    _plan = plan


def choose(now, cfg, soc, balancing=False):
    """(åtgärd, varför). åtgärd: {'action_now', 'power_now_w'} när MPC:n styr, annars None och dagens batteriplan gäller."""
    if not wanted():
        return None, "off"
    if cfg.get("control") != "styr" or not cfg.get("plan"):
        return None, "not_control"
    if soc is None:
        return None, "no_soc"
    if balancing:
        return None, "balance"                         # balanseringen planeras bara av battery_plan.py
    p = _plan
    if not p or not timedelta(0) <= now - p["made_at"] <= MAX_AGE:
        return None, "no_plan"
    if p["limits"] != limits(cfg):
        return None, "limits"
    row = next((r for r in p["rows"] if r["t"] <= now < r["t"] + Q), None)
    if row is None:
        return None, "no_plan"
    power = abs(row["battery_kw"]) * 1000.0 if row["action"] in ("charge", "discharge") else None
    return {"action_now": row["action"], "power_now_w": power}, "mpc"


def replace(plan, chosen):
    """Dagens batteriplan med MPC:ns åtgärd och effekt. Det som bara gäller den gamla planens uträkning följer inte med."""
    if not chosen:
        return plan
    return {**(plan or {}), "saving_kr": None, "support_credit_kr_per_kwh": None, "live_charge_note": None,
            "balance_target_soc": None, "balance_hold_now": False, **chosen}


def mark(now):
    """Kvarten styrdes av MPC:n. Sparas i jämförelsen, som annars ser ut att mäta EW:s egen styrning."""
    _steered.add(int(now.timestamp()) // 900)
    for old in [k for k in _steered if k < int(now.timestamp()) // 900 - 8]:
        _steered.discard(old)


def steered(t):
    return int(t.timestamp()) // 900 in _steered


def publish(engine, day_plan_at):
    """Visar MPC:ns plan i tidslinjen och planen framåt i stället för dagens batteriplan. Styr inget: motorn läser aldrig tabellen.
    day_plan_at: när dagens batteriplan senast räknades, eftersom den då skrev över tabellen."""
    global _published
    p = _plan
    if not p or _published == (p["made_at"], day_plan_at):
        return False
    rows = [{"t": r["t"], "a": r["action"], "s": r["soc_pct"], "b": r["battery_kw"], "p": r["spot"], "g": r["grid_kw"]}
            for r in p["rows"] if r["known"]]
    if not rows:
        return False
    with engine.begin() as c:
        c.execute(text("DELETE FROM battery_plan_slots"))
        c.execute(text("INSERT INTO battery_plan_slots (t_slot, action, soc_pct, battery_kw, spot, grid_kw) "
                       "VALUES (:t, :a, :s, :b, :p, :g)"), rows)
    _published = (p["made_at"], day_plan_at)
    return True


def status(conn):
    """{'enabled', 'why'} till webben. why skrivs av motorn när den ändras."""
    why = None
    try:
        why = json.loads(conn.execute(text("SELECT mode FROM overrides WHERE device = :d"), {"d": STATUS_OVERRIDE}).scalar() or "null")
    except Exception:
        conn.rollback()
    return {"enabled": wanted(), "why": why if isinstance(why, str) else None}
