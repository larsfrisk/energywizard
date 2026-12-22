"""lokal_mpc.py - gemensam prediktiv planerare (MPC) för värme, husbatteri och elbil. Lokal utgåva, allt räknas i huset.

En enda uträkning (scipy/HiGHS) väljer värmepumpens, batteriets och bilens effekt för varje kvart framåt så att
elkostnaden blir så låg som möjligt:

    köpt el x köppris - såld el x säljpris + batterislitage

med hänsyn till
  - husets tröghet: innetemperaturen följer en modell som lärs ur husets egna mätvärden (fit_house),
  - väderprognosen: utetemperatur (värmebehov) och sol,
  - elpriserna framåt, inklusive skatt, elnät, moms och elstöd,
  - huvudsäkringen, batteriets gränser och bilens klar-tid.

Den här filen är ren matematik: ingen databas, inget nät, ingen styrning. lokal_mpc_run.py matar den och sparar planen.

HUSMODELLEN
    dT/dt = g0*V(t) + g3*V(t-3h) + g6*V(t-6h) - b*(T - Tute) + s*sol + d
V är pumpens eleffekt i kW, där effekt över KNEE_KW räknas ned (OVER_KNEE): en inverterpump ger mindre värme per kWh
när den går hårt, och utan det skulle planen överskatta vinsten med att samla värmen i få timmar.
"""
import math

DT = 0.25
STEPS_H = 4
LAGS_H = (0, 3, 6)
KNEE_KW = 1.2
OVER_KNEE = 0.85
FIT_WINDOW_H = 8
MIN_FIT_ROWS = 240            # timmar med användbara fönster (tio dygn)
MIN_R2 = 0.30
COMFORT_PENALTY = 8.0         # kr per °C och timme utanför komfortbandet
MEAN_PENALTY = 4.0            # kr per °C och timme när snittemperaturen inte når målet
EV_MISS_PENALTY = 25.0        # kr per kWh som saknas vid klar-tiden
FUSE_PENALTY = 50.0           # kr per kWh över huvudsäkringens gräns
SOLVE_LIMIT_S = 20.0


def effective_kw(p):
    """Pumpens eleffekt omräknad till värmeverkan (kW)."""
    p = max(0.0, float(p))
    return min(p, KNEE_KW) + OVER_KNEE * max(0.0, p - KNEE_KW)


def _finite(*values):
    return all(v is not None and math.isfinite(v) for v in values)


def fit_house(rows):
    """rows: [(timindex, inne, ute, pump_kw, sol_kw)], ett snitt per timme, stigande timindex (heltal; hål är tillåtna).
    Returnerar modellen eller {'ok': False, 'reason': ...}. Sista 30 % av tiden används bara för att pröva modellen."""
    import numpy as np
    from scipy.optimize import nnls
    by = {int(r[0]): r for r in rows}
    H, back = FIT_WINDOW_H, max(LAGS_H)
    X, y = [], []
    for i in sorted(by):
        need = [by.get(k) for k in range(i - back, i + H + 1)]
        if any(r is None for r in need) or any(not _finite(r[1], r[2], r[3]) for r in need):
            continue
        win = need[back:back + H]
        if len({r[1] for r in need}) == 1:
            continue                                   # givaren står still
        v = [effective_kw(r[3]) for r in need]
        tin = sum(r[1] for r in win) / H
        row = [sum(v[back - l:back - l + H]) / H for l in LAGS_H]
        X.append(row + [-(tin - sum(r[2] for r in win) / H), sum((r[4] or 0.0) for r in win) / H, 1.0, -1.0])
        y.append((need[back + H][1] - need[back][1]) / H)
    n = len(y)
    if n < MIN_FIT_ROWS:
        return {"ok": False, "reason": "för lite mätdata", "n": n}
    X, y = np.array(X), np.array(y)
    cut = int(n * 0.7)
    w, _ = nnls(X[:cut], y[:cut])
    err = y[cut:] - X[cut:] @ w
    spread = float(((y[cut:] - y[cut:].mean()) ** 2).sum())
    r2 = 1.0 - float((err ** 2).sum()) / spread if spread > 0 else 0.0
    rmse = float(np.sqrt((err ** 2).mean())) * H
    w, _ = nnls(X, y)                                  # den prövade modellen lärs till sist på all data
    g = [float(v) for v in w[:len(LAGS_H)]]
    model = {"g": g, "b": float(w[3]), "s": float(w[4]), "d": float(w[5] - w[6]), "n": n,
             "r2": round(r2, 2), "error_c": round(rmse, 2), "window_h": H}
    if sum(g) <= 0.01 or model["b"] <= 0.0005:
        return {**model, "ok": False, "reason": "sambandet mellan värme och temperatur syns inte i mätvärdena"}
    if r2 < MIN_R2:
        return {**model, "ok": False, "reason": "modellen förutsäger temperaturen för dåligt"}
    return {**model, "ok": True}


