"""lokal_mpc_heat.py - provar att styra värmepumpen via framledningen, i SKUGGLÄGE. Lokal utgåva.

Ingenting här styr något. Modulen räknar varje kvart vilket börvärde MPC:n skulle ha gett pumpen, sparar det bredvid det pumpen
faktiskt gjorde och skriver båda i loggen. Inget i motorn läser förslaget. Att låta det styra kräver en egen bro, som för
batteriet (lokal_mpc_battery.py), och ägarens ja.

TRE ALTERNATIV JÄMFÖRS, vart och ett med sitt eget hus: lägsta kostnad, hög COP och ett mellanläge. Det enda som skiljer dem är hur
mycket av elprisets variation planen får se (PRICE_WEIGHT). Med 0 går pumpen länge på låg effekt, där COP är högst, och priset spelar
ingen roll. Med 1 söker planen lägsta kostnad. Priset är elpris, skatt och elnät minus uppskattat elstöd. Elstödet är lika stort
för varje kWh i månaden, så det flyttar bara gränsen för när en billig timme är värd sämre COP. I alla tre är pumpen av eller går
med minst MIN_KW, och varje start kostar. Planerna är skilda från skuggplanen i lokal_mpc_run.py.

Jämförelsen görs med samma värme i huset: det som ett alternativ har mindre kvar i huset än pumpen räknas som el det måste köpa
senare, till periodens snittpris och med COP på kurvans andra steg. Det som är mer räknas försiktigt, med COP på det första.

FRÅN EFFEKT TILL BÖRVÄRDE, i tre steg:
    värme       = COP-kurvan(eleffekt)                              lokal_mpc.heat_kw
    framledning = retur + värme / flow                              flow: kW per grad mellan fram och retur
    börvärde    = rum + (framledning - base + cold * ute) / gain    pumpens egen värmekurva baklänges
flow, base, gain och cold lärs ur husets loggar (fit_flow, fit_setpoint). Golvvärmen och radiatorerna räknas som en krets, och
bara pumpens egen rumsgivare används.

EGET HUS. Skuggan har en egen innetemperatur (dt_shadow) och en egen retur (fit_return), eftersom den värmer annorlunda än
pumpen gör. Annars skulle den varje kvart utgå från ett hus som någon annan värmt, och COP gå att få hur bra som helst.
"""
import json
import math
from datetime import datetime, timedelta

from sqlalchemy import text

import lokal_mpc as mpc

Q = timedelta(minutes=15)
LAGS_Q = [h * 4 for h in mpc.LAGS_H]
NEED_Q = max(LAGS_Q)
RESTART = timedelta(hours=1)
PRICE_WEIGHT = {"mellan": 0.5, "kostnad": 1.0, "cop": 0.0}         # mellanläget visas som förslaget på kortet
MIN_KW = 0.4                  # lägsta uppmätta effekt på husets S1255-12 (20 Hz)
START_KWH = 0.5               # en start räknas som så här mycket el
MAX_SUPPLY_C = 40.0           # pumpens inställda högsta framledning
OFF_SUPPLY_C = 20.0           # en begärd framledning som låter pumpen vila
SETPOINT_C = (15.0, 25.0)     # det intervall pumpen provats med
LEAD_START_Q, LEAD_RUN_Q = 3, 1        # gradminuterna tar 40-50 minuter från vila; i gång svarar pumpen inom en kvart
LEARN_DAYS = 21
AWAY_C = 15.5                 # så lågt börvärde betyder bortaläge: huset ska svalna, och det finns inget att jämföra med
PLAN_ID = {"mellan": 2, "kostnad": 3, "cop": 4}                    # rad i lokal_mpc_plan
TABLE = {"mellan": "lokal_mpc_varme", "kostnad": "lokal_mpc_varme_kostnad", "cop": "lokal_mpc_varme_cop"}
# Uppmätt 11-22 dec 2026. Gäller tills loggarna räcker.
EMITTER = {"flow": 0.93, "flow_n": 0, "ret": [1.5, 0.7, 0.4, 0.3], "ret_n": 0,
           "base": 38.2, "gain": 4.7, "cold": 0.5, "set_n": 0, "set_error_c": None}
