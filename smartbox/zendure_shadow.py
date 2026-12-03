"""Zendure Solarflow som skuggrecept (#395).

Lägesbilden är översatt för hand från evcc-io/evcc
``templates/definition/meter/zendure-solarflow-battery.yaml`` (MIT, evcc-io, 6b1f958).
Ingen kod är kopierad. Det här är en loggrad: inget HTTP-anrop görs, inget
skrivs och serienumret varken läses eller skickas. Vakten som efter 60 s
ställer tillbaka läget till normalt körs inte.

Receptet kan bara uttrycka fyra hela lägen, utan vald effekt:
  självförbrukning: smartMode 0, acMode 2, outputLimit 0, inputLimit 0
  håll utan urladdning: smartMode 1, acMode 2, outputLimit 0, inputLimit 0
  laddning från nätet: smartMode 1, acMode 1, outputLimit 0 och inputLimit
  lika med enhetens egen högsta laddeffekt
  urladdning till nätet: smartMode 1, acMode 2, inputLimit 0 och outputLimit
  lika med enhetens egen högsta urladdeffekt
En delad effekt eller vila ger ingen rad. Urladdning till nätet kräver att
export är på i Zendure-appen; den här raden slår inte på den.
"""
import math


def _watts(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    watts = int(round(value))
    if abs(watts - value) > 0.5 or not 1 <= watts <= 100_000:
        return None
    return watts


def _limit(cfg, key):
    raw = cfg.get(key)
    if raw in (None, ""):
        raw = cfg.get("max_power_w")
    return _watts(raw)


def _full(intent_power, cfg, key):
    """Receptet kan bara hela märkeffekten, aldrig en delad effekt."""
    asked = _watts(intent_power)
    rating = _watts(cfg.get("max_power_w"))
    limit = _limit(cfg, key)
    return asked is not None and rating is not None and asked == rating and asked == limit


def describe(intent, power_w, cfg):
    """En mening om läget, eller None när receptet inte täcker just det här."""
    if not isinstance(cfg, dict):
        return None
    if intent == "auto" and power_w is None:
        return ("Zendure skugga: självförbrukning, smartMode 0, acMode 2, outputLimit 0 "
                "och inputLimit 0. Skriver inte.")
    if intent == "hold" and power_w is None:
        return ("Zendure skugga: håller utan urladdning, smartMode 1, acMode 2, outputLimit 0 "
                "och inputLimit 0. Skriver inte.")
    if intent == "charge" and _full(power_w, cfg, "max_charge_w"):
        return ("Zendure skugga: laddar från nätet på hela effekten, smartMode 1, acMode 1, "
                "outputLimit 0 och inputLimit lika med enhetens laddeffekt. Skriver inte.")
    if intent == "discharge" and _full(power_w, cfg, "max_discharge_w"):
        return ("Zendure skugga: laddar ur till nätet på hela effekten, smartMode 1, acMode 2, "
                "outputLimit lika med enhetens urladdeffekt och inputLimit 0. "
                "Export måste vara på i Zendure-appen. Skriver inte.")
    return None


def observation(recipe, state, cfg):
    """Vad samarbetsläget skulle ha valt. Styrläge och andra recept ger ingen rad."""
    try:
        if recipe != "zendure_solarflow" or not isinstance(cfg, dict) or cfg.get("control") != "samarbete":
            return None
        if not isinstance(state, dict):
            return None
        import battery_control
        preview = dict(cfg)
        preview["control"] = "styr"
        preview["standby_for_hold"] = False
        decision = battery_control.decide(
            state, preview, frozenset({"auto", "hold", "idle", "charge", "discharge"}))
        return describe(decision.get("intent"), decision.get("power_w"), preview)
    except Exception:
        return None
