"""lokal_mpc_run.py - kör den gemensamma planeraren (lokal_mpc.py) varje kvart, i SKUGGLÄGE. Lokal utgåva.

Ingenting här styr något: inga kommandon till pump, batteri eller laddbox, och inga av motorns egna plantabeller skrivs.
Samma omgång räknar också en plan för enbart batteriet, från dess verkliga laddnivå, och lämnar den till lokal_mpc_battery.py.
Den används bara om ägaren slagit på det valet. Sist provar lokal_mpc_heat.py att räkna fram ett börvärde åt pumpen, också det bara i skuggan.

Så här jämförs den med dagens styrning. Varje kvart sparas vad planen hade gjort. När kvarten är slut mäts vad som
verkligen hände, och skuggans kostnad räknas ur samma mätning: verklig nettoeffekt + (skuggans pump, bil och batteri -
de verkliga). Skuggan har ett eget batteri, ett eget bilsaldo och en egen temperaturavvikelse som följer med till nästa kvart.
Prognosfel drabbar alltså skuggan på samma sätt som de hade drabbat en riktig styrning. Skillnader i batterinivå,
innetemperatur och laddad bil värderas i kronor, så att skuggan inte ser bättre ut genom att lämna huset kallare.
"""
import json
import math
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

import away_plan
import lokal_mpc as mpc
import lokal_mpc_battery
import lokal_mpc_heat
from local_sql import installation_timezone, local_sql

SETTING = "lokal_mpc_shadow"          # av/på i webben (standard på). Gäller bara uträkningen, den styr inget.
Q = timedelta(minutes=15)
HORIZON = 36 * 4
LAG_Q = max(mpc.LAGS_H) * 4
RESTART = timedelta(hours=1)          # efter ett längre avbrott börjar skuggan om från husets verkliga läge
LOG_DAYS = 3                          # så många avslutade dygn skrivs i loggen varje natt
_lock = threading.Lock()
_running = False
_last_quarter = None
_learned = {"at": None}

DDL = (
    """CREATE TABLE IF NOT EXISTS lokal_mpc_kvart (
        t TIMESTAMPTZ PRIMARY KEY, buy REAL, sell REAL, tin REAL, dt_shadow REAL, tout REAL,
        net_a REAL, net_s REAL, heat_a REAL, heat_s REAL, ev_a REAL, ev_s REAL, bat_a REAL, bat_s REAL,
        soc_a REAL, soc_s REAL, ev_debt REAL, cost_a REAL, cost_s REAL, wear_a REAL, wear_s REAL,
        value_diff REAL, followed BOOLEAN)""",
    """CREATE TABLE IF NOT EXISTS lokal_mpc_plan (
        id INTEGER PRIMARY KEY, made_at TIMESTAMPTZ, plan TEXT)""",
    "ALTER TABLE lokal_mpc_kvart ADD COLUMN IF NOT EXISTS steered BOOLEAN",      # MPC:n styrde husets batteri den kvarten
    "ALTER TABLE lokal_mpc_kvart ADD COLUMN IF NOT EXISTS away BOOLEAN",         # Borta var på: dygnet säger lite om vanlig drift
)

# Pumpens eleffekt till husvärme: varmvattenladdningen hör till övrig last, den kan inte flyttas av den här planen.
_HOT_SQL = "(pump_duty = 'hot_water' OR (pump_duty IS NULL AND hotwater_valve = 1))"
_HEAT_SQL = (f"CASE WHEN {_HOT_SQL} THEN 0 WHEN compressor_power_w IS NOT NULL THEN compressor_power_w "
             "WHEN compressor_running = 0 THEN 0 ELSE compressor_power_kw * 1000 END")
# Pumpens energilogg gäller den senaste timmen. Bara timmar då kompressorn värmt huset utan avbrott, även timmen före.
_CURVE_SQL = f"""
    SELECT used, made, tout, steady, lag(steady) OVER (ORDER BY h) AS before, h - lag(h) OVER (ORDER BY h) AS gap FROM (
        SELECT date_trunc('hour', timestamp) AS h, avg(outdoor_temp) AS tout,
               (array_agg(electric_used_kwh_1h ORDER BY timestamp DESC) FILTER (WHERE electric_used_kwh_1h IS NOT NULL))[1] AS used,
               (array_agg(heat_produced_kwh_1h ORDER BY timestamp DESC) FILTER (WHERE heat_produced_kwh_1h IS NOT NULL))[1] AS made,
               count(*) >= 4 AND min(compressor_running) = 1 AND NOT bool_or(COALESCE({_HOT_SQL}, FALSE)) AS steady
        FROM sensor_log WHERE timestamp >= :a GROUP BY 1) AS hours ORDER BY h"""
