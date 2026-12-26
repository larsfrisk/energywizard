"""away_plan.py - bortaläget i planerna: vad huset drar när ingen är hemma. Lokal utgåva. Ingen styrning här.

Batteriplanen (battery_plan.py) och lokal MPC (lokal_mpc_run.py) räknar annars med husets vanliga förbrukning. Är Borta på byts
den mot två delar, fram till hemkomsten om den är satt:

    grundlast   = det huset drar utan pump och bil. Uppmätt under bortatiden när minst BASE_HOURS timmar finns, innan dess
                  den lugnaste fjärdedelen av husets vanliga timmar.
    värmepumpen = räknad med husmodellen: vila medan huset svalnar till AWAY_C, sedan så mycket att det håller, och
                  uppvärmning från den start som motorn räknat ut inför hemkomsten.

Tabellen away_periods minns när Borta varit på, så att bortadygn inte lärs in som husets vanliga förbrukning.
"""
from datetime import datetime, timedelta

from sqlalchemy import text

import lokal_mpc as mpc

AWAY_C = 15.0                          # börvärdet i bortaläge (gpm.py, prio 5.5)
COLD_ALERT_HOME_C = 18.0               # "Kallt inomhus!" när någon är hemma
COLD_ALERT_AWAY_MARGIN = 1.0           # så långt under AWAY_C innan det larmas i Borta: pumpen pendlar kring börvärdet
BASE_HOURS = 24                        # så många uppmätta bortatimmar innan de ersätter uppskattningen
SETTLE = timedelta(hours=3)            # de första timmarna räknas inte: disk, tvätt och packning
HEATUP = timedelta(hours=24)           # uppvärmningens längd när motorn inte räknat ut någon start
HEATUP_SHARE = 0.7                     # av pumpens högsta effekt under uppvärmningen
START_AT = "away_recovery_start"       # overrides: "hemkomst|start", skrivs av motorn
DDL = "CREATE TABLE IF NOT EXISTS away_periods (started_at TIMESTAMPTZ PRIMARY KEY, ended_at TIMESTAMPTZ)"
_tracked = None                        # det som senast sparades
_habits = {"at": None}


def cold_alert_floor(away_on):
    """Gränsen för notisen "Kallt inomhus!". I Borta ska huset svalna till AWAY_C, så då larmas det först under den."""
    return AWAY_C - COLD_ALERT_AWAY_MARGIN if away_on else COLD_ALERT_HOME_C


def status(now, cfg, away_on, recovering, overrides, shadow_on, indoor_c, outdoor_c):
    """Läget som planerna behöver, eller None när Borta är av. lowered: motorn sänker verkligen pumpens börvärde."""
    if not away_on:
        return None
    until, start = cfg.get("away_return_date"), None
    if until is not None:
        until = until.replace(tzinfo=now.tzinfo) if until.tzinfo is None else until.astimezone(now.tzinfo)
        if until <= now:
            until = None
    if until is not None:
        key, _, at = str((overrides or {}).get(START_AT) or "").partition("|")
        if key == str(int(until.timestamp())):
            try:
                start = datetime.fromisoformat(at).astimezone(now.tzinfo)
            except ValueError:
                pass
        start = start or until - HEATUP
        start = min(start, now) if recovering else max(start, now)
    manual = str((overrides or {}).get("pump_smart_mode") or "auto").lower() == "manual"
    return {"until": until, "heat_from": start, "lowered": not manual and not shadow_on, "warm_c": float(cfg.get("temp_cheap") or 21.0),
            "indoor_c": indoor_c, "outdoor_c": outdoor_c}


def load(conn, now):
    """Läget ur databasen, för vyerna som visar planen (klockan, planen i text, dygnsgrafen). None när Borta är av eller när
    motorn ändå inte sänker pumpen (manuellt pumpläge, skuggläge): då visas värmen efter elpriset som vanligt."""
    try:
        cfg = conn.execute(text("SELECT * FROM system_settings WHERE id = 1")).mappings().first()
        if not cfg or not cfg.get("away_mode_enabled"):
            return None
        overrides = {}
        if conn.execute(text("SELECT to_regclass('overrides')")).scalar() is not None:
            overrides = {r[0]: r[1] for r in conn.execute(text("SELECT device, mode FROM overrides"))}
        import away_return
        import shadow
        until = cfg.get("away_return_date")
        if until is not None and until.tzinfo is None:
            until = until.replace(tzinfo=now.tzinfo)
        recovering = until is not None and overrides.get(away_return.STARTED) == away_return.key(until)
        found = status(now, {**cfg, "away_return_date": until}, True, recovering, overrides, shadow.active(), None, None)
        return found if found["lowered"] else None
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Bortaläget kunde inte läsas till planvyerna ({type(e).__name__}: {e}).")
        return None


