"""Årets elförbrukning (#603).

Energin räknas på samma sätt som historiken: varje effektsampel gånger tiden till nästa
sampel, högst fem minuter, så ett avbrott inte blir timmar på samma effekt. En månad
utan sampel saknas. Den räknas inte som noll.

Prognosen för resten av året jämför årets färdiga månader med samma månader tidigare år.
Varje tidigare år ger ett utfall. Lägsta och högsta är spannet. Saknas en månad i ett
tidigare år hoppas det året över, i stället för att saknaden blir noll.

Köpt el och kostnad per del (elbil, värmepump, spabad, varmvatten, övrigt) följer samma
minuter: den minutens andel av husets el som köptes, gånger vad en köpt kWh kostade då.
En minut utan pris lämnar kostnaden tom. Pris noll är ett riktigt pris. Varmvatten kommer
från sin egen mätare och tas ur övrigt, så det inte räknas två gånger.
"""
from datetime import datetime

from sqlalchemy import text

from local_sql import local_sql

from energy_history import SWE, _HOUSE, _OK

_DT = "LEAST(COALESCE(EXTRACT(EPOCH FROM lead(timestamp) OVER (ORDER BY timestamp) - timestamp), 60), 300)"
_MONTH = "date_trunc('month', timestamp AT TIME ZONE __EW_TIMEZONE__)"      # installationens tidszon (local_sql), inte en fast
_PARTS = ("ev", "pump", "spa", "other")
_COST_PARTS = ("ev", "pump", "spa", "hot_water", "other")
_KNOWN = 0.95


def _kwh(value):
    if value is None:
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return round(number, 1)


def forecast_span(monthly, year, now):
    """Spann för hela årets förbrukning (kWh), eller None när underlaget inte räcker.

    monthly: {(år, månad): kWh} för månader som har mätning. now avgör vilken månad som
    fortfarande pågår. Skalan tas från de färdiga månader som finns både i år och i det
    tidigare året. En månad som saknas i det tidigare året gör att det året hoppas över,
    så saknaden inte blir noll. Den pågående månadens återstod är det som fattas upp till
    den skalade helamånaden, aldrig ett negativt tillägg.
    """
    now = now.astimezone(SWE)
    if now.year != year or (year, now.month) not in monthly:
        return None
    completed = [month for month in range(1, now.month) if (year, month) in monthly]
    if not completed:
        return None
    future = list(range(now.month + 1, 13))
    measured_current = monthly[(year, now.month)]
    measured_completed = sum(monthly[(year, month)] for month in completed)
    estimates = []
    for prior in sorted({y for (y, _month) in monthly if y < year}):
        if any((prior, month) not in monthly for month in completed + future):
            continue
        prior_completed = sum(monthly[(prior, month)] for month in completed)
        if prior_completed <= 0:
            continue
        scale = measured_completed / prior_completed
        prior_future = sum(monthly[(prior, month)] for month in future)
        prior_current = monthly.get((prior, now.month))
        rest = 0.0 if prior_current is None else max(0.0, prior_current * scale - measured_current)
        estimates.append(measured_completed + measured_current + prior_future * scale + rest)
    if not estimates:
        return None
    return {"low": round(min(estimates), 1), "high": round(max(estimates), 1), "years": len(estimates)}


def winters(monthly, year):
    """November–mars som slutar i year och året innan. En saknad månad är null."""
    out = []
    for end_year in (year, year - 1):
        keys = ((end_year - 1, 11), (end_year - 1, 12), (end_year, 1), (end_year, 2), (end_year, 3))
        months = [{"year": y, "month": m, "used_kwh": _kwh(monthly.get((y, m)))} for y, m in keys]
        if any(item["used_kwh"] is not None for item in months):
            out.append({"label": f"{end_year - 1}/{end_year % 100:02d}", "months": months})
    return out


def split_hot_water(other_w, hot_w):
    """Varmvatten med egen mätare tas ur övrigt. Saknas mätvärdet lämnas övrigt orört.
    Övrigt går inte under noll. Visar mätaren mer än övrigt syns det ändå, så effekten inte försvinner."""
    if hot_w is None:
        return other_w, None
    hot = max(0.0, float(hot_w))
    if other_w is None:
        return None, hot
    return max(0.0, float(other_w) - hot), hot


