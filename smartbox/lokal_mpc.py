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
    dT/dt = g0*V(t) + g3*V(t-3h) + g6*V(t-6h) - (b + k*vind)*(T - Tute) + s*sol + d
Vinden (k) räknas bara med när den gör modellen bättre på timmar den inte har sett (WIND_GAIN), annars är k = 0.
V är värmen pumpen ger (kW), räknad ur eleffekten med pumpens uppmätta COP-kurva (heat_kw). En inverterpump ger mindre
värme per kWh när den går hårt: framledningen stiger och köldbäraren blir kallare. Kurvan är delad i tre steg, där varje
extra kWh el ger mindre värme än den förra. Därför lönar det sig sällan att samla all värme i några få billiga timmar.
Vid samma effekt är COP dessutom lägre när det är kallt ute (COLD_PER_C), eftersom värmekurvan då höjer framledningen.
"""
import math

DT = 0.25
STEPS_H = 4
LAGS_H = (0, 3, 6)
KNEES_KW = (0.9, 1.8)         # stegens gränser i eleffekt
# Värme per kWh el i varje steg vid 0 °C ute. Uppmätt på husets S1255-12: 700 jämna driftstimmar dec 2025-nov 2026 (utan
# varmvatten och elpatron), medelfel 6 %. Gäller tills en ny kurva kan läras ur pumpens energilogg (fit_curve).
MEASURED_CURVE = (4.9, 2.9, 2.4)
COLD_PER_C = 0.005            # COP ändras så här mycket per grad utetemperatur vid samma effekt
MIN_CURVE_ROWS = 60
FIT_WINDOW_H = 8
MIN_FIT_ROWS = 240            # timmar med användbara fönster (tio dygn)
MIN_R2 = 0.30
WIND_GAIN = 0.02              # vinden måste sänka felet med minst så här stor andel för att räknas med
WIND_BLOCKS = 5
COMFORT_PENALTY = 8.0         # kr per °C och timme utanför komfortbandet
MEAN_PENALTY = 4.0            # kr per °C och timme när snittemperaturen inte når målet
EV_MISS_PENALTY = 25.0        # kr per kWh som saknas vid klar-tiden
FUSE_PENALTY = 50.0           # kr per kWh över huvudsäkringens gräns
PEAK_PENALTY = 5.0            # kr per kWh över effekttariffens gräns (samma som batteriplanen, battery_plan.py)
SOLVE_LIMIT_S = 20.0


def steps_kw(p):
    """Eleffekten uppdelad på kurvans tre steg."""
    p, (a, b) = max(0.0, float(p)), KNEES_KW
    return min(p, a), min(max(0.0, p - a), b - a), max(0.0, p - b)


def cold_factor(tout):
    return 1.0 if tout is None else min(1.1, max(0.85, 1.0 + COLD_PER_C * float(tout)))


def heat_kw(p, tout=0.0, curve=MEASURED_CURVE):
    """Värmen (kW) pumpen ger vid eleffekten p (kW) och utetemperaturen tout."""
    return cold_factor(tout) * sum(k * v for k, v in zip(curve, steps_kw(p)))


def fit_curve(rows):
    """Pumpens COP-kurva ur dess egen energilogg. rows: [(använd el kWh, producerad värme kWh, ute °C)] per timme med
    kompressorn igång hela timmen och utan varmvatten. Returnerar {'curve', 'n', 'error_pct'} eller None när underlaget
    inte räcker; då gäller MEASURED_CURVE."""
    import numpy as np
    from scipy.optimize import nnls
    rows = [r for r in rows if _finite(r[0], r[1]) and r[0] >= 0.2 and 1.5 <= r[1] / r[0] <= 8.0]
    low, high = sum(1 for r in rows if r[0] < KNEES_KW[0]), sum(1 for r in rows if r[0] > KNEES_KW[1])
    if len(rows) < MIN_CURVE_ROWS or low < 15 or high < 15:
        return None
    s = np.array([steps_kw(r[0]) for r in rows])
    scale = np.array([cold_factor(r[2]) / r[1] for r in rows])[:, None]
    # Avtagande nytta per steg byggs in: lutning 3, 2 och 1 är summor av icke-negativa delar.
    A = np.column_stack([s.sum(axis=1), s[:, 0] + s[:, 1], s[:, 0]]) * scale
    w, _ = nnls(A, np.ones(len(rows)))
    curve = (float(w.sum()), float(w[0] + w[1]), float(w[0]))
    error = float(np.abs(A @ w - 1.0).mean())
    if error > 0.15 or not 3.0 <= curve[0] <= 7.0 or curve[2] < 1.0:
        return None
    return {"curve": [round(v, 2) for v in curve], "n": len(rows), "error_pct": round(error * 100, 1)}


def _finite(*values):
    return all(v is not None and math.isfinite(v) for v in values)


def _blocked_error(X, y, idx, gap):
    """Medelfelet när varje femtedel av tiden förutsägs av en modell lärd på resten, med lucka mellan delarna."""
    import numpy as np
    from scipy.optimize import nnls
    edges, err = np.quantile(idx, np.linspace(0, 1, WIND_BLOCKS + 1)), []
    for a, b in zip(edges, edges[1:]):
        test, train = (idx >= a) & (idx <= b), (idx < a - gap) | (idx > b + gap)
        if train.sum() < 50 or not test.any():
            return None
        w, _ = nnls(X[train], y[train])
        err += list(y[test] - X[test] @ w)
    return float(np.sqrt(np.mean(np.square(err))))


def fit_house(rows, curve=MEASURED_CURVE):
    """rows: [(timindex, inne, ute, pump_kw, sol_kw, vind m/s)] (vinden får saknas), ett snitt per timme, stigande timindex (heltal; hål är tillåtna).
    Returnerar modellen eller {'ok': False, 'why': ...}. Sista 30 % av tiden används bara för att pröva modellen."""
    import numpy as np
    from scipy.optimize import nnls
    by = {int(r[0]): r for r in rows}
    H, back = FIT_WINDOW_H, max(LAGS_H)
    X, y, idx, windy = [], [], [], []
    for i in sorted(by):
        need = [by.get(k) for k in range(i - back, i + H + 1)]
        if any(r is None for r in need) or any(not _finite(r[1], r[2], r[3]) for r in need):
            continue
        win = need[back:back + H]
        if len({r[1] for r in need}) == 1:
            continue                                   # givaren står still
        v = [heat_kw(r[3], r[2], curve) for r in need]
        tin = sum(r[1] for r in win) / H
        row = [sum(v[back - l:back - l + H]) / H for l in LAGS_H]
        lift = tin - sum(r[2] for r in win) / H
        winds = [r[5] if len(r) > 5 else None for r in win]
        windy.append(-lift * sum(winds) / H if _finite(*winds) else None)
        idx.append(i)
        X.append(row + [-lift, sum((r[4] or 0.0) for r in win) / H, 1.0, -1.0])
        y.append((need[back + H][1] - need[back][1]) / H)
    n = len(y)
    if n < MIN_FIT_ROWS:
        return {"ok": False, "why": "för lite mätdata", "n": n}
    X, y = np.array(X), np.array(y)
    wind = False
    if all(v is not None for v in windy):
        both, at = np.column_stack([X, windy]), np.array(idx)
        plain, better = (_blocked_error(m, y, at, H + back) for m in (X, both))
        wind = plain is not None and better is not None and better < plain * (1 - WIND_GAIN)
        if wind:
            X = both
    cut = int(n * 0.7)
    w, _ = nnls(X[:cut], y[:cut])
    err = y[cut:] - X[cut:] @ w
    spread = float(((y[cut:] - y[cut:].mean()) ** 2).sum())
    r2 = 1.0 - float((err ** 2).sum()) / spread if spread > 0 else 0.0
    rmse = float(np.sqrt((err ** 2).mean())) * H
    w, _ = nnls(X, y)                                  # den prövade modellen lärs till sist på all data
    g = [float(v) for v in w[:len(LAGS_H)]]
    model = {"curve": [float(k) for k in curve], "g": g, "b": float(w[3]), "s": float(w[4]), "d": float(w[5] - w[6]), "k": float(w[7]) if wind else 0.0,
             "wind": bool(wind), "wind_seen": all(v is not None for v in windy), "n": n,
             "r2": round(r2, 2), "error_c": round(rmse, 2), "window_h": H}
    if sum(g) <= 0.002 or model["b"] <= 0.0005:
        return {**model, "ok": False, "why": "sambandet mellan värme och temperatur syns inte i mätvärdena"}
    if r2 < MIN_R2:
        return {**model, "ok": False, "why": "modellen förutsäger temperaturen för dåligt"}
    return {**model, "ok": True}


def loss_rate(model, wind=None):
    """Husets värmeförlust per grad och timme vid en viss vind (m/s)."""
    return model["b"] + (model.get("k") or 0.0) * max(0.0, wind or 0.0)


def step_temp(model, t, tout, v_lagged, solar_kw=0.0, dt=DT, wind=None):
    """Innetemperaturen ett steg senare. v_lagged: värmen (kW) nu, för 3 h sedan, för 6 h sedan."""
    return t + dt * (sum(g * v for g, v in zip(model["g"], v_lagged)) - loss_rate(model, wind) * (t - tout)
                     + model["s"] * solar_kw + model["d"])


def kwh_per_degree(model):
    """El (kWh) för att höja huset en grad, räknat med pumpens COP på lugn gång."""
    return 1.0 / max(0.05, sum(model["g"]) * model["curve"][0])


def solve(buy, sell, load, pv, *, heat=None, battery=None, evs=(), grid_limit_kw=None, peak_limits_kw=None, first_quarter=0):
    """Räknar ut planen. Alla listor är per kvart, lika långa. first_quarter: vilken kvart i timmen (0-3) listan börjar på.

    heat: {'model', 't0', 'tout': [..], 'wind': [m/s ..] (får saknas), 'history': värmen (kW) de senaste 6 h per kvart, äldst först,
           'max_kw', 'tmin', 'tmax', 'target'}
          Valfritt: 'min_kw' (pumpen är av eller går minst så här hårt), 'start_cost' (kr per start), 'running' (går den nu?),
          'keep_end' (huset ska hålla målet även när planen slutar, i stället för att svalna mot horisonten).
    battery: {'soc_kwh', 'min_kwh', 'max_kwh', 'charge_kw', 'discharge_kw', 'eff_c', 'eff_d', 'wear', 'allow_export',
              'no_discharge': [bool ..] kvartar då batteriet inte får laddas ur (får saknas)}
    peak_limits_kw: effekttariffens gräns per kvart, None där ingen gäller. En mjuk gräns, som i batteriplanen.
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
    for i, limit in enumerate(peak_limits_kw or ()):
        if limit is not None:
            con([(imp[i], 1.0), (var(PEAK_PENALTY * DT), -1.0)], -np.inf, limit)

    mid = sorted(buy)[n // 2]
    ch = dis = soc = None
    if battery:
        b = battery
        ch = [var(0.0, 0.0, b["charge_kw"]) for _ in range(n)]
        locked = b.get("no_discharge") or [False] * n
        dis = [var(DT * b["wear"], 0.0, 0.0 if locked[i] else b["discharge_kw"]) for i in range(n)]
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

    temp, steps = None, []
    hour = [(i + first_quarter) // STEPS_H for i in range(n)]
    if heat:
        m, hist = heat["model"], list(heat["history"])
        need = max(LAGS_H) * STEPS_H
        hist = ([0.0] * need + hist)[-need:]
        n_h = hour[-1] + 1
        # Ett steg i COP-kurvan i taget. Första steget ger mest värme per kWh, så uträkningen fyller det först av sig själv.
        steps = [[var(0.0, 0.0, size) for _ in range(n_h)] for size in steps_kw(heat["max_kw"])]
        if heat.get("min_kw"):
            on = [var(0.0, 0.0, 1.0, 1) for _ in range(n_h)]
            for h in range(n_h):
                con([(p[h], 1.0) for p in steps] + [(on[h], -heat["max_kw"])], -np.inf, 0.0)
                con([(p[h], 1.0) for p in steps] + [(on[h], -heat["min_kw"])], 0.0, np.inf)
                was = [(on[h - 1], -1.0)] if h else []
                con([(on[h], 1.0), (var(heat.get("start_cost", 0.0)), -1.0)] + was, -np.inf, 0.0 if h else float(bool(heat.get("running"))))
        cold = [cold_factor(t) for t in heat["tout"]]
        loss = [loss_rate(m, v) for v in (heat.get("wind") or [None] * n)]
        temp = [var(0.0, -50.0, 60.0) for _ in range(n)]
        # Bortaläget (away_plan.comfort): tmin får vara en lista per kvart, och target_from är kvarten då snittmålet börjar gälla.
        tmin = heat["tmin"] if isinstance(heat["tmin"], (list, tuple)) else [heat["tmin"]] * n
        wanted = temp[heat.get("target_from") or 0:]
        short = var(MEAN_PENALTY * len(wanted) * DT)
        con([(t, 1.0 / len(wanted)) for t in wanted] + [(short, 1.0)], heat["target"], np.inf)
        # Värme som ligger kvar i huset i slutet sparar uppvärmning senare; 80 % eftersom en del hinner läcka ut.
        # Bara upp till målet: att värma huset över målet i slutet har inget värde i sig.
        end = var(-0.8 * mid * kwh_per_degree(m), -50.0, heat["target"])
        con([(temp[-1], 1.0), (end, -1.0)], 0.0, np.inf)
        if heat.get("keep_end"):
            con([(temp[-1], 1.0), (var(MEAN_PENALTY * 24), 1.0)], heat["target"], np.inf)
        # Värme som redan är på väg ut ur golvet efter horisonten räknas inte; den syns i nästa plan.
        for i in range(n):
            fixed = DT * (loss[i] * heat["tout"][i] + m["s"] * pv[i] + m["d"])
            terms = [(temp[i], 1.0)]
            for g, lag in zip(m["g"], LAGS_H):
                k = i - lag * STEPS_H
                if k < 0:
                    fixed += DT * g * hist[need + k]
                else:
                    terms += [(p[hour[k]], -DT * g * cold[k] * cop) for p, cop in zip(steps, m["curve"])]
            keep = 1.0 - DT * loss[i]
            if i:
                terms.append((temp[i - 1], -keep))
            else:
                fixed += keep * heat["t0"]
            con(terms, fixed, fixed)
            con([(temp[i], 1.0), (var(COMFORT_PENALTY * DT), 1.0)], tmin[i], np.inf)
            con([(temp[i], 1.0), (var(COMFORT_PENALTY * DT), -1.0)], -np.inf, heat["tmax"])
            balance[i] += [(p[hour[i]], -1.0) for p in steps]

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
        h = float(sum(x[p[hour[i]]] for p in steps))
        bat = float(x[ch[i]] - x[dis[i]]) if battery else 0.0
        ev = {k: float(x[v[i]]) for k, v in ev_vars.items()}
        net = load[i] - pv[i] + h + bat + sum(ev.values())
        out.append({"heat_kw": round(h, 3), "battery_kw": round(bat, 3), "ev_kw": {k: round(v, 3) for k, v in ev.items()},
                    "grid_kw": round(net, 3), "soc_kwh": round(float(x[soc[i]]), 3) if battery else None,
                    "temp_c": round(float(x[temp[i]]), 2) if heat else None,
                    "cop": round(heat_kw(h, heat["tout"][i], heat["model"]["curve"]) / h, 1) if h > 0.05 else None,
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