def heat_mode(st, t, mode):
    """Värmeläget vid t som vyerna ska visa. mode: läget efter elpriset, som gäller när Borta är av och efter hemkomsten."""
    if not st or (st["until"] is not None and t >= st["until"]):
        return mode
    return "AWAY" if st["heat_from"] is None or t < st["heat_from"] else "RETURN"


# ---------- när Borta varit på ----------

def track(engine, now, away_on):
    """Sparar när Borta slås på och av. Skriver bara när läget ändrats sedan sist."""
    global _tracked
    away_on = bool(away_on)
    if _tracked is away_on:
        return
    with engine.begin() as c:
        c.execute(text(DDL))
        if not away_on:
            c.execute(text("UPDATE away_periods SET ended_at = :n WHERE ended_at IS NULL"), {"n": now})
        elif c.execute(text("SELECT count(*) FROM away_periods WHERE ended_at IS NULL")).scalar() == 0:
            c.execute(text("INSERT INTO away_periods (started_at) VALUES (:n) ON CONFLICT (started_at) DO UPDATE SET ended_at = NULL"), {"n": now})
    _tracked = away_on


def periods(conn):
    """[(från, till eller None)]. Tomt innan Borta använts."""
    if conn.execute(text("SELECT to_regclass('away_periods')")).scalar() is None:
        return []
    return [tuple(r) for r in conn.execute(text("SELECT started_at, ended_at FROM away_periods ORDER BY started_at"))]


def overlaps(found, a, b):
    """Var Borta på någon gång mellan a och b?"""
    return any(start < b and (end is None or end > a) for start, end in found)


def days_away(found, now, back_days):
    """Dygn med Borta de senaste back_days dygnen."""
    first = now - timedelta(days=back_days)
    return sum(max(0.0, (min(end or now, now) - max(start, first)).total_seconds()) for start, end in found) / 86400.0


def home_sql(found, column="timestamp"):
    """Villkoret som lämnar bort bortatiden ur en fråga. Tomt när Borta aldrig använts: då är frågan som förut."""
    return (f" AND NOT EXISTS (SELECT 1 FROM away_periods ap WHERE {column} >= ap.started_at "
            f"AND {column} < COALESCE(ap.ended_at, 'infinity'))") if found else ""


# ---------- vad huset drar ----------

def _hours(conn, now):
    from lokal_mpc_run import _EV_SQL, _HEAT_SQL, _f
    rows = conn.execute(text(f"""
        SELECT date_trunc('hour', timestamp), avg(indoor_temp), avg(outdoor_temp), avg({_HEAT_SQL}) / 1000.0,
               avg(net_power + GREATEST(COALESCE(pv_power_w, 0), 0) - COALESCE(battery_power_w, 0)
                   - COALESCE(extra_battery_w, 0) + COALESCE(extra_pv_w, 0)) / 1000.0 - avg({_EV_SQL})
        FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1 ORDER BY 1"""),
        {"a": now - timedelta(days=45), "b": now.replace(minute=0, second=0, microsecond=0)})
    return [(r[0], *(_f(v) for v in r[1:])) for r in rows]