def grid_fraction(used_w, bought_w):
    """Andel av den minuten som köptes. Köpt el över husets användning blir inte mer än hela."""
    used = 0.0 if used_w is None else max(0.0, float(used_w))
    bought = 0.0 if bought_w is None else max(0.0, float(bought_w))
    if used <= 0 or bought <= 0:
        return 0.0
    return min(1.0, bought / used)


def finish_part(ws, known_ws, bought_ws, cost, unpriced_ws, seen):
    """Wattsekunder till kWh, köpt kWh och kr. Saknas delen är svaret None, inte noll.
    Köpt el och kostnad kräver att nästan hela energin har en sensorad. En minut som
    köpte el utan pris lämnar kostnaden tom. Pris noll ger kostnaden noll."""
    if not seen:
        return None
    ws = float(ws or 0)
    kwh = round(ws / 3.6e6, 1)
    if ws <= 0:
        return {"kwh": 0.0, "bought_kwh": 0.0, "cost_kr": 0.0}
    if float(known_ws or 0) < _KNOWN * ws:
        return {"kwh": kwh, "bought_kwh": None, "cost_kr": None}
    bought = round((float(bought_ws or 0) + float(unpriced_ws or 0)) / 3.6e6, 1)
    if float(unpriced_ws or 0) > 0:
        return {"kwh": kwh, "bought_kwh": bought, "cost_kr": None}
    return {"kwh": kwh, "bought_kwh": bought, "cost_kr": round(float(cost or 0) / 3.6e6, 2)}


def value_samples(samples):
    """Minuter till månadens köpta el och kostnad per del.

    Varje sampel: month (år, månad), dt i sekunder, used_w, bought_w, price (kr/kWh eller
    None), sensor (True när en sensorad finns), ev, pump, spa, other, hot_water. Effekt
    None betyder att delen inte mättes den minuten."""
    buckets = {}
    for sample in samples:
        dt = float(sample.get("dt") or 0)
        if dt <= 0:
            continue
        other, hot = split_hot_water(sample.get("other"), sample.get("hot_water"))
        watts = {"ev": sample.get("ev"), "pump": sample.get("pump"), "spa": sample.get("spa"),
                 "hot_water": hot, "other": other}
        known = bool(sample.get("sensor"))
        price = sample.get("price")
        frac = grid_fraction(sample.get("used_w"), sample.get("bought_w")) if known else 0.0
        for name, power in watts.items():
            if power is None:
                continue
            ws = max(0.0, float(power)) * dt
            bucket = buckets.setdefault((sample["month"], name), [0.0, 0.0, 0.0, 0.0, 0.0])
            bucket[0] += ws
            if not known:
                continue
            bucket[1] += ws
            if price is None:
                if frac > 0:
                    bucket[4] += ws * frac
            else:
                bucket[2] += ws * frac
                bucket[3] += ws * frac * float(price)
    out = {}
    for (month, name), (ws, known_ws, bought_ws, cost, unpriced) in buckets.items():
        out.setdefault(month, {})[name] = finish_part(ws, known_ws, bought_ws, cost, unpriced, True)
    return out


def _money_total(valued, year, name, field, kwh_map):
    """Årssumma. En månad med energi men utan belopp gör hela året tomt, så luckan inte blir en för låg summa."""
    total = 0.0
    any_value = False
    for month in range(1, 13):
        kwh = kwh_map.get((year, month))
        entry = (valued.get((year, month)) or {}).get(name) if valued else None
        if kwh is None and (entry is None or not entry.get("kwh")):
            continue
        if entry is None or entry.get(field) is None:
            return None
        total += entry[field]
        any_value = True
    if not any_value:
        return None
    return round(total, 2 if field == "cost_kr" else 1)


def _rows(conn, sql, start, end):
    return conn.execute(text(local_sql(sql)), {"start": start, "end": end}).fetchall()


def _meter_sql():
    return f"""
        WITH s AS (
            SELECT timestamp, GREATEST({_HOUSE}, 0) AS used, GREATEST(net_power, 0) AS bought, {_DT} AS dt
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end AND {_OK}
        )
        SELECT {_MONTH} AS month, sum(used * dt) / 3.6e6, sum(bought * dt) / 3.6e6
        FROM s GROUP BY 1 ORDER BY 1"""