_learned = {"at": None}

DDL = """CREATE TABLE IF NOT EXISTS {} (
    t TIMESTAMPTZ PRIMARY KEY, buy REAL, room REAL, dt_shadow REAL, stored REAL, tout REAL, el_a REAL, el_s REAL, q_a REAL, q_s REAL,
    fwd_a REAL, ret_a REAL, sp_a REAL, fwd_s REAL, sp_s REAL, fwd_check REAL, followed BOOLEAN)"""

_KEYS = ("t", "room", "tout", "fwd", "ret", "kw", "hot", "steady", "sp", "calc", "dm_slope", "dm_span", "fwd_span")


def _quarter_sql():
    from lokal_mpc_run import _HEAT_SQL, _HOT_SQL
    return f"""
        SELECT to_timestamp(floor(extract(epoch FROM timestamp) / 900) * 900), avg(indoor_temp), avg(outdoor_temp), avg(forward_temp), avg(return_temp),
               avg({_HEAT_SQL}) / 1000.0, avg(CASE WHEN {_HOT_SQL} THEN 1.0 ELSE 0.0 END), min(compressor_running),
               avg(COALESCE(room_temp_setpoint, target_room_temp)), avg(calc_forward_temp),
               regr_slope(degree_minutes, extract(epoch FROM timestamp) / 60.0), max(degree_minutes) - min(degree_minutes),
               max(forward_temp) - min(forward_temp)
        FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1 ORDER BY 1"""