def learn(hours, found):
    """Ur timmarna [(tid, inne, ute, pump kW, last kW utan bil)]: grundlasten borta, pumpens effekt per grad och vanlig innetemperatur."""
    hour = timedelta(hours=1)
    settled = [(start + SETTLE, end) for start, end in found if end is None or end > start + SETTLE]
    other = lambda r: max(0.0, r[4] - (r[3] or 0.0))
    away = sorted(other(r) for r in hours if r[4] is not None and any(a <= r[0] and (b is None or r[0] + hour <= b) for a, b in settled))
    home = [r for r in hours if not overlaps(found, r[0], r[0] + hour)]
    calm = sorted(other(r) for r in home if r[4] is not None)
    if len(away) >= BASE_HOURS:
        base, measured = away[len(away) // 2], True
    else:
        base, measured = calm[len(calm) // 4] if len(calm) >= BASE_HOURS else None, False
    warm = [r for r in home if mpc._finite(r[1], r[2], r[3]) and r[1] - r[2] > 5.0]
    lift = sum(r[1] - r[2] for r in warm)
    return {"base_kw": base, "measured": measured, "kw_per_degree": sum(r[3] for r in warm) / lift if lift else 0.0,
            "usual_c": sum(r[1] for r in warm) / len(warm) if warm else 21.0}


def habits(conn, now):
    if not _habits["at"] or not timedelta(0) <= now - _habits["at"] < timedelta(hours=6):
        _habits.update(at=now, **learn(_hours(conn, now), periods(conn)))
        if _habits["base_kw"] is not None:
            print(f"✈️ Bortaläget i planerna: grundlasten är {_habits['base_kw']:.2f} kW "
                  f"({'uppmätt medan du varit borta' if _habits['measured'] else 'uppskattad ur husets lugnaste timmar'}).")
    return _habits


def electric_kw(q_kw, tout, curve, max_kw):
    """Eleffekten som ger värmen q_kw: COP-kurvan baklänges."""
    left, p, below = q_kw / mpc.cold_factor(tout), 0.0, 0.0
    for size, cop in zip(mpc.steps_kw(max_kw), curve):
        below = min(size, max(0.0, left) / cop)
        p, left = p + below, left - below * cop
    return min(max_kw, p)


def pump_kw(st, times, tout, pv, history, habit, model=None, max_kw=None):
    """Värmepumpens eleffekt per kvart medan Borta är på. history: värmen (kW) de senaste 6 h per kvart, äldst först."""
    warm, start = st["warm_c"], st["heat_from"]
    if not st["lowered"]:
        return [habit["kw_per_degree"] * max(0.0, habit["usual_c"] - o) for o in tout]
    if not (model and max_kw and st["indoor_c"] is not None):
        # Utan husmodell: samma effekt per grad som vanligt, och halva till under uppvärmningen.
        return [habit["kw_per_degree"] * (max(0.0, AWAY_C - o) if start is None or t < start else 1.5 * max(0.0, warm - o))
                for t, o in zip(times, tout)]
    need = max(mpc.LAGS_H) * mpc.STEPS_H
    q, temp, total, out = ([0.0] * need + list(history))[-need:], float(st["indoor_c"]), sum(model["g"]), []
    for t, o, sun in zip(times, tout, pv):
        hold = AWAY_C if start is None or t < start else warm
        if hold > AWAY_C and temp < warm - 0.1:
            p = HEATUP_SHARE * max_kw
        else:
            # Det som läcker ut vid börvärdet, minskat medan huset ännu är varmare än så.
            lost = mpc.loss_rate(model) * (hold - o) - model["s"] * sun - model["d"] + 0.2 * (hold - temp)
            p = electric_kw(max(0.0, lost) / total, o, model["curve"], max_kw)
        q.append(mpc.heat_kw(p, o, model["curve"]))
        temp = mpc.step_temp(model, temp, o, [q[-1 - lag * mpc.STEPS_H] for lag in mpc.LAGS_H], sun)
        out.append(p)
    return out


def forecast(conn, now, st, times, pv):
    """(grundlast, pump) i kW per kvart medan Borta är på, eller None när underlaget saknas. times: kvartar i följd."""
    import lokal_mpc_run as run
    habit = habits(conn, now)
    if habit["base_kw"] is None:
        return None
    tout = run.outdoor(conn, times[0], len(times), run._f(st["outdoor_c"])) or [0.0] * len(times)
    learned = run._learned
    model = learned.get("model") if (learned.get("model") or {}).get("ok") else None
    history = []
    if model:
        q0 = times[0]
        by = {int(r[0]): mpc.heat_kw(run._f(r[1]) or 0.0, run._f(r[2]), model["curve"]) for r in conn.execute(text(f"""
            SELECT floor(extract(epoch FROM timestamp) / 900), avg({run._HEAT_SQL}) / 1000.0, avg(outdoor_temp)
            FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1"""), {"a": q0 - timedelta(hours=max(mpc.LAGS_H)), "b": q0})}
        k0 = int(q0.timestamp()) // 900
        history = [by.get(k, 0.0) for k in range(k0 - run.LAG_Q, k0)]
    return [habit["base_kw"]] * len(times), pump_kw(st, times, tout, pv, history, habit, model, learned.get("max_kw"))


def until_home(st, times, away, normal):
    """Bortalistan fram till hemkomsten, den vanliga därefter."""
    return [n if st["until"] is not None and t >= st["until"] else a for t, a, n in zip(times, away, normal)]


def comfort(st, times, tmin, target):
    """Skuggplanens värmekrav: AWAY_C medan huset står tomt, en jämn höjning från uppvärmningens start, det vanliga från hemkomsten.
    Snittmålet gäller från hemkomsten, annars skulle den varma starten räknas av mot en kall hemkomst."""
    def share(t):
        if st["until"] is None or t < st["heat_from"]:
            return 0.0
        return 1.0 if t >= st["until"] else (t - st["heat_from"]) / (st["until"] - st["heat_from"])
    ramp = lambda warm: [AWAY_C + (max(warm, AWAY_C) - AWAY_C) * share(t) for t in times]
    home = next((i for i, t in enumerate(times) if share(t) >= 1.0), len(times) - 1)
    return {"tmin": ramp(tmin), "target": ramp(target)[-1], "target_from": home}
