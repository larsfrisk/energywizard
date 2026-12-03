"""Årets elförbrukning (#603).

Energin räknas på samma sätt som historiken: varje effektsampel gånger tiden till nästa
sampel, högst fem minuter, så ett avbrott inte blir timmar på samma effekt. En månad
utan sampel saknas. Den räknas inte som noll.

Prognosen för resten av året jämför årets färdiga månader med samma månader tidigare år.
Varje tidigare år ger ett utfall. Lägsta och högsta är spannet. Saknas en månad i ett
tidigare år hoppas det året över, i stället för att saknaden blir noll.

Månader inskrivna från fakturorna fyller tiden innan mätningen. Ett ifyllt fält går före
mätningen. En tom cell lämnar mätningen orörd och blir inte noll. Prognosen är uppskattningen.
"""
import csv
import io
import re
from datetime import datetime

from sqlalchemy import text

from local_sql import local_sql

from energy_history import SWE, _HOUSE, _OK

_DT = "LEAST(COALESCE(EXTRACT(EPOCH FROM lead(timestamp) OVER (ORDER BY timestamp) - timestamp), 60), 300)"
_MONTH = "date_trunc('month', timestamp AT TIME ZONE __EW_TIMEZONE__)"      # installationens tidszon (local_sql), inte en fast
_PARTS = ("ev", "pump", "spa", "other")
CSV_COLUMNS = ["manad", "anvant_kwh", "kopt_kwh", "elbil_kwh", "varmepump_kwh", "varmvatten_kwh", "spabad_kwh", "ovrigt_kwh"]
_REQUIRED = CSV_COLUMNS[:3]
_OPTIONAL = CSV_COLUMNS[3:]
_PART_COLUMNS = {"elbil_kwh": "ev", "varmepump_kwh": "pump", "spabad_kwh": "spa", "ovrigt_kwh": "other"}
MAX_HISTORY = 600
_MAX_KWH = 100_000
_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_ALIASES = {
    "month": "manad", "månad": "manad",
    "använt_kwh": "anvant_kwh", "anvand_kwh": "anvant_kwh", "förbrukning_kwh": "anvant_kwh", "forbrukning_kwh": "anvant_kwh",
    "köpt_kwh": "kopt_kwh",
    "ev_kwh": "elbil_kwh", "elbil": "elbil_kwh",
    "värmepump_kwh": "varmepump_kwh", "pump_kwh": "varmepump_kwh",
    "varmvatten": "varmvatten_kwh", "hot_water_kwh": "varmvatten_kwh",
    "spa_kwh": "spabad_kwh", "spabad": "spabad_kwh",
    "övrigt_kwh": "ovrigt_kwh", "other_kwh": "ovrigt_kwh", "ovrigt": "ovrigt_kwh",
}


def _kwh(value):
    if value is None:
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return round(number, 1)


def _cell_number(raw):
    """Tom cell är None. Ogiltig text är False, så den inte blir noll."""
    if raw is None:
        return None
    text_in = str(raw).strip().replace("\xa0", "").replace(" ", "").replace("−", "-")
    if not text_in:
        return None
    if text_in.count(",") == 1 and "." not in text_in:
        text_in = text_in.replace(",", ".")
    try:
        return float(text_in)
    except ValueError:
        return False


def _stored_rows(history):
    """Rader som kan läggas in. Trasiga rader och tomma fält hoppas över."""
    out = []
    for row in history or []:
        if not isinstance(row, dict):
            continue
        month = str(row.get("manad") or "").strip()
        if not _MONTH_RE.match(month):
            continue
        item = {"manad": month}
        for column in CSV_COLUMNS[1:]:
            if column not in row or row[column] is None or row[column] is False:
                continue
            number = _kwh(row[column])
            if number is None or number < 0 or number > _MAX_KWH:
                continue
            item[column] = number
        if len(item) > 1:
            out.append(item)
    return out


def parse_history_csv(text_in):
    """CSV-text (semikolon, komma eller tabb; decimalkomma går bra) -> (rader, fel).

    Rubrikerna avgör kolumnerna. manad, anvant_kwh och kopt_kwh måste finnas som rubriker.
    En tom cell lämnas ute och blir inte noll. Minst ett tal krävs på raden. Felaktiga rader
    tas inte med, och felet nämner radnumret.
    """
    text_in = (text_in or "").lstrip("\ufeff")
    lines = [ln for ln in text_in.splitlines() if ln.strip()]
    if not lines:
        return [], ["Filen är tom"]
    head = lines[0]
    delim = max((";", "\t", ","), key=head.count)
    if head.count(delim) == 0:
        return [], ["Hittar inga kolumner. Använd mallens rubriker, åtskilda med semikolon"]
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)
    header = [_ALIASES.get(name.strip().lower(), name.strip().lower()) for name in next(reader)]
    missing = [column for column in _REQUIRED if column not in header]
    if missing:
        return [], ["Saknar kolumn: " + ", ".join(missing)]
    known = [column for column in CSV_COLUMNS if column in header]
    rows, errors, seen = [], [], set()
    for number, cells in enumerate(reader, start=2):
        record = dict(zip(header, cells))
        month = (record.get("manad") or "").strip()
        if not _MONTH_RE.match(month):
            errors.append(f"Rad {number}: månaden '{month}' ska skrivas ÅÅÅÅ-MM, t.ex. 2024-01")
            continue
        values, bad = {}, None
        for column in known:
            if column == "manad":
                continue
            parsed = _cell_number(record.get(column))
            if parsed is False or (parsed is not None and (parsed < 0 or parsed > _MAX_KWH)):
                bad = column
                break
            if parsed is not None:
                values[column] = round(parsed, 1)
        if bad:
            errors.append(f"Rad {number} ({month}): '{bad}' ska vara noll eller mer, högst {_MAX_KWH:g} kWh")
            continue
        if not values:
            errors.append(f"Rad {number} ({month}): skriv minst ett tal. En tom cell lämnas tom, den blir inte noll")
            continue
        part_sum = sum(values[column] for column in _OPTIONAL if column in values)
        if "anvant_kwh" in values and part_sum > values["anvant_kwh"] * 1.02 + 1:
            errors.append(
                f"Rad {number} ({month}): delarna ({part_sum:g} kWh) är mer än använd el ({values['anvant_kwh']:g} kWh)")
            continue
        if month in seen:
            errors.append(f"Rad {number}: månaden {month} finns två gånger, den sista gäller")
        seen.add(month)
        rows = [row for row in rows if row["manad"] != month]
        rows.append({"manad": month, **values})
    rows.sort(key=lambda row: row["manad"])
    return rows, errors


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


