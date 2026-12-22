"""Hemkomst från bortaläget (lokal utgåva): när uppvärmningen ska börja och vad som sparas. Ingen styrning här.

Starten räknas med husmodellen som lokal MPC lärt av husets egna mätvärden (lokal_mpc.fit_house), så att en trög
betongplatta får den tid den behöver. Utan modell räknas försiktigt med FALLBACK_C_PER_H. Marginalen är tilltagen med
flit: modellen är lärd nära vanlig innetemperatur, inte vid 15 °C.
"""
from datetime import datetime, timedelta

FALLBACK_C_PER_H = 0.1        # utan husmodell: tio timmar per grad
POWER_SHARE = 0.7             # av pumpens uppmätta högsta effekt; hårdare gång ger sämre COP och kan väcka elpatronen
MARGIN = 1.25
MARGIN_H = 6.0
MAX_H = 120.0
MAX_LIFT_C = 1.5              # börvärdet ligger högst så här mycket över innetemperaturen under uppvärmningen
MAX_DAYS = 365
STARTED = "away_recovery_for"      # overrides: hemkomsten som uppvärmningen har börjat för
START_AT = "away_recovery_start"   # overrides: beräknad start, visas i appen och på webben


def heatup_hours(indoor, target, outdoor=None, model=None, max_kw=None, wind=None):
    """Timmar från start tills huset nått target, med marginal. indoor None räknas som 15 °C."""
    indoor = 15.0 if indoor is None else float(indoor)
    gap = max(0.0, float(target) - indoor)
    raw = gap / FALLBACK_C_PER_H
    if gap and model and model.get("ok") and max_kw:
        import lokal_mpc as mpc
        tout = 0.0 if outdoor is None else float(outdoor)
        heat = mpc.heat_kw(POWER_SHARE * float(max_kw), tout, model.get("curve") or mpc.MEASURED_CURVE)
        t, raw, step = indoor, MAX_H, 0
        while step * mpc.DT < MAX_H:
            hours = step * mpc.DT
            t = mpc.step_temp(model, t, tout, [heat if hours >= lag else 0.0 for lag in mpc.LAGS_H], wind=wind)
            step += 1
            if t >= float(target) - 0.05:
                raw = step * mpc.DT
                break
    return min(MAX_H, raw * MARGIN + MARGIN_H)


def setpoint(indoor, target):
    """Börvärdet under uppvärmningen: följer innetemperaturen uppåt i stället för att hoppa flera grader på en gång."""
    if indoor is None:
        return float(target)
    return round(min(float(target), max(15.0, float(indoor)) + MAX_LIFT_C), 1)


def parse(value, now, tz):
    """Datum och tid från webben eller appen ('2027-01-03T16:00', husets tid) -> datetime med tidszon. None och tomt = inget
    datum. ValueError med text till användaren när det inte går att använda."""
    if value in (None, ""):
        return None
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        raise ValueError("Ogiltigt datum") from None
    at = at.replace(tzinfo=tz) if at.tzinfo is None else at.astimezone(tz)
    if at <= now:
        raise ValueError("Hemkomsten måste ligga framåt i tiden")
    if at > now + timedelta(days=MAX_DAYS):
        raise ValueError("Hemkomsten får ligga högst ett år fram")
    return at


def shown(cfg, overrides, tz, now=None):
    """Det webben och appen visar: hemkomst och beräknad start i husets tid, och om uppvärmningen pågår."""
    now, at = now or datetime.now(tz), cfg.get("away_return_date")
    if at is None:
        return {"away_return": None, "away_start": None, "away_recovering": False}
    at = at.replace(tzinfo=tz) if at.tzinfo is None else at.astimezone(tz)
    if at <= now:
        return {"away_return": None, "away_start": None, "away_recovering": False}
    away, start = bool(cfg.get("away_mode_enabled")), None
    for_at, _, start_at = str((overrides or {}).get(START_AT) or "").partition("|")
    if away and for_at == key(at):
        try:
            start = datetime.fromisoformat(start_at).astimezone(tz).strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            pass
    return {"away_return": at.strftime("%Y-%m-%dT%H:%M"), "away_start": start,
            "away_recovering": away and (overrides or {}).get(STARTED) == key(at)}


def key(at):
    """Samma text för samma tidpunkt oavsett tidszon."""
    return str(int(at.timestamp()))