def _parts_sql():
    finite = " AND ".join(
        f"({name} IS NULL OR {name}::float8 NOT IN ('Infinity','-Infinity','NaN'))"
        for name in ("ev_w", "pump_w", "spa_w", "unexplained_w"))
    return f"""
        WITH s AS (
            SELECT timestamp, ev_w, pump_w, spa_w, unexplained_w, {_DT} AS dt
            FROM load_breakdown
            WHERE timestamp >= :start AND timestamp < :end AND {finite}
        )
        SELECT {_MONTH} AS month,
               CASE WHEN count(ev_w) = 0 THEN NULL ELSE sum(GREATEST(ev_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(pump_w) = 0 THEN NULL ELSE sum(GREATEST(pump_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(spa_w) = 0 THEN NULL ELSE sum(GREATEST(spa_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(unexplained_w) = 0 THEN NULL ELSE sum(GREATEST(unexplained_w, 0) * dt) / 3.6e6 END
        FROM s GROUP BY 1 ORDER BY 1"""


def _month_key(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        local = value.astimezone(SWE) if value.tzinfo else value.replace(tzinfo=SWE)
        return local.year, local.month
    return value.year, value.month


def _apply_hot_water(part_maps, valued, year):
    """Byter ut övrigt mot övrigt utan varmvatten de månader varmvatten är mätt."""
    hot_map = {}
    if not valued:
        return hot_map
    for month in range(1, 13):
        key = (year, month)
        cell = valued.get(key) or {}
        hot = cell.get("hot_water")
        if not hot or hot.get("kwh") is None:
            continue
        hot_map[key] = hot["kwh"]
        other = cell.get("other")
        if other and other.get("kwh") is not None:
            part_maps["other"][key] = other["kwh"]
    return hot_map


def _month_costs(valued, key):
    cell = valued.get(key) or {}
    return {name: {"bought_kwh": entry.get("bought_kwh"), "cost_kr": entry.get("cost_kr")}
            for name in _COST_PARTS if (entry := cell.get(name))}


def assemble(meter, parts, year, now, valued=None):
    """Bygger svaret ur månadsraderna. meter: (månad, använd, köpt). parts: (månad, elbil, pump, spa, övrigt).
    valued är value_samples: köpt el, kostnad och varmvatten per månad. Utan den saknas de, de blir inte noll."""
    now = now.astimezone(SWE)
    valued = valued or {}
    used = {}
    bought = {}
    for row in meter:
        key = _month_key(row[0])
        if key is None:
            continue
        if _kwh(row[1]) is not None:
            used[key] = _kwh(row[1])
        if _kwh(row[2]) is not None:
            bought[key] = _kwh(row[2])
    part_maps = {name: {} for name in _PARTS}
    for row in parts:
        key = _month_key(row[0])
        if key is None:
            continue
        for index, name in enumerate(_PARTS):
            value = _kwh(row[index + 1])
            if value is not None:
                part_maps[name][key] = value
    hot_map = _apply_hot_water(part_maps, valued, year)
    months = []
    for month in range(1, 13):
        key = (year, month)
        costs = _month_costs(valued, key)
        if (key not in used and key not in bought and key not in hot_map
                and not any(key in part_maps[name] for name in _PARTS)):
            months.append({"month": month, "used_kwh": None, "bought_kwh": None,
                           **{f"{name}_kwh": None for name in _PARTS}, "hot_water_kwh": None, "costs": {}})
            continue
        months.append({
            "month": month,
            "used_kwh": used.get(key),
            "bought_kwh": bought.get(key),
            **{f"{name}_kwh": part_maps[name].get(key) for name in _PARTS},
            "hot_water_kwh": hot_map.get(key),
            "costs": costs,
        })
    def year_sum(source):
        present = [source[key] for key in ((year, month) for month in range(1, 13)) if key in source]
        return round(sum(present), 1) if present else None
    kwh_maps = {**part_maps, "hot_water": hot_map}
    years = sorted({key[0] for key in used} | {year})
    return {
        "ok": True,
        "year": year,
        "years": years,
        "used_kwh": year_sum(used),
        "bought_kwh": year_sum(bought),
        "parts": {
            **{f"{name}_kwh": year_sum(part_maps[name]) for name in _PARTS},
            "hot_water_kwh": year_sum(hot_map),
            "costs": {name: {"bought_kwh": _money_total(valued, year, name, "bought_kwh", kwh_maps[name]),
                             "cost_kr": _money_total(valued, year, name, "cost_kr", kwh_maps[name])}
                      for name in _COST_PARTS},
        },
        "months": months,
        "forecast": forecast_span(used, year, now),
        "winters": winters(used, year),
    }


def _valued_sql():
    """Köpt el och kostnad per del, plus varmvatten ur sin egen mätare. Samma formel som value_samples."""
    import nordpool
    buy = nordpool.sql_buy_cost_expr("sl.price", "lb.timestamp")
    finite = " AND ".join(
        f"({name} IS NULL OR {name}::float8 NOT IN ('Infinity','-Infinity','NaN'))"
        for name in ("ev_w", "pump_w", "spa_w", "unexplained_w"))
    month = "date_trunc('month', lb.timestamp AT TIME ZONE __EW_TIMEZONE__)"
    selects = []
    for part, expr in (("ev", "ev_w"), ("pump", "pump_w"), ("spa", "spa_w"),
                       ("other", "other_w"), ("hot_water", "hot_w")):
        power = f"GREATEST({expr}, 0)"
        selects.append(f"""
            SELECT month, '{part}' AS part,
                   sum({power} * dt) FILTER (WHERE {expr} IS NOT NULL),
                   sum({power} * dt) FILTER (WHERE {expr} IS NOT NULL AND known),
                   sum({power} * dt * frac) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NOT NULL),
                   sum({power} * dt * frac * buy) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NOT NULL),
                   sum({power} * dt * frac) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NULL AND frac > 0),
                   count({expr})
            FROM j GROUP BY 1""")
    union = " UNION ALL ".join(selects)
    return f"""
        WITH lb AS (
            SELECT timestamp, ev_w, pump_w, spa_w, unexplained_w, {_DT} AS dt
            FROM load_breakdown
            WHERE timestamp >= :start AND timestamp < :end AND {finite}
        ),
        sl AS (
            SELECT date_trunc('minute', timestamp) AS minute,
                   avg(price) FILTER (WHERE price IS NOT NULL) AS price,
                   avg(GREATEST({_HOUSE}, 0)) AS used,
                   avg(GREATEST(net_power, 0)) AS bought,
                   avg(hot_water_power_w) FILTER (
                       WHERE hot_water_power_w IS NOT NULL
                         AND hot_water_power_w::float8 NOT IN ('Infinity','-Infinity','NaN')) AS hot
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end AND {_OK}
            GROUP BY 1
        ),
        j AS (
            SELECT {month} AS month, lb.dt, lb.ev_w, lb.pump_w, lb.spa_w,
                   CASE WHEN sl.hot IS NULL THEN lb.unexplained_w
                        WHEN lb.unexplained_w IS NULL THEN NULL
                        ELSE GREATEST(GREATEST(lb.unexplained_w, 0) - GREATEST(sl.hot, 0), 0) END AS other_w,
                   CASE WHEN sl.hot IS NULL THEN NULL ELSE GREATEST(sl.hot, 0) END AS hot_w,
                   (sl.minute IS NOT NULL) AS known,
                   CASE WHEN sl.used > 0 AND sl.bought > 0 THEN LEAST(1.0, sl.bought / sl.used) ELSE 0 END AS frac,
                   sl.price AS price,
                   ({buy}) AS buy
            FROM lb
            LEFT JOIN sl ON sl.minute = date_trunc('minute', lb.timestamp)
        )
        SELECT * FROM ({union}) q ORDER BY 1, 2"""


def _valued(conn, start, end):
    out = {}
    for row in _rows(conn, _valued_sql(), start, end):
        key = _month_key(row[0])
        if key is None or not int(row[7] or 0):
            continue
        out.setdefault(key, {})[row[1]] = finish_part(
            row[2], row[3], row[4], row[5], row[6], True)
    return out


def load(conn, year, now=None):
    now = (now or datetime.now(SWE)).astimezone(SWE)
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = now.year
    if year < 2000 or year > now.year:
        year = now.year
    start = datetime(max(year - 4, 2000), 1, 1, tzinfo=SWE)
    end = min(datetime(year + 1, 1, 1, tzinfo=SWE), now)
    try:
        meter = _rows(conn, _meter_sql(), start, end)
    except Exception:
        meter = []
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        parts = _rows(conn, _parts_sql(), start, end)
    except Exception:
        parts = []
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        valued = _valued(conn, start, end)
    except Exception:
        valued = {}
        try:
            conn.rollback()
        except Exception:
            pass
    return assemble(meter, parts, year, now, valued)