def quarters(conn, a, b):
    """Husets kvartar som {kvartsnummer: {...}}. kw är el till husvärme, hot är andelen av kvarten med varmvatten."""
    from lokal_mpc_run import _f
    out = {}
    for r in conn.execute(text(_quarter_sql()), {"a": a, "b": b}):
        out[int(r[0].timestamp()) // 900] = dict(zip(_KEYS, [r[0]] + [_f(v) for v in r[1:]]))
    return out


# ---------- lärandet ----------

def _heat(row, curve):
    return mpc.heat_kw(row["kw"] or 0.0, row["tout"], curve)


def _running(by, k):
    """Kvarten k om pumpen värmde huset hela den och hela kvarten före, annars None."""
    pair = [by.get(k), by.get(k - 1)]
    if any(r is None or r["steady"] != 1 or r["hot"] or not mpc._finite(r["kw"], r["fwd"], r["ret"], r["room"], r["tout"]) for r in pair):
        return None
    return pair[0]


def fit_flow(by, curve):
    """Värme (kW) per grad mellan fram och retur. None när underlaget inte räcker."""
    pts = [(r["fwd"] - r["ret"], _heat(r, curve)) for r in (_running(by, k) for k in by) if r and r["fwd"] - r["ret"] > 1.0]
    if len(pts) < 40:
        return None
    flow = sum(d * q for d, q in pts) / sum(d * d for d, _ in pts)
    return {"flow": round(flow, 3), "flow_n": len(pts)} if 0.4 <= flow <= 2.5 else None


def fit_return(by, curve):
    """Returen över rummet som en följd av värmen nu, för 3 h sedan och för 6 h sedan."""
    import numpy as np
    from scipy.optimize import nnls
    X, y = [], []
    for k in by:
        r, lag = _running(by, k), [by.get(k - q) for q in LAGS_Q]
        if r is None or any(x is None or x["kw"] is None for x in lag):
            continue
        X.append([1.0] + [_heat(x, curve) for x in lag])
        y.append(r["ret"] - r["room"])
    if len(y) < 60:
        return None
    w, _ = nnls(np.array(X), np.array(y))
    return {"ret": [round(float(v), 3) for v in w], "ret_n": len(y)} if 0.3 <= w[1:].sum() <= 5.0 else None


def wanted_supply(by, k):
    """Den framledning pumpen själv siktade på: ur pumpen om den visar den, annars ur gradminuterna, som ändras med
    fram minus beräknad fram varje minut. None vid varmvatten, vid taket eller när det inte går att säga."""
    near = [by.get(k + d) for d in (-1, 0, 1)]
    if any(r is None or r["hot"] for r in near) or not mpc._finite(near[1]["fwd"]):
        return None
    r = near[1]
    if r["calc"] is not None:
        v = r["calc"]
    elif r["dm_slope"] is not None and r["dm_span"]:
        v = r["fwd"] - r["dm_slope"]
    elif r["dm_slope"] is None and _running(by, k) and (r["fwd_span"] or 0.0) <= 0.5:
        v = r["fwd"]                                   # inga gradminuter i loggen: jämn gång betyder att pumpen är framme
    else:
        return None
    return v if 15.0 < v < MAX_SUPPLY_C - 0.7 else None


def fit_setpoint(by):
    """Hur pumpens framledning följer börvärdet: fram = base + gain * (börvärde - rum) - cold * ute. Startar i de uppmätta
    värdena och flyttas mot loggarna, så att få eller ensidiga mätvärden inte ger orimliga svar."""
    import numpy as np
    rows = []
    for k, r in by.items():
        v = wanted_supply(by, k)
        # Ett nyss ändrat börvärde blandar två lägen i samma kvart.
        if v is None or not mpc._finite(r["sp"], r["room"], r["tout"]) or by[k - 1]["sp"] != r["sp"]:
            continue
        rows.append((1.0, r["sp"] - r["room"], -r["tout"], v))
    if len(rows) < 100:
        return None
    A = np.array(rows)
    X, y = A[:, :3], A[:, 3]
    start = np.array([EMITTER["base"], EMITTER["gain"], EMITTER["cold"]])
    # Kvartar efter varandra liknar varandra: åtta räknas som en. Startvärdenas osäkerhet: 6 °C, 1,5 och 0,4.
    trust = np.diag(4.0 / np.array([6.0, 1.5, 0.4]) ** 2)
    w = start + np.linalg.solve(X.T @ X / 8.0 + trust, X.T @ (y - X @ start) / 8.0)
    if not (1.0 <= w[1] <= 15.0 and -0.2 <= w[2] <= 2.5):
        return None
    return {"base": round(float(w[0]), 2), "gain": round(float(w[1]), 2), "cold": round(float(w[2]), 2), "set_n": len(rows),
            "set_error_c": round(float(np.abs(y - X @ w).mean()), 1)}


def learn(conn, now, curve):
    """Kretsens värden, en gång per dygn."""
    if _learned["at"] and timedelta(0) <= now - _learned["at"] < timedelta(hours=24):
        return _learned["emitter"]
    by = quarters(conn, now - timedelta(days=LEARN_DAYS), now)
    em = dict(EMITTER)
    for found in (fit_flow(by, curve), fit_return(by, curve), fit_setpoint(by)):
        em.update(found or {})
    _learned.update(at=now, emitter=em)
    print(f"🧭 Lokal MPC, framledning: {em['flow']:.2f} kW per grad mellan fram och retur ({em['flow_n']} kvartar), "
          f"börvärdet ger {em['gain']:.1f} °C framledning per grad ({em['set_n']} kvartar, medelfel {em['set_error_c']} °C). 0 kvartar = startvärde.")
    return em


# ---------- omräkningen ----------

def supply_c(q_kw, ret, em):
    """Framledningen som ger värmen q_kw vid en viss retur, högst pumpens tak. None när pumpen ska vila."""
    return min(MAX_SUPPLY_C, ret + q_kw / em["flow"]) if q_kw > 0.1 else None


def setpoint_c(fwd, room, tout, em):
    """Börvärdet som får pumpen att sikta på framledningen fwd (None = vila)."""
    want = OFF_SUPPLY_C if fwd is None else fwd
    v = room + (want - em["base"] + em["cold"] * tout) / em["gain"]
    return round(min(max(v, SETPOINT_C[0]), SETPOINT_C[1]), 1)


def make(buy, sell, load, pv, heat, running, em, first_quarter, weight=PRICE_WEIGHT["mellan"]):
    """Planen, och börvärdet att ge pumpen nu. weight: hur mycket av prisets variation planen ser, 0 är bara COP och 1 lägsta kostnad."""
    mean = sum(buy) / len(buy)
    flat = lambda prices: [mean + weight * (p - mean) for p in prices]
    heat = {**heat, "min_kw": min(MIN_KW, heat["max_kw"]), "start_cost": START_KWH * max(0.1, mean), "running": running, "keep_end": True}
    rows = mpc.solve(flat(buy), flat(sell), load, pv, heat=heat, first_quarter=first_quarter)
    curve = heat["model"]["curve"]
    q = ([0.0] * NEED_Q + list(heat["history"]))[-NEED_Q:] + [mpc.heat_kw(r["heat_kw"], t, curve) for r, t in zip(rows, heat["tout"])]
    out = []
    for i, r in enumerate(rows):
        ret = r["temp_c"] + em["ret"][0] + sum(k * q[NEED_Q + i - lag] for k, lag in zip(em["ret"][1:], LAGS_Q))
        fwd = supply_c(q[NEED_Q + i], ret, em)
        out.append({"heat_kw": r["heat_kw"], "q_kw": round(q[NEED_Q + i], 2), "temp_c": r["temp_c"], "fwd_c": None if fwd is None else round(fwd, 1)})
    ahead = out[min(LEAD_RUN_Q if running else LEAD_START_Q, len(out) - 1)]
    return out, {"kw": ahead["heat_kw"], "fwd_c": ahead["fwd_c"], "setpoint_c": setpoint_c(ahead["fwd_c"], heat["t0"], heat["tout"][0], em)}


# ---------- uppföljningen ----------

def settle(prev, plan, real, model, em, buy, history):
    """En avslutad kvart. prev: förra raden eller None. plan: vad skuggan bestämt, eller None (då gjorde den som pumpen).
    history: [(skuggans värme, pumpens värme)] för 3 h och 6 h sedan."""
    curve = model["curve"]
    el_a = real["kw"] or 0.0
    el_s = plan["heat_kw"] * (1.0 - (real["hot"] or 0.0)) if plan else el_a      # pumpen kan inte värma huset medan den gör varmvatten
    q_a, q_s = mpc.heat_kw(el_a, real["tout"], curve), mpc.heat_kw(el_s, real["tout"], curve)
    dev = prev["dt_shadow"] if prev else 0.0
    push = sum(g * (s - a) for g, (s, a) in zip(model["g"], [(q_s, q_a)] + history))
    dev += mpc.DT * (push - model["b"] * dev)
    whole = real["steady"] == 1 and not real["hot"] and real["ret"] is not None
    return {"buy": buy, "room": real["room"], "dt_shadow": dev, "stored": dev / sum(model["g"]), "tout": real["tout"],
            "el_a": el_a, "el_s": el_s, "q_a": q_a, "q_s": q_s, "fwd_a": real["fwd"], "ret_a": real["ret"], "sp_a": real["sp"],
            "fwd_s": plan["fwd_c"] if plan else None, "sp_s": plan["setpoint_c"] if plan else None,
            # Omräkningen prövad på det pumpen verkligen gjorde: framledningen ur dess effekt och retur.
            "fwd_check": supply_c(q_a, real["ret"], em) if whole else None, "followed": plan is not None}


def on_the_way(diffs, model):
    """Värmen (kWh) som ännu är på väg genom golvet. diffs: skillnaden i värme (kW) per kvart de senaste sex timmarna, den nyaste sist."""
    g, total = model["g"], sum(model["g"])
    later = lambda age: sum(v for v, lag in zip(g, LAGS_Q) if lag > age) / total
    return mpc.DT * sum(d * later(age) for age, d in enumerate(reversed(diffs)))


def summarize(rows, curve=mpc.MEASURED_CURVE):
    """COP, el och innetemperatur för pumpen (a) och förslaget (s). saved räknar med värmen som skiljer husen åt i slutet."""
    if not rows:
        return None
    total = lambda k: sum(r[k] for r in rows)
    mean = lambda v: sum(v) / len(v) if v else None
    r2 = lambda v, n=2: None if v is None else round(v, n)
    el_a, el_s, q_a, q_s = (total(k) * mpc.DT for k in ("el_a", "el_s", "q_a", "q_s"))
    kept, before = 0.0, rows[0].get("start_stored") or 0.0
    for r in rows:
        kept += r["stored"] - (0.0 if r.get("restart") else before)
        before = r["stored"]
    cop_a, cop_s = (q / el if el > 0.05 else None for q, el in ((q_a, el_a), (q_s, el_s)))
    temps = [(r["room"], r["room"] + r["dt_shadow"]) for r in rows if r["room"] is not None]
    miss = [r["fwd_a"] - r["fwd_check"] for r in rows if r["fwd_a"] is not None and r["fwd_check"] is not None]
    # Samma värme i huset som pumpen: det som fattas köps till periodens snittpris.
    price = mean([r["buy"] for r in rows])
    even = sum(r["el_s"] * r["buy"] for r in rows) * mpc.DT - price * kept / curve[1 if kept < 0 else 0]
    starts = lambda k: sum(1 for x, y in zip(rows, rows[1:]) if x[k] <= 0.05 < y[k])
    return {"quarters": len(rows), "followed": sum(1 for r in rows if r["followed"]), "el_a": r2(el_a, 1), "el_s": r2(el_s, 1),
            "cop_a": r2(cop_a), "cop_s": r2(cop_s), "saved": r2(el_a - el_s + kept / (cop_s or cop_a or 4.0), 1),
            "cost_a": r2(sum(r["el_a"] * r["buy"] for r in rows) * mpc.DT), "cost_s": r2(sum(r["el_s"] * r["buy"] for r in rows) * mpc.DT),
            "even_s": r2(even), "kept": r2(kept, 1),
            "temp_a": r2(mean([t[0] for t in temps]), 1), "temp_s": r2(mean([t[1] for t in temps]), 1),
            "temp_s_min": r2(min(t[1] for t in temps), 1) if temps else None, "temp_a_min": r2(min(t[0] for t in temps), 1) if temps else None, "starts_a": starts("el_a"), "starts_s": starts("el_s"),
            "fwd_error_c": r2(mean([abs(v) for v in miss]), 1), "fwd_n": len(miss)}


def _rows(conn, a, b, alt="mellan"):
    return [dict(r) for r in conn.execute(text(f"SELECT * FROM {TABLE[alt]} WHERE t >= :a AND t < :b ORDER BY t"), {"a": a, "b": b}).mappings()]


def _month_ago(now):
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)