_EV_SQL = " + ".join(f"CASE WHEN {c} > 100 THEN {c} / 1000 ELSE GREATEST(COALESCE({c}, 0), 0) END"
                     for c in ("ev_power_kw", "ev_carport_power_kw"))


def quarter(now):
    return now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def enabled():
    import ew_settings
    return ew_settings.load().get(SETTING) is not False


def ev_demands(now, schedule, car_data):
    """Bilarnas behov (kWh till klar-tiden) ur samma underlag som EW:s laddplan. Läser bara."""
    import decisions
    import ev_power
    out = []
    for cid in car_data.get("car_ids") or []:
        sp = (car_data.get("car_specs") or {}).get(cid) or {}
        if not car_data.get(f"{cid}_plugged_in") or car_data.get(f"{cid}_grid_allowed", True) is False:
            continue
        battery_kwh = _f(sp.get("battery_kwh")) or decisions.DEFAULT_BATTERY_KWH
        goal = (car_data.get(f"{cid}_open_soc"), car_data.get(f"{cid}_open_until"))
        when, target, kwh, _panic = decisions.get_car_plan_details(
            now, cid, schedule, car_data.get(f"{cid}_soc"), battery_kwh, car_data.get(f"{cid}_ready_by"),
            car_data.get(f"{cid}_ready_soc"), floor_soc=car_data.get(f"{cid}_floor_soc"),
            open_goal=goal if goal[0] else None)
        phases = str(sp.get("phases", "auto"))
        phases = int(phases) if phases in ("1", "3") else ev_power.phase_count(car_data.get(f"{cid}_phases")) or 3
        amps = int(sp.get("max_a") or 16)
        per_amp = ev_power.kw_per_amp(sp.get("max_charge_kw"), amps, phases)
        done = bool(car_data.get(f"{cid}_completed"))
        out.append({"id": cid, "kwh": 0.0 if done or when is None else float(kwh),
                    "deadline": decisions.full_charge_deadline(now, when, target) if when else None,
                    "min_kw": 6 * per_amp, "max_kw": amps * per_amp})
    return out


def battery_params(cfg, soc_pct):
    """Batteriets gränser ur motorns inställningar (inlärda värden inräknade)."""
    import battery_learning
    import ew_settings
    cap, soc_pct = _f(cfg.get("capacity_kwh")), _f(soc_pct)
    if not cap or soc_pct is None:
        return None
    eff = _f(cfg.get("efficiency")) or 0.9
    c, d = _f(battery_learning.planning_kw(cfg, "charge")), _f(battery_learning.planning_kw(cfg, "discharge"))
    if not c or not d:
        return None
    st = ew_settings.load()
    wear = _f(st.get("battery_wear_ore_per_kwh"))
    wear = 2 * wear / 100 if wear is not None else _f(cfg.get("cycle_cost"))      # öre per genomströmmad kWh: in och ut
    return {"soc_kwh": soc_pct / 100 * cap, "min_kwh": float(cfg["discharge_floor_soc"]) / 100 * cap,
            "max_kwh": float(cfg["normal_max_soc"]) / 100 * cap, "charge_kw": c, "discharge_kw": d,
            "eff_c": _f(cfg.get("charge_efficiency")) or math.sqrt(eff), "eff_d": _f(cfg.get("discharge_efficiency")) or math.sqrt(eff),
            "wear": 0.30 if wear is None else wear,
            "allow_export": st.get("battery_allow_export", cfg.get("allow_export", True)) is not False}


# ---------- underlag ur databasen ----------

