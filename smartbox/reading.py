"""Läsningsinvarianten (#800): misslyckad läsning utelämnas, aldrig 0.

En givare som inte svarar, svarar "unavailable" eller svarar med ett
implausibelt värde (fel enhet, sentinel som 32767, fryst register) är
SAKNAD data - inte 0 W, 0 °C eller 0 %. Nedströms (planering, ekonomi,
grafer) tolkas 0 som ett verkligt värde, så saknat ska vara None hela
vägen tills en konsument uttryckligen väljer ett säkert antagande.

plausible() är den gemensamma kontrollen vid läsgränsen:
  - None in -> None ut, tyst (saknad är redan markerad av läsaren).
  - Ändligt tal inom [lo, hi] -> float(värdet).
  - Allt annat (bool, text, NaN/inf, utanför intervallet) -> None och en
    loggrad. Loggen stryps per givarnamn (standard 1/timme) så en trasig
    givare i 10-sekundersloopen inte fyller loggen.

Intervallen är avsiktligt vida: de ska fånga enhets-/sentinelfel, inte
döma ovanliga men verkliga hus. Enhet som inte finns i installationen
(ingen sol, inget batteri) är inte saknad data - den är 0, och det
avgör anroparen som känner installationen, inte den här hjälparen.
"""
import math
import time

_last_log = {}          # givarnamn -> monotonic-tid för senaste avvisningslogg
LOG_INTERVAL_S = 3600.0


def plausible(value, *, name, lo, hi, unit="", log=print, now=None):
    """Värdet som float om det är plausibelt, annars None (+ logg vid avvisning)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        _log_rejected(name, value, lo, hi, unit, log, now)
        return None
    return float(value)


def _log_rejected(name, value, lo, hi, unit, log, now):
    t = time.monotonic() if now is None else now
    if t - _last_log.get(name, -LOG_INTERVAL_S) < LOG_INTERVAL_S:
        return
    _last_log[name] = t
    suffix = f" {unit}" if unit else ""
    log(f"⚠️ Implausibelt värde från {name}: {value!r}{suffix} "
        f"(rimligt {lo:g}–{hi:g}{suffix}) - ignoreras, räknas som saknad data (#800).",
        flush=True)


# Färdiga intervall för de vanliga givartyperna. Vida med flit (se ovan).
def power_w(value, name, *, lo=-150_000.0, hi=150_000.0, **kw):
    """Effekt i W. Standard ±150 kW: ett stort hus/företag, men inte 999999-sentinel."""
    return plausible(value, name=name, lo=lo, hi=hi, unit="W", **kw)


def temp_c(value, name, *, lo=-60.0, hi=60.0, **kw):
    """Temperatur i °C för inne/ute. Framledning/varmvatten: ange eget hi."""
    return plausible(value, name=name, lo=lo, hi=hi, unit="°C", **kw)


def percent(value, name, **kw):
    """Procent 0–100 (SOC, luftfuktighet, molntäcke)."""
    return plausible(value, name=name, lo=0.0, hi=100.0, unit="%", **kw)


def current_a(value, name, *, lo=-250.0, hi=250.0, **kw):
    """Fasström i A. Tecken tillåts (export negativ hos vissa mätare)."""
    return plausible(value, name=name, lo=lo, hi=hi, unit="A", **kw)