def _follow(rows):
    """Var varje rad börjar: värmen som skilde husen åt i raden före, och om skuggan börjat om efter ett avbrott."""
    last = None
    for r in rows:
        r["start_stored"] = last["stored"] if last else 0.0
        r["restart"] = bool(last) and r["t"] - last["t"] > RESTART
        last = r
    return rows


def compare(conn, now, tz):
    """Dag för dag, äldst först, och för hela perioden (högst 30 dygn). Gäller mellanläget."""
    rows, days = _follow(_rows(conn, _month_ago(now), now)), {}
    for r in rows:
        days.setdefault(r["t"].astimezone(tz).date().isoformat(), []).append(r)
    return [{"day": d, **summarize(v)} for d, v in sorted(days.items())], summarize(rows)


def compare_alternatives(conn, now, curve=mpc.MEASURED_CURVE):
    """{'quarters', 'ew': {...}, 'kostnad': {...}, 'mellan': {...}, 'cop': {...}} för de kvartar alla alternativ har, högst 30 dygn. None utan data.
    kr är elkostnaden med samma värme kvar i huset."""
    got = {}
    for alt, table in TABLE.items():
        if conn.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar() is None:
            return None
        got[alt] = {r["t"]: r for r in _follow(_rows(conn, _month_ago(now), now, alt))}
    common = sorted(set.intersection(*(set(v) for v in got.values())))
    if not common:
        return None
    out = {"quarters": len(common), "from": common[0].isoformat()}
    for alt, rows in got.items():
        s = summarize([rows[t] for t in common], curve)
        out[alt] = {"kr": s["even_s"], "el": s["el_s"], "cop": s["cop_s"], "temp": s["temp_s"], "temp_min": s["temp_s_min"], "starts": s["starts_s"]}
        out["ew"] = {"kr": s["cost_a"], "el": s["el_a"], "cop": s["cop_a"], "temp": s["temp_a"], "temp_min": s["temp_a_min"], "starts": s["starts_a"]}
    return out


