"""extra_battery.py - ett andra batteri på samma elmätare som EnergyWizard bara LÄSER (lokal utgåva).

Till exempel ett SAJ-batteri som en stödtjänst styr. Utan det blir husets förbrukning fel: matar batteriet huset ser huset
ut att inte dra något, och laddar det ser huset ut att dra för mycket. Ingenting här styr batteriet.

Givarna hittas i Home Assistant på namnet (saj). Finns flera källor, till exempel både molnet och Modbus, används den som
rapporterat senast, så ett byte kräver ingen inställning. Tecknet i HA: + = laddar ur. Här: + = laddar, som i resten av EW.
"""
import re
from datetime import datetime

SETTING = "extra_battery"      # False = av, eller {"power": entitet, "pv": entitet, "soc": entitet, "label": namn}
MAX_AGE_S = 45 * 60            # molnet uppdaterar ungefär var tionde minut
MAX_W = 15000.0
_POWER = re.compile(r"^sensor\.(?P<prefix>\w*saj\w*?)battery_power$")
_SOC = ("plant_irsta_saj_state_of_charge", "state_of_charge", "battery_soc", "soc", "battery_energy_percent")


def _num(state):
    try:
        v = float((state or {}).get("state"))
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def _watts(state):
    v = _num(state)
    if v is None:
        return None
    unit = str(((state or {}).get("attributes") or {}).get("unit_of_measurement") or "").lower()
    v = v * 1000 if unit == "kw" else v if unit == "w" else None
    return v if v is not None and abs(v) <= MAX_W else None


def _seen(state):
    out = 0.0
    for key in ("last_reported", "last_updated"):
        try:
            out = max(out, datetime.fromisoformat(str((state or {}).get(key)).replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
    return out


def find(states):
    """Bästa källan: {'power', 'pv', 'soc', 'at'} eller None. 'at' = när någon av källans givare senast rapporterade:
    ett batteri som vilar har samma värden länge, men då har andra givare från samma källa hunnit ändras."""
    best = None
    for eid in states:
        m = _POWER.match(eid)
        if not m or _watts(states[eid]) is None:
            continue
        prefix = f"sensor.{m['prefix']}"
        own = [e for e in states if e.startswith(prefix)]
        at = max(_seen(states[e]) for e in own)
        soc = next((e for tail in _SOC for e in own if e.endswith(tail) and _num(states[e]) is not None), None)
        pv = prefix + "pv_power"
        found = {"power": eid, "pv": pv if _watts(states.get(pv)) is not None else None, "soc": soc, "at": at}
        if best is None or at > best["at"]:
            best = found
    return best


def read(states, setting=None, now_s=0.0, solar_entities=(), own_battery=()):
    """{'label', 'w' (+ = laddar), 'pv_w', 'soc'} eller None när inget andra batteri finns eller värdena är för gamla.
    solar_entities/own_battery: givare EnergyWizard redan räknar med, så att inget räknas två gånger."""
    if setting is False:
        return None
    if isinstance(setting, dict) and setting.get("power"):
        src = {**setting, "at": max(_seen(states.get(setting.get(k))) for k in ("power", "pv", "soc"))}
    else:
        src = find(states)
    if not src or src["power"] in own_battery or now_s - src["at"] > MAX_AGE_S:
        return None
    out = _watts(states.get(src["power"]))
    if out is None:
        return None
    pv = _watts(states.get(src.get("pv"))) if src.get("pv") and src["pv"] not in solar_entities else None
    soc = _num(states.get(src.get("soc")))
    label = (setting.get("label") if isinstance(setting, dict) else None) or "SAJ"
    return {"label": str(label)[:12], "w": -out + 0.0, "pv_w": max(0.0, pv or 0.0), "soc": soc if soc is not None and 0 <= soc <= 100 else None}


def add_to_house(house_w, extra):
    """Husets förbrukning med det andra batteriet: + det som matas ut, + dess solceller, - det som laddas.

    Värdena kan vara tio minuter gamla. Har batteriet hunnit sluta ladda skulle huset bli negativt; då används summan utan."""
    if house_w is None or not extra:
        return house_w
    total = house_w - extra["w"] + extra["pv_w"]
    return total if total >= 0 else house_w


def entities(cfg):
    """Alla entiteter i en del av husets konfiguration (solceller, batteri), även listor och kommaseparerade."""
    out = set()
    for v in ((cfg or {}).get("entities") or {}).values():
        for e in (v if isinstance(v, (list, tuple)) else str(v).split(",") if isinstance(v, str) else ()):
            out.add(str(e).strip())
    return out
