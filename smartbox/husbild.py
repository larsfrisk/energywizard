"""husbild.py - väder och "är bilen hemma" till husbilden på Översikt (lokal utgåva).

Motorn läser Home Assistant en gång i minuten och sparar ett litet läge i overrides ('husbild'). Webben läser bara det.
Ingen position sparas, bara om bilen är hemma eller inte. Styr ingenting.
"""
import json
import time

DEVICE = "husbild"
MAX_AGE_S = 2 * 3600          # äldre läge än så visas inte: hellre inget väder än gammalt
REWRITE_S = 20 * 60
_last = {"value": None, "at": 0.0}

# HA:s väderlägen -> (moln %, regn 0-3, snö 0-3, åska)
CONDITIONS = {
    "sunny": (5, 0, 0, 0), "clear-night": (5, 0, 0, 0), "partlycloudy": (50, 0, 0, 0), "cloudy": (100, 0, 0, 0),
    "fog": (100, 0, 0, 0), "rainy": (100, 2, 0, 0), "pouring": (100, 3, 0, 0), "snowy": (100, 0, 2, 0),
    "snowy-rainy": (100, 1, 1, 0), "hail": (100, 3, 0, 0), "lightning": (100, 0, 0, 1), "lightning-rainy": (100, 3, 0, 1),
}
_WIND = {"km/h": 1 / 3.6, "mph": 0.44704, "kn": 0.514444, "ft/s": 0.3048, "m/s": 1.0}


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def weather_from_ha(states):
    """Läget just nu ur en väderentitet, SMHI först. None när ingen svarar."""
    ids = sorted((e for e in states if e.startswith("weather.")), key=lambda e: ("smhi" not in e, e))
    for eid in ids:
        s = states[eid] or {}
        base, a = str(s.get("state") or ""), s.get("attributes") or {}
        windy = base in ("windy", "windy-variant")
        if base not in CONDITIONS and not windy:
            continue
        clouds, rain, snow, thunder = CONDITIONS.get(base, (30 if base == "windy" else 60, 0, 0, 0))
        cover = _num(a.get("cloud_coverage"))
        if cover is not None and not (rain or snow or thunder):
            clouds = cover
        wind = _num(a.get("wind_speed"))
        return {"clouds": round(clouds), "rain": rain, "snow": snow, "thunder": bool(thunder),
                "wind": None if wind is None else round(wind * _WIND.get(a.get("wind_speed_unit"), 1.0), 1),
                "temp": _num(a.get("temperature"))}
    return None


def weather_from_forecast(row):
    """Reserv: EW:s egen timprognos. row: (moln %, vind m/s, temp, nederbördskategori, snö cm, åska %)."""
    if not row:
        return None
    clouds, wind, temp, category, snow_cm, thunder = (_num(v) for v in row)
    if clouds is None:
        return None
    snow = 0 if not snow_cm or snow_cm <= 0 else 1 if snow_cm < 0.3 else 2 if snow_cm < 1.5 else 3
    rain = 2 if category == 3 else 0
    return {"clouds": 100 if snow or rain else round(clouds), "rain": rain, "snow": snow, "thunder": bool(thunder and thunder >= 50),
            "wind": wind, "temp": temp}


def car_home(car, states, before=None):
    """Är bilen hemma? True/False, eller det senast kända läget när platsen är okänd (bilen sover). None = vet inte."""
    configured = (car.get("entities") or {}).get("tracker")
    if configured:
        ids = [configured]
    else:                          # bilens GPS-spårare hittas på namnet
        words = [w for w in (str(car.get("id") or "").lower(), str(car.get("name") or "").lower().split(" ")[0]) if len(w) > 2]
        ids = sorted(e for e, s in states.items() if e.startswith("device_tracker.") and "route" not in e
                     and ((s or {}).get("attributes") or {}).get("source_type") == "gps"
                     and any(w in e.lower() for w in words))
    for eid in ids:
        state = str((states.get(eid) or {}).get("state") or "").lower()
        if state in ("", "unknown", "unavailable", "none"):
            continue
        return state == "home"
    return before


def build(states, cars, before, *, forecast=None, outdoor=None, elevation=None, snow_on_panels=False, extra=None):
    """Hela läget som en dict. before: förra läget (för bilar vars plats är okänd just nu)."""
    wx = weather_from_ha(states) or weather_from_forecast(forecast)
    if wx:
        own = _num(outdoor)
        if own is not None:
            wx["temp"] = own       # husets egen givare går före väderprognosen
        if wx["temp"] is not None:
            wx["temp"] = round(wx["temp"], 1)
        wx["night"] = elevation is not None and elevation < -0.8
        wx["panel_snow"] = bool(snow_on_panels)
    old = (before or {}).get("home") or {}
    home = {str(c["id"]): car_home(c, states, old.get(str(c["id"]))) for c in cars or [] if c.get("id")}
    out = {"wx": wx, "home": {k: v for k, v in home.items() if v is not None}}
    if extra:                      # det andra batteriet (extra_battery.py), ritas bredvid huset
        out["battery2"] = {"label": extra["label"], "w": round(extra["w"]), "soc": None if extra["soc"] is None else round(extra["soc"])}
    return out


def tick(states, cars, *, write, read=None, now_s=None, **facts):
    """Motorn, en gång i minuten. Skriver bara när något ändrats, eller var 20:e minut så att läget inte blir gammalt."""
    now_s = time.time() if now_s is None else now_s
    if _last["value"] is None and read:
        try:
            _last["value"] = {k: v for k, v in (json.loads(read() or "{}") or {}).items() if k != "at"}
        except (TypeError, ValueError):
            pass
    value = build(states, cars, _last["value"], **facts)
    if value == _last["value"] and now_s - _last["at"] < REWRITE_S:
        return False
    write(json.dumps({**value, "at": round(now_s)}, ensure_ascii=False))
    _last.update(value=value, at=now_s)
    return True


def read(conn, now_s=None):
    """Webben: senaste läget, eller None när det saknas eller är för gammalt."""
    from sqlalchemy import text
    try:
        raw = conn.execute(text("SELECT mode FROM overrides WHERE device = :d"), {"d": DEVICE}).scalar()
        value = json.loads(raw or "null")
    except Exception:
        return None
    if not isinstance(value, dict) or (time.time() if now_s is None else now_s) - (_num(value.get("at")) or 0) > MAX_AGE_S:
        return None
    return {"wx": value.get("wx"), "home": value.get("home") or {}, "battery2": value.get("battery2")}