def log_days(conn, now, tz, curve):
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days, total = compare(conn, midnight, tz)
    alts = compare_alternatives(conn, midnight, curve)
    if alts:
        names = (("ew", "EW i dag"), ("kostnad", "lägsta kostnad"), ("mellan", "mellanläge"), ("cop", "hög COP"))
        print(f"🧭 Lokal MPC, alternativ för värmen, {alts['quarters']} kvartar, med samma värme kvar i huset: " + ". ".join(
            f"{name} {a['kr']} kr, {a['el']} kWh, COP {a['cop']}, inne {a['temp']} °C (lägst {a['temp_min']}), {a['starts']} starter"
            for name, a in ((n, alts[k]) for k, n in names)) + ".")
    for name, s in [(d["day"], d) for d in days[-1:]] + ([(f"totalt {len(days)} dygn", total)] if total else []):
        print(f"🧭 Lokal MPC, framledning, {name} (pumpen / förslaget): COP {s['cop_a']} / {s['cop_s']}, el {s['el_a']} / {s['el_s']} kWh, "
              f"sparad el {s['saved']:+.1f} kWh, elkostnad {s['cost_a']} / {s['cost_s']} kr, inne {s['temp_a']} / {s['temp_s']} °C (lägst {s['temp_s_min']}), "
              f"starter {s['starts_a']} / {s['starts_s']}. Omräkningen till framledning: medelfel {s['fwd_error_c']} °C på {s['fwd_n']} kvartar.")


