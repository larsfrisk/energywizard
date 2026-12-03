"""Month-to-date estimate under the Swedish government proposal KN2026/02195.

The same flat rate is what a saved kWh is worth less when heat or the spa gives up
comfort (#606). It is not a change to which hours the schedule calls cheap."""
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


def rate_from_average(avg):
    """kr/kWh the support pays on bought electricity. None when the average is unknown.
    Zero when the month is at or under the threshold."""
    if avg is None:
        return None
    try:
        avg = float(avg)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(avg):
        return None
    return max(0.0, avg - THRESHOLD) * COVERED_SHARE


def comfort_setpoint(comfort_c, saving_c, price, rate):
    """Setpoint once this hour has already been chosen.

    ``comfort_c`` is the temperature when comfort wins. ``saving_c`` is how far it
    may fall to save electricity. The caller picked the hour from the raw hourly
    prices; this only changes how far comfort yields. The support pays ``rate``
    kr on every bought kWh, so a saved kWh is worth that much less and the drop
    shrinks by ``rate / price``. No usable rate, or a missing price, leaves
    ``saving_c``.
    """
    try:
        comfort, saving = float(comfort_c), float(saving_c)
    except (TypeError, ValueError):
        return saving_c
    if not (math.isfinite(comfort) and math.isfinite(saving)):
        return saving_c
    drop = comfort - saving
    if drop <= 0 or rate is None or price is None:
        return saving
    try:
        price_f, rate_f = float(price), float(rate)
    except (TypeError, ValueError):
        return saving
    if not (math.isfinite(price_f) and math.isfinite(rate_f)) or rate_f <= 0 or price_f <= 0:
        return saving
    kept = max(0.0, price_f - rate_f) / price_f
    return round(comfort - drop * kept, 1)


_rate_cache = {}


def cached_rate(settings, now, ttl_s=1800, average=None):
    """kr/kWh for the month ``now`` falls in, or None when the support cannot apply
    or the spot series is missing. A known rate is reused for ``ttl_s`` seconds.
    A miss is reused for ten minutes so the control loop does not wait on the
    network every minute."""
    area = eligible_area(settings, now)
    if area is None:
        return None
    month = now.astimezone(STOCKHOLM).date().replace(day=1)
    key = (area, month)
    hit = _rate_cache.get(key)
    now_m = monotonic()
    if hit and now_m - hit[0] < hit[2]:
        return hit[1]
    start, end = month_to_date(now)
    try:
        avg = (average or spot_average)(area, start, end)
    except Exception:
        avg = None
    rate = rate_from_average(avg)
    _rate_cache[key] = (now_m, rate, ttl_s if rate is not None else min(600.0, float(ttl_s)))
    return rate
