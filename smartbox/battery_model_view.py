"""battery_model_view.py - batteriets värden så som dygnsplanen räknar med dem, för fliken Elförbrukning.

Bara läsning. Värdena tas fram med samma funktioner som motorn använder (battery_limits, battery_learning), så att webben
inte får en egen uträkning som glider isär. Varje värde bär sin källa: 'learned' (ur batteriets historik), 'test'
(batteriprovet) eller 'config' (husfilen eller standardvärdet).
"""
import math

import battery_learning
import battery_power_test
from battery_efficiency import resolve as resolve_efficiencies


def _number(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and not isinstance(value, bool) else None


def _power_source(settings, direction):
    """Källan till battery_learning.planning_kw, i samma ordning som den väljer."""
    cap = _number(settings.get("max_charge_w" if direction == "charge" else "max_discharge_w"))
    cap = cap / 1000.0 if cap and cap > 0 else None
    key = "charge_kw" if direction == "charge" else "discharge_kw"
    measured = settings.get("measured_" + key)
    if measured:
        return "config" if cap is not None and cap < float(measured) else "test"
    return "learned" if cap is None and settings.get(key) else "config"


def wear_per_kwh_out(settings, stored, eff_d):
    """Slitaget i kr per kWh som kommer ut, som battery_plan räknar det: webbens slitage (öre per lagrad kWh, in och ut)
    ersätter cycle_cost (kr per urladdad kWh). De valfria riktningskostnaderna läggs alltid till."""
    ore = stored.get("battery_wear_ore_per_kwh")
    ore = _number(settings.get("wear_ore_per_kwh") if ore is None else ore)
    if ore is not None and not 0.0 <= ore <= 500.0:
        ore = None
    extra = sum(_number(settings.get(k)) or 0.0 for k in ("charge_wear_cost_sek_per_kwh", "discharge_wear_cost_sek_per_kwh"))
    if ore is None:
        return settings.get("cycle_cost", 0.30) + extra / eff_d
    return (2 * ore / 100.0 + extra) / eff_d


def view(limits, stored, soc_pct=None, buy_price=None, now=None, margin=True):
    """limits = battery_limits.resolve(...), stored = ew_settings, soc_pct = uppmätt laddnivå, buy_price = fullt köppris nu.
    margin=False när lokal MPC styr batteriet: den räknar med hela laddeffekten. None utan känd kapacitet."""
    import battery_plan
    configured = _number(limits.get("capacity_kwh"))
    if not configured:
        return None
    model = battery_learning.model_from_dict(stored.get(battery_learning.SETTING_MODEL), now)
    s = battery_learning.apply(limits, model, stored.get(battery_power_test.SETTING_RESULT), now)
    use = (model or {}).get("use") or {}
    cap = float(s["capacity_kwh"])
    directional = s.get("charge_efficiency") is not None
    eff_c, eff_d = resolve_efficiencies(s.get("efficiency", 0.9), s.get("charge_efficiency"), s.get("discharge_efficiency"))
    eff = eff_c * eff_d
    floor, ceiling = float(s["discharge_floor_soc"]), float(s["normal_max_soc"])
    soc = _number(soc_pct)
    out = {"capacity_kwh": round(cap, 2), "configured_kwh": configured,
           "capacity_source": "learned" if "capacity_kwh" in use else "config",
           "efficiency": round(eff, 3), "efficiency_source": "learned" if "efficiency" in use and not directional else "config",
           "floor_soc": floor, "floor_kwh": round(floor / 100 * cap, 2),
           "ceiling_soc": ceiling, "ceiling_kwh": round(ceiling / 100 * cap, 2),
           "soc": soc, "stored_kwh": None if soc is None else round(soc / 100 * cap, 2),
           "available_kwh": None if soc is None else round(max(0.0, soc - floor) / 100 * cap * eff_d, 2)}
    for direction in ("charge", "discharge"):
        out[direction] = {"kw": round(battery_learning.planning_kw(s, direction), 2), "source": _power_source(s, direction)}
    share = battery_plan._clamped(stored.get("battery_plan_charge_margin"), battery_plan.DEFAULT_CHARGE_MARGIN, 0.5, 1.0)
    out["plan_charge_kw"] = round(out["charge"]["kw"] * share, 2) if margin and share < 1 else None
    price = _number(buy_price)
    out["storage"] = None
    if price is not None and price > 0:
        loss, wear = price / eff - price, wear_per_kwh_out(s, stored, eff_d)
        out["storage"] = {"buy": round(price, 3), "loss": round(loss, 3), "wear": round(wear, 3),
                          "out": round(price + loss + wear, 3)}
    return out