def _load(conn, alt="mellan"):
    r = conn.execute(text("SELECT plan FROM lokal_mpc_plan WHERE id = :i"), {"i": PLAN_ID[alt]}).fetchone()
    return json.loads(r[0]) if r else None


def run(engine, now, tz, curve, load, pv, heat, first_quarter):
    """En omgång efter skuggplanen, för alla alternativ. curve: priserna ur lokal_mpc_run.prices(). heat: skuggplanens värmedel. Egen
    innetemperatur och historik ersätter skuggplanens. now: lokal tid. Returnerar planerna, eller None i bortaläge."""
    q0, model = curve[0][0], heat["model"]
    with engine.begin() as c:
        for table in TABLE.values():
            c.execute(text(DDL.format(table)))
    with engine.connect() as c:
        em = learn(c, now, model["curve"])
        by = quarters(c, q0 - Q * (NEED_Q * 2 + 1), q0)
        c.rollback()
    real = by.get(int(q0.timestamp()) // 900 - 1)
    if real and real["sp"] is not None and real["sp"] <= AWAY_C:
        print("🧭 Lokal MPC, framledning: pausad, pumpens börvärde är satt för bortaläge.")
        return None
    plans = {}
    for alt in TABLE:
        try:
            plans[alt] = _run_one(engine, alt, now, tz, curve, load, pv, heat, first_quarter, em, by, real)
        except Exception as e:                         # ett alternativ som fastnar får inte stoppa de andra
            print(f"⚠️ Lokal MPC, framledning, {alt}: ingen uträkning den här kvarten ({type(e).__name__}: {e})")
    if "mellan" in plans:
        plan = plans["mellan"]
        ahead, pump = plan["now"], plan["pump"]
        what = "vila" if ahead["ahead_fwd_c"] is None else f"{ahead['ahead_kw']:.1f} kW, framledning {ahead['ahead_fwd_c']:.1f} °C"
        print(f"🧭 Lokal MPC, framledning (provkörning, styr inget): {what}, börvärde {ahead['setpoint_c']:.1f} °C. "
              f"Pumpen senaste kvarten: {pump['kw']} kW, framledning {pump['fwd']} °C, börvärde {pump['sp']} °C.")
    if any(p["new_day"] for p in plans.values()):
        with engine.connect() as c:
            log_days(c, now, tz, model["curve"])
    return plans


def _run_one(engine, alt, now, tz, curve, load, pv, heat, first_quarter, em, by, real):
    q0 = curve[0][0]
    prev, model, new_day = q0 - Q, heat["model"], False
    with engine.connect() as c:
        done, old = _rows(c, q0 - Q * (NEED_Q * 2 + 1), q0, alt), _load(c, alt)
        c.rollback()
    if done and q0 - done[-1]["t"] > RESTART:
        done = []                                      # efter ett avbrott börjar skuggan om från det verkliga huset
    key = int(q0.timestamp()) // 900
    mine = {int(r["t"].timestamp()) // 900: r for r in done}
    q_a = lambda k: _heat(by[k], model["curve"]) if k in by else 0.0
    q_s = lambda k: mine[k]["q_s"] if k in mine else q_a(k)
    if key - 1 not in mine and real and mpc._finite(real["kw"], real["room"], real["tout"]):
        plan = old["now"] if old and datetime.fromisoformat(old["t"]) == prev and old.get("now") else None
        row = settle(done[-1] if done else None, plan, real, model, em, old["buy"] if plan else curve[0][1],
                     [(q_s(key - 1 - lag), q_a(key - 1 - lag)) for lag in LAGS_Q[1:]])
        row["stored"] += on_the_way([q_s(k) - q_a(k) for k in range(key - NEED_Q, key - 1)] + [row["q_s"] - row["q_a"]], model)
        new_day = bool(done) and done[-1]["t"].astimezone(tz).date() < prev.astimezone(tz).date()
        with engine.begin() as c:
            c.execute(text(f"INSERT INTO {TABLE[alt]} (t, {', '.join(row)}) VALUES (:t, {', '.join(':' + k for k in row)}) ON CONFLICT (t) DO NOTHING"),
                      {"t": prev, **row})
            c.execute(text(f"DELETE FROM {TABLE[alt]} WHERE t < :a"), {"a": q0 - timedelta(days=400)})
        done.append({"t": prev, **row})
        mine[key - 1] = done[-1]
    last = done[-1] if done else None
    room = real["room"] if real and real["room"] is not None else heat["t0"]
    running = (last["el_s"] if last else (real or {}).get("kw") or 0.0) > 0.05
    rows, ahead = make([p[1] for p in curve], [p[2] for p in curve], load, pv,
                       {**heat, "t0": room + (last["dt_shadow"] if last else 0.0), "history": [q_s(k) for k in range(key - NEED_Q, key)]},
                       running, em, first_quarter, PRICE_WEIGHT[alt])
    pump = {k: None if not real or real[k] is None else round(real[k], 1) for k in ("kw", "fwd", "ret", "sp", "room")}
    # heat_kw är kvarten som börjar nu, ahead det pumpen skulle ha fått som börvärde nu för att hinna dit i tid.
    plan = {"made_at": now.isoformat(), "t": q0.isoformat(), "buy": curve[0][1], "pump": pump, "emitter": em, "curve": list(model["curve"]),
            "now": {"heat_kw": rows[0]["heat_kw"], "fwd_c": rows[0]["fwd_c"], "setpoint_c": ahead["setpoint_c"], "ahead_kw": ahead["kw"], "ahead_fwd_c": ahead["fwd_c"]}}
    with engine.begin() as c:
        c.execute(text("INSERT INTO lokal_mpc_plan (id, made_at, plan) VALUES (:i, :m, :p) "
                       "ON CONFLICT (id) DO UPDATE SET made_at = EXCLUDED.made_at, plan = EXCLUDED.plan"),
                  {"i": PLAN_ID[alt], "m": now, "p": json.dumps(plan)})
    return {**plan, "new_day": new_day}


def payload(conn, now, tz):
    """Webbkortets del, eller None innan den första omgången."""
    if conn.execute(text("SELECT to_regclass('lokal_mpc_varme')")).scalar() is None:
        return None
    plan = _load(conn)
    if not plan:
        return None
    days, total = compare(conn, now, tz)
    return {"now": plan["now"], "pump": plan["pump"], "old": now - datetime.fromisoformat(plan["made_at"]) > timedelta(minutes=45),
            "days": days[::-1][:14], "total": total,
            "alternatives": compare_alternatives(conn, now, plan.get("curve") or mpc.MEASURED_CURVE)}
