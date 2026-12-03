"""Month-to-date estimate under the Swedish government proposal KN2026/02195.

The same flat rate is what self-used solar is worth less (#606): the support is paid
on bought kWh only, up to the cap, and it is not a change to the hourly prices."""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import math
from time import monotonic
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import text

STOCKHOLM = ZoneInfo("Europe/Stockholm")
THRESHOLD = 1.50
COVERED_SHARE = 0.90
IMPORT_CAP_KWH = 5000
AREAS = ("SE1", "SE2", "SE3", "SE4")


def eligible_area(settings, now):
    month = now.astimezone(STOCKHOLM).date().replace(day=1)
    area = settings["area"]
    if settings["country"] != "SE" or area not in AREAS:
        return None
    if (month == date(2026, 10, 1) and area == "SE4") or month in (date(2026, 11, 1), date(2026, 12, 1)):
        return area
    return None


def month_to_date(now):
    month = now.astimezone(STOCKHOLM).date().replace(day=1)
    end = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return _midnight(month), end


def _midnight(day):
    return datetime.combine(day, time.min, STOCKHOLM).astimezone(timezone.utc)


@lru_cache(maxsize=368)
def _daily_spot(area, day):
    url = f"https://www.elprisetjustnu.se/api/v1/prices/{day:%Y/%m-%d}_{area}.json"
    response = requests.get(url, timeout=3, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError("Spot prices unavailable")
    intervals = sorted(
        (datetime.fromisoformat(row["time_start"]), datetime.fromisoformat(row["time_end"]), float(row["SEK_per_kWh"]))
        for row in response.json()
    )
    cursor = _midnight(day)
    day_end = _midnight(day + timedelta(days=1))
    for start, end, rate in intervals:
        if start != cursor or not start < end <= day_end or not math.isfinite(rate):
            raise ValueError("Incomplete spot price series")
        cursor = end
    if cursor != day_end:
        raise ValueError("Incomplete spot price series")
    return intervals


def spot_average(area, start, end):
    """Elapsed-time average from a complete, explicitly area-specific VAT-free series."""
    if area not in AREAS or end <= start:
        return None
    day = start.astimezone(STOCKHOLM).date()
    total = 0.0
    deadline = monotonic() + 12
    try:
        while _midnight(day) < end:
            if monotonic() >= deadline:
                return None
            for a, b, price in _daily_spot(area, day):
                seconds = (min(b, end) - max(a, start)).total_seconds()
                if seconds > 0:
                    total += price * seconds
            day += timedelta(days=1)
    except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError):
        return None
    avg = total / (end - start).total_seconds()
    return avg if math.isfinite(avg) else None


def grid_import(conn, start, end):
    """Measured import only, using the same minute-based power integration as Ekonomi."""
    kwh, count = conn.execute(text("""
        SELECT sum(watts) / 60000.0, count(*) FROM (
            SELECT avg(GREATEST(net_power, 0)) AS watts
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end
              AND net_power > CAST('-Infinity' AS numeric) AND net_power < CAST('Infinity' AS numeric)
            GROUP BY date_trunc('minute', timestamp)
        ) AS minute_import
    """), {"start": start, "end": end}).one()
    expected = (end - start).total_seconds() / 60
    return (float(kwh) if count else None), (count / expected if expected else 0)


def estimate_kr(avg, imported_kwh):
    if avg is None or imported_kwh is None:
        return None
    return round(max(0, avg - THRESHOLD) * COVERED_SHARE * min(imported_kwh, IMPORT_CAP_KWH), 2)


def month_eligible(settings, month):
    """True for a YYYY-MM where the proposal can apply in this installation's area."""
    area = settings.get("area")
    if settings.get("country") != "SE" or area not in AREAS or len(month) != 7:
        return False
    if month == "2026-10":
        return area == "SE4"
    return month in ("2026-11", "2026-12")


def month_window(month, now):
    """UTC start and end of a calendar month in Sweden. The current month stops at ``now``, to the minute."""
    y, m = int(month[:4]), int(month[5:7])
    start = _midnight(date(y, m, 1))
    end = _midnight(date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))
    if now is not None and now.astimezone(STOCKHOLM).date().replace(day=1) == date(y, m, 1):
        end = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return start, end


def foregone_support_kr(own_kwh, bought_kwh, rate_kr):
    """Kronor som egenanvänd el är värd mindre. Stödet betalas bara för köpt el under taket,
    så egenanvänd el som ryms där under ger inget stöd. Negativt eller noll. None när priset
    eller den köpta volymen saknas."""
    if rate_kr is None or own_kwh is None or bought_kwh is None:
        return None
    try:
        own, bought, rate = float(own_kwh), float(bought_kwh), float(rate_kr)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (own, bought, rate)):
        return None
    displaced = min(max(0.0, own), max(0.0, IMPORT_CAP_KWH - max(0.0, bought)))
    return round(-displaced * max(0.0, rate), 2)


def _days_in(start, end):
    day = start.astimezone(STOCKHOLM).date()
    days = []
    while _midnight(day) < end:
        days.append(day)
        day += timedelta(days=1)
    return days


def _load_days(area, days, budget_s):
    """Hämtar dygnens spotserie parallellt och väntar högst ``budget_s``. Ett dygn som inte
    hinner fram saknas i svaret; anropet väntar inte ut det."""
    found = {}
    if not days:
        return found
    pool = ThreadPoolExecutor(max_workers=min(12, len(days)))

    def fetch(day):
        return day, _daily_spot(area, day)

    try:
        pending = {pool.submit(fetch, day) for day in days}
        done, _pending = wait(pending, timeout=budget_s)
        for fut in done:
            if fut.cancelled() or fut.exception() is not None:
                continue
            day, intervals = fut.result()
            found[day] = intervals
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return found


def _average_from(loaded, start, end):
    total, day = 0.0, start.astimezone(STOCKHOLM).date()
    while _midnight(day) < end:
        intervals = loaded.get(day)
        if not intervals:
            return None
        for begin, stop, price in intervals:
            seconds = (min(stop, end) - max(begin, start)).total_seconds()
            if seconds > 0:
                total += price * seconds
        day += timedelta(days=1)
    seconds = (end - start).total_seconds()
    if seconds <= 0:
        return None
    avg = total / seconds
    return avg if math.isfinite(avg) else None


def rates_for(months, settings, now, budget_s=4.0):
    """kr/kWh för varje månad där stödet kan gälla. None när spotserien inte är komplett
    inom ``budget_s``. Tom dict när ingen månad är aktuell, och då görs inget nätanrop."""
    area = settings.get("area")
    eligible, seen = [], set()
    for month in months:
        if month in seen or not month_eligible(settings, month):
            continue
        seen.add(month)
        eligible.append(month)
    if not eligible:
        return {}
    windows = {}
    days, seen_days = [], set()
    for month in eligible:
        start, end = month_window(month, now)
        windows[month] = (start, end)
        if end <= start:
            continue
        for day in _days_in(start, end):
            if day not in seen_days:
                seen_days.add(day)
                days.append(day)
    loaded = _load_days(area, days, budget_s)
    out = {}
    for month, (start, end) in windows.items():
        avg = None if end <= start else _average_from(loaded, start, end)
        out[month] = None if avg is None else max(0.0, avg - THRESHOLD) * COVERED_SHARE
    return out