def winters(monthly, year, sources=None):
    """November–mars som slutar i year och året innan. En saknad månad är null."""
    sources = sources or {}
    out = []
    for end_year in (year, year - 1):
        keys = ((end_year - 1, 11), (end_year - 1, 12), (end_year, 1), (end_year, 2), (end_year, 3))
        months = [{"year": y, "month": m, "used_kwh": _kwh(monthly.get((y, m))), "source": sources.get((y, m))}
                  for y, m in keys]
        if any(item["used_kwh"] is not None for item in months):
            out.append({"label": f"{end_year - 1}/{end_year % 100:02d}", "months": months})
    return out


def _measured_before(used, bought, part_maps):
    found = {}
    keys = set(used) | set(bought)
    for name in _PARTS:
        keys |= set(part_maps[name])
    for key in keys:
        names = set()
        if key in used:
            names.add("used")
        if key in bought:
            names.add("bought")
        for name in _PARTS:
            if key in part_maps[name]:
                names.add(name)
        found[key] = names
    return found


def _overlay_history(used, bought, part_maps, history):
    """Ifyllda fält skriver över mätningen. Tomma fält rör den inte. Varmvatten finns bara inskrivet."""
    hot = {}
    touched = {}
    for row in _stored_rows(history):
        year_text, month_text = row["manad"].split("-")
        key = (int(year_text), int(month_text))
        entered = touched.setdefault(key, set())
        if "anvant_kwh" in row:
            used[key] = row["anvant_kwh"]
            entered.add("used")
        if "kopt_kwh" in row:
            bought[key] = row["kopt_kwh"]
            entered.add("bought")
        for column, name in _PART_COLUMNS.items():
            if column in row:
                part_maps[name][key] = row[column]
                entered.add(name)
        if "varmvatten_kwh" in row:
            hot[key] = row["varmvatten_kwh"]
            entered.add("hot_water")
    return hot, touched


def _source(measured, entered):
    if measured and entered:
        return "mixed"
    if entered:
        return "entered"
    if measured:
        return "measured"
    return None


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


def assemble(meter, parts, year, now, history=None):
    """Bygger svaret ur månadsraderna. meter: (månad, använd, köpt). parts: (månad, elbil, pump, spa, övrigt).

    history är inskrivna månader. De fyller luckor och skriver över fält som har ett tal.
    source är measured, entered eller mixed. Saknas båda är den null. Prognosen räknas på
    den sammanslagna användningen, så ett tidigare år som bara finns inskrivet kan bära den.
    """
    now = now.astimezone(SWE)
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
    measured = _measured_before(used, bought, part_maps)
    hot, touched = _overlay_history(used, bought, part_maps, history)
    sources = {}
    for key in set(measured) | set(touched):
        source = _source(measured.get(key), touched.get(key))
        if source:
            sources[key] = source
    months = []
    for month in range(1, 13):
        key = (year, month)
        present = (key in used or key in bought or key in hot
                   or any(key in part_maps[name] for name in _PARTS))
        row = {"month": month, "used_kwh": None, "bought_kwh": None,
               **{f"{name}_kwh": None for name in _PARTS}, "hot_water_kwh": None, "source": None}
        if not present:
            months.append(row)
            continue
        row.update({
            "used_kwh": used.get(key),
            "bought_kwh": bought.get(key),
            **{f"{name}_kwh": part_maps[name].get(key) for name in _PARTS},
            "hot_water_kwh": hot.get(key),
            "source": sources.get(key),
        })
        months.append(row)
    def year_sum(source):
        present = [source[key] for key in ((year, month) for month in range(1, 13)) if key in source]
        return round(sum(present), 1) if present else None
    parts_out = {f"{name}_kwh": year_sum(part_maps[name]) for name in _PARTS}
    parts_out["hot_water_kwh"] = year_sum(hot)
    years = sorted({key[0] for key in used} | {key[0] for key in touched} | {year})
    return {
        "ok": True,
        "year": year,
        "years": years,
        "used_kwh": year_sum(used),
        "bought_kwh": year_sum(bought),
        "parts": parts_out,
        "months": months,
        "forecast": forecast_span(used, year, now),
        "winters": winters(used, year, sources),
    }


def load(conn, year, now=None, history=None):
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
    return assemble(meter, parts, year, now, history)