def learn(conn, now, tz):
    """Husmodell, övrig last per timme och pumpens högsta effekt. Räknas om en gång per dygn."""
    if _learned["at"] and now - _learned["at"] < timedelta(hours=24):
        return _learned
    conn.execute(text("SET LOCAL statement_timeout = '90s'"))
    rows = conn.execute(text(f"""
        SELECT date_trunc('hour', timestamp), avg(indoor_temp), avg(outdoor_temp), avg({_HEAT_SQL}) / 1000.0,
               avg(GREATEST(pv_power_w, 0)) / 1000.0, avg(net_power) / 1000.0, avg(COALESCE(battery_power_w, 0)) / 1000.0,
               avg({_EV_SQL}), avg(COALESCE(extra_battery_w, 0) - COALESCE(extra_pv_w, 0)) / 1000.0, avg(wind_speed)
        FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1 ORDER BY 1"""),
        {"a": now - timedelta(days=45), "b": now.replace(minute=0, second=0, microsecond=0)}).fetchall()
    # Husmodellen lär av alla timmar. Vanlig förbrukning och vanlig innetemperatur lärs bara av dem då någon bott i huset.
    away = away_plan.periods(conn)
    back = timedelta(days=away_plan.days_away(away, now, 45))
    house, loads, with_pump, heats, recent = [], {}, {}, [], []
    for r in rows:
        tin, tout, heat, pv, net, bat, ev, extra, wind = (_f(v) for v in r[1:])
        house.append((int(r[0].timestamp() // 3600), tin, tout, heat, pv or 0.0, wind))
        if heat is not None:
            heats.append(heat)
        if away_plan.overlaps(away, r[0], r[0] + timedelta(hours=1)):
            continue
        if tin is not None and r[0] >= now - timedelta(days=14) - back:
            recent.append(tin)
        if net is not None and r[0] >= now - timedelta(days=28) - back:
            lt = r[0].astimezone(tz)
            total = net + (pv or 0.0) - (bat or 0.0) - (ev or 0.0) - (extra or 0.0)
            key = (lt.weekday() >= 5, lt.hour)
            with_pump.setdefault(key, []).append(max(0.0, total))
            loads.setdefault(key, []).append(max(0.0, total - (heat or 0.0)))
    med = lambda v: sorted(v)[len(v) // 2]
    heats.sort()
    curve = None
    try:
        with conn.begin_nested():
            curve = mpc.fit_curve([tuple(_f(v) for v in r[:3]) for r in conn.execute(text(_CURVE_SQL), {"a": now - timedelta(days=120)})
                                   if r[3] and r[4] and r[5] == timedelta(hours=1)])
    except Exception as e:
        print(f"🧭 Lokal MPC: COP-kurvan kunde inte läras ({type(e).__name__}), den uppmätta från förra vintern gäller.")
    model = mpc.fit_house(house, curve["curve"] if curve else mpc.MEASURED_CURVE)
    model["curve"], model["curve_n"] = list(curve["curve"] if curve else mpc.MEASURED_CURVE), curve["n"] if curve else None
    _learned.update(at=now, model=model, load={k: med(v) for k, v in loads.items()},
                    load_with_pump={k: med(v) for k, v in with_pump.items()},
                    max_kw=max(1.0, heats[int(len(heats) * 0.98)]) if heats else None,
                    usual_temp=sum(recent) / len(recent) if len(recent) > 100 else None)
    print(f"🧭 Lokal MPC: husmodellen {'är lärd på ' + str(model['n']) + ' timmar, fel ' + str(model['error_c']) + ' °C på ' + str(model['window_h']) + ' h, vinden ' + ('räknas med' if model['wind'] else 'gör ingen mätbar skillnad än') if model.get('ok') else 'används inte: ' + model['why']}. Värme per extra kWh el: {' / '.join(str(v) for v in model['curve'])} ({'lärd på ' + str(curve['n']) + ' timmar, medelfel ' + str(curve['error_pct']) + ' %' if curve else 'uppmätt förra vintern'}).")
    return _learned


def prices(conn, q0, tz, support_rate=None):
    """[(t, köp, sälj, publicerat, spot)] per kvart, HORIZON framåt. Efter de publicerade priserna antas samma klockslag dygnet före."""
    import nordpool
    got = conn.execute(text("SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= :a AND time_start < :b"),
                       {"a": q0 - timedelta(hours=25), "b": q0 + Q * HORIZON}).fetchall()
    spot = {t.astimezone(timezone.utc): float(p) for t, p in got if p is not None}

    def find(t):
        return spot.get(t, spot.get(t.replace(minute=0)))
    out = []
    for i in range(HORIZON):
        t = (q0 + Q * i).astimezone(timezone.utc)
        p, known, back = find(t), True, t
        while p is None and back > (q0 - timedelta(hours=24)).astimezone(timezone.utc):
            back -= timedelta(hours=24)
            p, known = find(back), False
        if p is None:
            break
        lt = t.astimezone(tz)
        rate = support_rate(lt) if support_rate else 0.0
        out.append((t, nordpool.full_buy_cost(p, lt) - rate, nordpool.full_sell_income(p, lt), known, p))
    return out


def wind_ahead(conn, q0, n):
    """Prognosens vind (m/s) per kvart, eller None. Saknade timmar får närmast föregående värde."""
    rows = conn.execute(text("SELECT timestamp, wind_speed FROM weather_forecast WHERE timestamp >= :a AND timestamp <= :b "
                             "AND wind_speed IS NOT NULL ORDER BY timestamp"),
                        {"a": q0 - timedelta(hours=2), "b": q0 + Q * n}).fetchall()
    if not rows:
        return None
    out, k = [], 0
    for i in range(n):
        while k + 1 < len(rows) and rows[k + 1][0] <= q0 + Q * i:
            k += 1
        out.append(float(rows[k][1]))
    return out


def outdoor(conn, q0, n, now_c):
    """Väderprognosens utetemperatur per kvart. Skillnaden mot husets egen givare klingar av på 12 timmar."""
    rows = conn.execute(text("SELECT timestamp, temp FROM weather_forecast WHERE timestamp >= :a AND timestamp <= :b "
                             "AND temp IS NOT NULL ORDER BY timestamp"),
                        {"a": q0 - timedelta(hours=2), "b": q0 + Q * n + timedelta(hours=2)}).fetchall()
    pts = [(r[0].timestamp(), float(r[1])) for r in rows]
    if not pts:
        return [now_c] * n if now_c is not None else None

    def at(ts):
        for (a, x), (b, y) in zip(pts, pts[1:]):
            if a <= ts <= b:
                return x + (y - x) * (ts - a) / (b - a) if b > a else x
        return pts[0][1] if ts < pts[0][0] else pts[-1][1]
    base = [at((q0 + Q * i).timestamp()) for i in range(n)]
    off = now_c - base[0] if now_c is not None else 0.0
    return [v + off * max(0.0, 1 - i / 48) for i, v in enumerate(base)]


def solar(q0, n, tz, has_solar):
    """Solprognosen i kW, samma källor som batteriplanen."""
    if not has_solar:
        return [0.0] * n
    import ha_solar_forecast
    import solar_snow
    import weather
    try:
        if solar_snow.covered():
            return [0.0] * n
    except Exception:
        pass
    out, cache = [], {}
    for i in range(n):
        t = (q0 + Q * i).astimezone(tz)
        w = ha_solar_forecast.power_at(t)
        if w is None:
            h = t.replace(minute=0)
            if h not in cache:
                try:
                    cache[h] = weather.get_smart_solar_w(weather.get_weather_at(h)[0], h, use_external=False) or 0.0
                except Exception:
                    cache[h] = 0.0
            w = cache[h]
        out.append(max(0.0, float(w)) / 1000.0)
    return out


def measured(conn, a, b):
    r = conn.execute(text(f"""
        SELECT count(net_power), avg(net_power) / 1000.0, avg(battery_power_w) / 1000.0, avg({_HEAT_SQL}) / 1000.0, avg({_EV_SQL}),
               avg(indoor_temp), avg(outdoor_temp),
               (array_agg(battery_soc ORDER BY timestamp DESC) FILTER (WHERE battery_soc BETWEEN 0 AND 100))[1]
        FROM sensor_log WHERE timestamp >= :a AND timestamp < :b"""), {"a": a, "b": b}).one()
    keys = ("net", "bat", "heat", "ev", "tin", "tout", "soc")
    return {"n": r[0], **{k: _f(v) for k, v in zip(keys, r[1:])}}


# ---------- skuggräkningen ----------

def settle(prev_rows, plan, real, battery, model, buy, sell, mid):
    """Räknar ut en avslutad kvart. prev_rows: tidigare rader (dict), äldst först. plan: vad skuggan bestämt för kvarten,
    eller None (då antas skuggan ha gjort precis som huset). Returnerar raden."""
    last = prev_rows[-1] if prev_rows else {}
    heat_a, ev_a = real["heat"] or 0.0, real["ev"] or 0.0
    bat_a = real["bat"] or 0.0
    dev, debt = last.get("dt_shadow") or 0.0, last.get("ev_debt") or 0.0
    heat_s = plan["heat_kw"] if plan and model and real["heat"] is not None else heat_a
    ev_s = sum(plan["ev_kw"].values()) if plan else ev_a
    before = real["net"] - bat_a + (heat_s - heat_a) + (ev_s - ev_a)
    cap = battery["cap_kwh"] if battery else None
    soc_a = real["soc"] / 100 * cap if cap and real["soc"] is not None else None
    soc_s, bat_s = None, bat_a
    if battery and soc_a is not None:
        soc_s = last.get("soc_s")
        if soc_s is None:
            soc_s = soc_a
        elif plan:
            bat_s, soc_s = mpc.move_battery(battery, plan["intent"], soc_s, before, plan["battery_kw"])
        else:
            soc_s = min(max(battery["min_kwh"], soc_s + (soc_a - (last.get("soc_a") if last.get("soc_a") is not None else soc_a))),
                        battery["max_kwh"])
    net_s = before + bat_s
    debt += (ev_a - ev_s) * mpc.DT
    if model:
        def lagged(name, now_value):
            made = lambda p, tout: mpc.heat_kw(p or 0.0, tout, model["curve"])
            return [made(now_value, real["tout"])] + [
                made(prev_rows[-lag * 4].get(name), prev_rows[-lag * 4].get("tout")) if len(prev_rows) >= lag * 4 else None
                for lag in mpc.LAGS_H[1:]]
        push = 0.0
        for g, s, a in zip(model["g"], lagged("heat_s", heat_s), lagged("heat_a", heat_a)):
            if s is not None and a is not None:
                push += g * (s - a)
        dev += mpc.DT * (push - model["b"] * dev)
    wear = battery["wear"] if battery else 0.0
    # Vad skuggans läge är värt mer (+) eller mindre (-) än husets: batteri, värme i huset och bilens laddning.
    diff = -debt * mid
    if soc_s is not None and soc_a is not None:
        diff += (soc_s - soc_a) * battery["eff_d"] * mid
    if model:
        diff += dev * mpc.kwh_per_degree(model) * mid
    return {"buy": buy, "sell": sell, "tin": real["tin"], "dt_shadow": dev, "tout": real["tout"], "net_a": real["net"], "net_s": net_s,
            "heat_a": heat_a, "heat_s": heat_s, "ev_a": ev_a, "ev_s": ev_s, "bat_a": bat_a, "bat_s": bat_s, "soc_a": soc_a,
            "soc_s": soc_s, "ev_debt": debt, "cost_a": mpc.money(real["net"], buy, sell), "cost_s": mpc.money(net_s, buy, sell),
            "wear_a": max(0.0, -bat_a) * mpc.DT * wear, "wear_s": max(0.0, -bat_s) * mpc.DT * wear, "value_diff": diff,
            "followed": plan is not None}


def summarize(rows):
    """Jämförelsen för en period. rows: rader (dict) i tidsordning. start_diff på första raden är utgångsläget.
    En rad med restart börjar om från noll: det skuggan låg efter eller före när avbrottet kom räknas fortfarande med."""
    if not rows:
        return None
    state, before = 0.0, rows[0].get("start_diff") or 0.0
    for r in rows:
        state += r["value_diff"] - (0.0 if r.get("restart") else before)
        before = r["value_diff"]
    a = sum(r["cost_a"] + r["wear_a"] for r in rows)
    s = sum(r["cost_s"] + r["wear_s"] for r in rows)
    temps = [(r["tin"], r["tin"] + r["dt_shadow"]) for r in rows if r["tin"] is not None]
    mean = lambda v: round(sum(v) / len(v), 2) if v else None
    starts = lambda k: sum(1 for x, y in zip(rows, rows[1:]) if x[k] <= 0.05 < y[k])
    return {"quarters": len(rows), "followed": sum(1 for r in rows if r["followed"]), "cost_a": round(a, 2), "cost_s": round(s, 2),
            "state": round(state, 2), "saving": round(a - s + state, 2),
            "temp_a": mean([t[0] for t in temps]), "temp_s": mean([t[1] for t in temps]),
            "temp_s_min": round(min(t[1] for t in temps), 1) if temps else None,
            "dt_min": round(min(r["dt_shadow"] for r in rows), 2), "starts_a": starts("heat_a"), "starts_s": starts("heat_s"),
            "restarts": sum(1 for r in rows if r.get("restart")), "away": sum(1 for r in rows if r.get("away")),
            "heat_a": round(sum(r["heat_a"] for r in rows) * mpc.DT, 1), "heat_s": round(sum(r["heat_s"] for r in rows) * mpc.DT, 1)}


def _history(conn, a, b):
    return [dict(r) for r in conn.execute(text("SELECT * FROM lokal_mpc_kvart WHERE t >= :a AND t < :b ORDER BY t"),
                                          {"a": a, "b": b}).mappings()]


def compare(conn, now, tz):
    """Jämförelsen dag för dag, äldst först, och för hela perioden (högst 30 dygn)."""
    rows = _history(conn, now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30), now)
    days, last = {}, None
    for r in rows:
        r["start_diff"] = last["value_diff"] if last else 0.0
        r["restart"] = bool(last) and r["t"] - last["t"] > RESTART
        days.setdefault(r["t"].astimezone(tz).date().isoformat(), []).append(r)
        last = r
    return [{"day": d, **summarize(v)} for d, v in sorted(days.items())], summarize(rows)


def model_check(conn, model, a, b):
    """Husmodellen mot verkligheten: innetemperaturen FIT_WINDOW_H timmar fram, räknad med den värme pumpen verkligen gav.
    Returnerar (antal fönster, medelavvikelse, medelfel) i °C, där plus betyder att modellen gissar för varmt, eller None."""
    H, back = mpc.FIT_WINDOW_H, max(mpc.LAGS_H)
    by = {int(r[0].timestamp() // 3600): [_f(v) for v in r[1:]] for r in conn.execute(text(f"""
        SELECT date_trunc('hour', timestamp), avg(indoor_temp), avg(outdoor_temp), avg({_HEAT_SQL}) / 1000.0,
               avg(GREATEST(pv_power_w, 0)) / 1000.0, avg(wind_speed)
        FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1"""), {"a": a - timedelta(hours=back), "b": b})}
    err = []
    for i in sorted(by):
        need = [by.get(k) for k in range(i - back, i + H + 1)]
        if any(r is None or None in r[:3] for r in need):
            continue
        made = [mpc.heat_kw(r[2], r[1], model["curve"]) for r in need]
        t = need[back][0]
        for k in range(back, back + H):
            _, tout, _, pv, wind = need[k]
            t = mpc.step_temp(model, t, tout, [made[k - lag] for lag in mpc.LAGS_H], pv or 0.0, dt=1.0, wind=wind)
        err.append(t - need[-1][0])
    if not err:
        return None
    return len(err), round(sum(err) / len(err), 2), round(math.sqrt(sum(e * e for e in err) / len(err)), 2)


def log_days(conn, now, tz, model):
    """Skriver de senaste avslutade dygnens jämförelse i loggen, så att provkörningen kan följas även utan webben."""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days, total = compare(conn, today, tz)
    line = lambda name, s: (
        f"🧭 Lokal MPC, {name}: EW {s['cost_a']:.2f}, MPC {s['cost_s']:.2f}, lagrad energi {s['state']:+.2f}, skillnad {s['saving']:+.2f} kr. "
        f"Inne {s['temp_a']} / {s['temp_s']} °C, som kallast {s['dt_min']:+.2f} °C mot EW. Pumpstarter {s['starts_a']} / {s['starts_s']}, "
        f"värme-el {s['heat_a']} / {s['heat_s']} kWh. {s['quarters']} kvartar, {s['followed']} med plan, {s['restarts']} omstarter, {s['away']} med Borta på.")
    for d in days[-LOG_DAYS:]:
        print(line(d["day"], d))
    if total:
        print(line(f"totalt {len(days)} dygn", total))
    seen = model_check(conn, model, today - timedelta(days=1), today) if model else None
    if seen:
        print(f"🧭 Lokal MPC: husmodellen mot uppmätt innetemperatur i går, {mpc.FIT_WINDOW_H} h fram: i snitt {seen[1]:+.2f} °C, "
              f"fel {seen[2]:.2f} °C, {seen[0]} prov.")


def _load_plan(conn):
    r = conn.execute(text("SELECT made_at, plan FROM lokal_mpc_plan WHERE id = 1")).fetchone()
    return json.loads(r[1]) if r else None


def _load(profile, curve, tz):
    fallback = sum(profile.values()) / len(profile) if profile else 1.0
    times = [p[0].astimezone(tz) for p in curve]
    return [profile.get((t.weekday() >= 5, t.hour), fallback) for t in times]


def _away_load(conn, now, away, times, pv):
    """(grundlast, pump) medan Borta är på, eller None när den vanliga förbrukningen gäller."""
    if not away:
        return None
    try:
        with conn.begin_nested():
            return away_plan.forecast(conn, now, away, times, pv)
    except Exception as e:
        print(f"⚠️ Lokal MPC: förbrukningen i bortaläget kunde inte räknas ({type(e).__name__}: {e}). Den vanliga gäller.")
        return None


def _plan_battery(conn, now, tz, curve, load, pv, battery, ctx):
    """Planen för det verkliga batteriet. Misslyckas den lämnas ingen ny plan, och skuggan räknar vidare."""
    try:
        times = [p[0].astimezone(tz) for p in curve]
        with conn.begin_nested():
            ev = lokal_mpc_battery.ev_kw(conn, times)
        lokal_mpc_battery.keep(lokal_mpc_battery.make(
            now, times, curve, load, pv, ev, battery, ctx["battery_cfg"],
            grid_limit_kw=ctx.get("grid_limit_kw"), peak=lokal_mpc_battery.peak_limits(ctx.get("peak"), times)))
    except Exception as e:
        print(f"⚠️ Lokal MPC: ingen ny plan för batteriet ({type(e).__name__}: {e}). Dagens batteriplan gäller när den förra är gammal.")


def run(engine, now, ctx):
    """En omgång: avsluta förra kvarten, räkna en ny plan ur skuggans läge och spara den."""
    from time import monotonic
    import timeline
    began = monotonic()
    tz = installation_timezone()
    now = now.astimezone(tz)
    q0 = quarter(now)
    with engine.begin() as c:
        for ddl in DDL:
            c.execute(text(ddl))
    with engine.connect() as c:
        learned = learn(c, now, tz)
        c.rollback()
        model = learned["model"] if learned["model"].get("ok") else None
        support = lambda lt: timeline._support_rate(c, now) if (lt.year, lt.month) == (now.year, now.month) else 0.0
        curve = prices(c, q0, tz, support)
        if len(curve) < 16:
            raise RuntimeError("elpriserna framåt saknas")
        mid = sorted(p[1] for p in curve)[len(curve) // 2]
        battery = battery_params(ctx["battery_cfg"], ctx.get("soc_pct")) if ctx.get("battery_cfg") else None
        if battery:
            battery["cap_kwh"] = float(ctx["battery_cfg"]["capacity_kwh"])
        old, done = _load_plan(c), _history(c, q0 - Q * (LAG_Q + 1), q0)
        prev = q0 - Q
        if not done or done[-1]["t"] < prev:
            real = measured(c, prev, q0)
            if real["n"] >= 5 and real["net"] is not None and not (battery and real["bat"] is None):
                mine = old["rows"][0] if old and datetime.fromisoformat(old["rows"][0]["t"]) == prev else None
                past = prices(c, prev, tz, support)[0]
                new_day = bool(done) and done[-1]["t"].astimezone(tz).date() < prev.date()
                if done and prev - done[-1]["t"] > RESTART:
                    done = []                          # långt avbrott: skuggan börjar om från husets verkliga läge
                row = settle(done, mine, real, battery, model, past[1], past[2], mid)
                row["steered"] = lokal_mpc_battery.steered(prev)
                row["away"] = away_plan.overlaps(away_plan.periods(c), prev, q0)
                with engine.begin() as w:
                    w.execute(text(f"INSERT INTO lokal_mpc_kvart (t, {', '.join(row)}) VALUES (:t, {', '.join(':' + k for k in row)}) "
                                   "ON CONFLICT (t) DO NOTHING"), {"t": prev, **row})
                    w.execute(text("DELETE FROM lokal_mpc_kvart WHERE t < :a"), {"a": q0 - timedelta(days=400)})
                done.append({"t": prev, **row})
                if new_day or len(done) == 1:
                    try:
                        log_days(c, now, tz, model)
                    except Exception as e:             # bara en utskrift, planen räknas ändå
                        c.rollback()
                        print(f"⚠️ Lokal MPC: dygnets jämförelse kunde inte skrivas ({type(e).__name__}: {e})")
        latest = done[-1] if done else {}
        n = len(curve)
        pv = solar(q0, n, tz, ctx.get("has_solar", True))
        times = [p[0].astimezone(tz) for p in curve]
        away = ctx.get("away")
        empty = _away_load(c, now, away, times, pv)
        load_all = _load(learned["load_with_pump"], curve, tz)
        if empty:
            load_all = away_plan.until_home(away, times, [b + p for b, p in zip(*empty)], load_all)
        if battery:
            _plan_battery(c, now, tz, curve, load_all, pv, dict(battery), ctx)
        out_c = outdoor(c, q0, n, _f(ctx.get("outdoor_c")))
        tin = _f(ctx.get("indoor_c"))
        heat = None
        if model and tin is not None and out_c and learned["usual_temp"] and learned["max_kw"]:
            floor, top = _f(ctx.get("indoor_min")) or 19.0, _f(ctx.get("indoor_max")) or 22.5
            target = min(max(learned["usual_temp"], floor + 0.3), top - 0.3)      # samma snittemperatur som huset brukar ha
            heat = {"model": model, "t0": tin + (latest.get("dt_shadow") or 0.0), "tout": out_c, "max_kw": learned["max_kw"],
                    "wind": wind_ahead(c, q0, n) if model.get("wind") else None,
                    "history": [mpc.heat_kw(r["heat_s"] or 0.0, r["tout"], model["curve"]) for r in done[-LAG_Q:]],
                    "tmin": max(floor, target - 1.0), "tmax": min(top, target + 1.2), "target": target}
            comfort = {k: round(heat[k], 1) for k in ("tmin", "tmax", "target")}
            if away and away["lowered"]:
                heat.update(away_plan.comfort(away, times, heat["tmin"], target))
            if len(done) < LAG_Q:                      # skuggan är ny: pumpens verkliga körning före starten
                for k in range(LAG_Q - len(done)):
                    r = measured(c, q0 - Q * (len(done) + k + 1), q0 - Q * (len(done) + k))
                    heat["history"].insert(0, mpc.heat_kw(r["heat"] or 0.0, r["tout"], model["curve"]))
        if battery and latest.get("soc_s") is not None:
            battery["soc_kwh"] = latest["soc_s"]
        load = _load(learned["load"], curve, tz) if heat else load_all
        if heat and empty:
            load = away_plan.until_home(away, times, empty[0], load)
        evs, debt = [], latest.get("ev_debt") or 0.0
        for e in ctx.get("evs") or []:
            when = e["deadline"] or (datetime.fromisoformat(old["ev_deadline"]) if old and old.get("ev_deadline") else None)
            if when is None or when <= now:
                continue
            kwh = max(0.0, e["kwh"] + debt)
            debt = 0.0
            evs.append({**e, "kwh": kwh, "deadline": max(1, int((when.astimezone(tz) - q0) / Q)), "when": when.isoformat()})
        c.rollback()
    rows = mpc.solve([p[1] for p in curve], [p[2] for p in curve], load, pv, heat=heat, battery=battery, evs=evs,
                     grid_limit_kw=ctx.get("grid_limit_kw"), first_quarter=q0.minute // 15)
    for i, r in enumerate(rows):
        r.update(t=curve[i][0].isoformat(), buy=round(curve[i][1], 3), sell=round(curve[i][2], 3), known=curve[i][3],
                 tout=round(out_c[i], 1) if out_c else None, intent=mpc.battery_intent(r),
                 soc_pct=round(r["soc_kwh"] / battery["cap_kwh"] * 100, 1) if battery else None)
    plan = {"made_at": now.isoformat(), "rows": rows, "solve_s": round(monotonic() - began, 2),
            "ev_deadline": evs[0]["when"] if evs else None, "has_battery": bool(battery), "has_heat": bool(heat),
            "comfort": comfort if heat else None, "away": bool(empty),
            "model": {k: learned["model"].get(k) for k in ("ok", "why", "n", "r2", "error_c", "window_h", "curve", "curve_n", "wind", "wind_seen")}}
    with engine.begin() as c:
        c.execute(text("INSERT INTO lokal_mpc_plan (id, made_at, plan) VALUES (1, :m, :p) "
                       "ON CONFLICT (id) DO UPDATE SET made_at = EXCLUDED.made_at, plan = EXCLUDED.plan"),
                  {"m": now, "p": json.dumps(plan)})
    r = rows[0]
    parts = ([f"pump {r['heat_kw']:.1f} kW"] if heat else []) + ([f"batteri {r['battery_kw']:+.1f} kW ({r['intent']})"] if battery else [])
    if evs:
        parts.append(f"bil {sum(r['ev_kw'].values()):.1f} kW")
    print(f"🧭 Lokal MPC (provkörning): {', '.join(parts)}. Räknat på {plan['solve_s']} s.")
    if heat:
        try:
            lokal_mpc_heat.run(engine, now, tz, curve, load, pv, heat, q0.minute // 15)
        except Exception as e:                         # ett eget prov vid sidan av, planen ovan är redan sparad
            print(f"⚠️ Lokal MPC, framledning: ingen uträkning den här kvarten ({type(e).__name__}: {e})")
    return plan


def tick(engine, now, make_ctx):
    """Startar en omgång när en ny kvart börjat. Körs i en egen tråd så att styrningen aldrig väntar på den."""
    global _running, _last_quarter
    q0 = quarter(now)
    with _lock:
        if _running or _last_quarter == q0:
            return False
        if now - q0 < timedelta(minutes=1):
            return False                               # låt motorns egna planer och mätvärden komma först
        _last_quarter = q0
        if not enabled():
            return False
        ctx = make_ctx()
        _running = True

    def work():
        global _running
        try:
            run(engine, now, ctx)
        except Exception as e:
            print(f"⚠️ Lokal MPC hoppade över en kvart: {type(e).__name__}: {e}")
        finally:
            _running = False
    threading.Thread(target=work, name="lokal-mpc", daemon=True).start()
    return True


def payload(conn, now=None):
    """Allt webbkortet visar."""
    tz = installation_timezone()
    now = (now or datetime.now(tz)).astimezone(tz)
    out = {"ok": True, "enabled": enabled(), "plan": None, "days": [], "total": None, "battery": lokal_mpc_battery.status(conn), "heat": None}
    if conn.execute(text("SELECT to_regclass('lokal_mpc_kvart')")).scalar() is None:
        return out
    plan = _load_plan(conn)
    if plan:
        plan["rows"] = [dict(r, t=datetime.fromisoformat(r["t"]).astimezone(tz).isoformat()) for r in plan["rows"]]
        plan["old"] = now - datetime.fromisoformat(plan["made_at"]) > timedelta(minutes=45)
        out["plan"] = plan
    out["heat"] = lokal_mpc_heat.payload(conn, now, tz)
    days, out["total"] = compare(conn, now, tz)
    out["days"] = days[::-1][:14]
    # to_jsonb: kolumnen finns först när motorn räknat en omgång i den här versionen
    out["battery"]["steered"] = conn.execute(text("SELECT count(*) FROM lokal_mpc_kvart k WHERE t >= :a AND to_jsonb(k)->>'steered' = 'true'"),
                                             {"a": now - timedelta(days=30)}).scalar()
    return out
