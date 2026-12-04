"""Deye hybrid (och Sunsynk, samma register) som skuggrecept (#395).

Registerbilden är översatt för hand från evcc-io/evcc
``templates/definition/meter/deye-hybrid-3p.yaml`` (MIT, evcc-io, 6b1f958).
Ingen kod är kopierad. Det här är en loggrad: inga register skrivs och inget
nät anropas. Strömmar i ampere gissas inte ur watt.

Receptet kan bara uttrycka tre lägen. Programmen 166–171 följer register 127
och skrivs inte ut var för sig:
  självförbrukning: 130 = 1, 146 = 255 och 127 = reservnivån
  håll utan urladdning: 109 = 0, 146 = 255 och 127 = reservnivån
  laddning från nätet, bara när hela laddeffekten begärs: 130 = 1, 146 = 0,
  127 = högsta laddnivå och 128 = nätets laddström
En delad effekt, urladdning eller vila ger ingen rad.
"""
import math


def _watts(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    watts = int(round(value))
    if abs(watts - value) > 0.5 or not 1 <= watts <= 100_000:
        return None
    return watts


def _soc(cfg, key):
    raw = cfg.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    percent = int(round(raw))
    if abs(percent - raw) > 0.05 or not 0 <= percent <= 100:
        return None
    return percent


def _limit(cfg, key):
    raw = cfg.get(key)
    if raw in (None, ""):
        raw = cfg.get("max_power_w")
    return _watts(raw)


def describe(intent, power_w, cfg):
    """En mening om läget, eller None när receptet inte täcker just det här."""
    if not isinstance(cfg, dict):
        return None
    reserve = _soc(cfg, "reserve_soc")
    if intent == "auto" and power_w is None and reserve is not None:
        return (f"Deye skugga: självförbrukning, register 130 = 1, 146 = 255 och 127 = {reserve}. "
                "Skriver inte.")
    if intent == "hold" and power_w is None and reserve is not None:
        return (f"Deye skugga: håller utan urladdning, register 109 = 0, 146 = 255 och 127 = {reserve}. "
                "Skriver inte.")
    charge = _limit(cfg, "max_charge_w")
    asked = _watts(power_w)
    top = _soc(cfg, "max_soc")
    if (intent == "charge" and asked is not None and charge is not None and asked == charge
            and top is not None):
        return (f"Deye skugga: laddar från nätet, register 130 = 1, 146 = 0, 127 = {top} "
                "och 128 = nätets laddström. Skriver inte.")
    return None


def observation(recipe, state, cfg):
    """Vad samarbetsläget skulle ha valt. Styrläge och andra recept ger ingen rad."""
    try:
        if recipe != "deye_hybrid" or not isinstance(cfg, dict) or cfg.get("control") != "samarbete":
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