def step_temp(model, t, tout, v_lagged, solar_kw=0.0, dt=DT):
    """Innetemperaturen ett steg senare. v_lagged: värmeverkan (kW) nu, för 3 h sedan, för 6 h sedan."""
    return t + dt * (sum(g * v for g, v in zip(model["g"], v_lagged)) - model["b"] * (t - tout)
                     + model["s"] * solar_kw + model["d"])


def solve(buy, sell, load, pv, *, heat=None, battery=None, evs=(), grid_limit_kw=None, first_quarter=0):
    """Räknar ut planen. Alla listor är per kvart, lika långa. first_quarter: vilken kvart i timmen (0-3) listan börjar på.

    heat: {'model', 't0', 'tout': [..], 'history': värmeverkan (kW) de senaste 6 h per kvart, äldst först,
           'max_kw', 'tmin', 'tmax', 'target'}
    battery: {'soc_kwh', 'min_kwh', 'max_kwh', 'charge_kw', 'discharge_kw', 'eff_c', 'eff_d', 'wear', 'allow_export'}
    evs: [{'id', 'kwh', 'deadline': antal kvartar, 'min_kw', 'max_kw'}]
    """
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import coo_matrix
    n = len(buy)
    if n < 4 or not all(len(x) == n for x in (sell, load, pv)):
        raise ValueError("planen kräver minst en timme med priser")
    # Säljpris över köppris skulle låta uträkningen köpa och sälja samma kWh i oändlighet.
    sell = [min(s, b - 0.001) for s, b in zip(sell, buy)]
    cost, lo, hi, integer = [], [], [], []
    rows, cols, vals, rl, ru = [], [], [], [], []

    def var(c=0.0, a=0.0, b=np.inf, whole=0):
        cost.append(c); lo.append(a); hi.append(b); integer.append(whole)
        return len(cost) - 1

    def con(terms, a, b):
        r = len(rl)
        for v, k in terms:
            rows.append(r); cols.append(v); vals.append(k)
        rl.append(a); ru.append(b)

    imp = [var(DT * p) for p in buy]
    exp = [var(-DT * p) for p in sell]
    balance = [[(imp[i], 1.0), (exp[i], -1.0)] for i in range(n)]
    if grid_limit_kw:
        for i in range(n):
            con([(imp[i], 1.0), (var(FUSE_PENALTY * DT), -1.0)], -np.inf, grid_limit_kw)

    mid = sorted(buy)[n // 2]
    ch = dis = soc = None
    if battery:
        b = battery
        ch = [var(0.0, 0.0, b["charge_kw"]) for _ in range(n)]
        dis = [var(DT * b["wear"], 0.0, b["discharge_kw"]) for _ in range(n)]
        # Energi som är kvar i slutet är värd det den ersätter senare, annars töms batteriet mot horisonten.
        left = max(0.0, b["eff_d"] * (mid - b["wear"]))
        low, high = min(b["min_kwh"], b["soc_kwh"]), max(b["max_kwh"], b["soc_kwh"])
        soc = [var(-left if i == n - 1 else 0.0, low, high) for i in range(n)]
        for i in range(n):
            terms = [(soc[i], 1.0), (ch[i], -DT * b["eff_c"]), (dis[i], DT / b["eff_d"])]
            if i:
                terms.append((soc[i - 1], -1.0))
            con(terms, 0.0 if i else b["soc_kwh"], 0.0 if i else b["soc_kwh"])
            balance[i] += [(ch[i], -1.0), (dis[i], 1.0)]

    temp = p_low = p_high = None
    hour = [(i + first_quarter) // STEPS_H for i in range(n)]
    if heat:
        m, hist = heat["model"], list(heat["history"])
        need = max(LAGS_H) * STEPS_H
        hist = ([0.0] * need + hist)[-need:]
        n_h = hour[-1] + 1
        knee = min(KNEE_KW, heat["max_kw"])
        p_low = [var(0.0, 0.0, knee) for _ in range(n_h)]
        p_high = [var(0.0, 0.0, max(0.0, heat["max_kw"] - knee)) for _ in range(n_h)]
        temp = [var(0.0, -50.0, 60.0) for _ in range(n)]
        short = var(MEAN_PENALTY * n * DT)
        con([(t, 1.0 / n) for t in temp] + [(short, 1.0)], heat["target"], np.inf)
        # Värme som ligger kvar i huset i slutet sparar uppvärmning senare; 80 % eftersom en del hinner läcka ut.
        # Bara upp till målet: att värma huset över målet i slutet har inget värde i sig.
        end = var(-0.8 * mid / max(0.05, sum(m["g"])), -50.0, heat["target"])
        con([(temp[-1], 1.0), (end, -1.0)], 0.0, np.inf)
        # Värme som redan är på väg ut ur golvet efter horisonten räknas inte; den syns i nästa plan.
        for i in range(n):
            fixed = DT * (m["b"] * heat["tout"][i] + m["s"] * pv[i] + m["d"])
            terms = [(temp[i], 1.0)]
            for g, lag in zip(m["g"], LAGS_H):
                k = i - lag * STEPS_H
                if k < 0:
                    fixed += DT * g * hist[need + k]
                else:
                    terms += [(p_low[hour[k]], -DT * g), (p_high[hour[k]], -DT * g * OVER_KNEE)]
            keep = 1.0 - DT * m["b"]
            if i:
                terms.append((temp[i - 1], -keep))
            else:
                fixed += keep * heat["t0"]
            con(terms, fixed, fixed)
            con([(temp[i], 1.0), (var(COMFORT_PENALTY * DT), 1.0)], heat["tmin"], np.inf)
            con([(temp[i], 1.0), (var(COMFORT_PENALTY * DT), -1.0)], -np.inf, heat["tmax"])
            balance[i] += [(p_low[hour[i]], -1.0), (p_high[hour[i]], -1.0)]

    ev_vars = {}
    for e in evs:
        if e["kwh"] <= 0.05 or e["max_kw"] <= 0:
            continue
        inside = e["deadline"] <= n
        last = max(1, min(n, int(e["deadline"])))
        e_kw = [var(0.0, 0.0, e["max_kw"] if i < last else 0.0) for i in range(n)]
        for i in range(last):
            on = var(0.0, 0.0, 1.0, 1)                 # laddaren är av, eller på med minst min_kw
            con([(e_kw[i], 1.0), (on, -e["max_kw"])], -np.inf, 0.0)
            con([(e_kw[i], 1.0), (on, -min(e["min_kw"], e["max_kw"]))], 0.0, np.inf)
        possible = last * DT * e["max_kw"]
        # Klar-tid efter horisonten: det som inte laddas nu får laddas senare till mellanpris.
        miss = var(EV_MISS_PENALTY if inside else mid)
        con([(v, DT) for v in e_kw] + [(miss, 1.0)], min(e["kwh"], possible) if inside else e["kwh"], np.inf)
        ev_vars[e["id"]] = e_kw
        for i in range(n):
            balance[i].append((e_kw[i], -1.0))
    for i in range(n):
        con(balance[i], load[i] - pv[i], load[i] - pv[i])
    if battery and not battery.get("allow_export", True):
        for i in range(n):                             # batteriet får inte sälja: export högst solens överskott
            con([(exp[i], 1.0)], -np.inf, max(0.0, pv[i]))
    A = coo_matrix((vals, (rows, cols)), shape=(len(rl), len(cost))).tocsr()
    res = milp(np.array(cost), constraints=LinearConstraint(A, rl, ru), bounds=Bounds(lo, hi), integrality=np.array(integer),
               options={"time_limit": SOLVE_LIMIT_S, "mip_rel_gap": 0.003})
    if res.x is None:
        raise RuntimeError(f"ingen plan hittades ({res.message})")
    x = res.x
    out = []
    for i in range(n):
        h = float(x[p_low[hour[i]]] + x[p_high[hour[i]]]) if heat else 0.0
        bat = float(x[ch[i]] - x[dis[i]]) if battery else 0.0
        ev = {k: float(x[v[i]]) for k, v in ev_vars.items()}
        net = load[i] - pv[i] + h + bat + sum(ev.values())
        out.append({"heat_kw": round(h, 3), "battery_kw": round(bat, 3), "ev_kw": {k: round(v, 3) for k, v in ev.items()},
                    "grid_kw": round(net, 3), "soc_kwh": round(float(x[soc[i]]), 3) if battery else None,
                    "temp_c": round(float(x[temp[i]]), 2) if heat else None,
                    "cost": round(DT * net * (buy[i] if net > 0 else sell[i]), 4)})
    return out


def battery_intent(row, buy_from_grid_eps=0.15):
    """Planens effekt som en avsikt batteriet kan följa när verklig last avviker från prognosen."""
    b, grid = row["battery_kw"], row["grid_kw"]
    if b > 0.05:
        return "charge" if grid > buy_from_grid_eps else "auto"
    if b < -0.05:
        return "discharge" if grid < -buy_from_grid_eps else "auto"
    return "hold"


def move_battery(battery, intent, soc_kwh, net_kw, planned_kw):
    """Batteriets verkliga effekt (kW, + laddar) och nya energi under en kvart. net_kw: husets nettolast utan batteriet."""
    pc, pd = battery["charge_kw"], battery["discharge_kw"]
    if intent == "auto":
        b = max(-pd, min(pc, -net_kw))
    elif intent == "charge":
        b = min(pc, max(0.0, planned_kw))
    elif intent == "discharge":
        b = -min(pd, max(0.0, -planned_kw))
    else:
        b = max(0.0, min(pc, -net_kw))                 # håll: tar bara emot solöverskott
    if b >= 0:
        b = min(b, max(0.0, battery["max_kwh"] - soc_kwh) / (DT * battery["eff_c"]))
        return b, soc_kwh + b * DT * battery["eff_c"]
    b = -min(-b, max(0.0, soc_kwh - battery["min_kwh"]) * battery["eff_d"] / DT)
    return b, soc_kwh + b * DT / battery["eff_d"]


def money(net_kw, buy, sell):
    return DT * net_kw * (buy if net_kw > 0 else sell)
