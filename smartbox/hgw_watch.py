"""hgw_watch.py - valfri telefonnotis när värmepumpen går på HGW (hetgasvarmvatten).

På som standard (Emil 2026-12-20: "Notis vid hgw och tillsats"); stängs av under
Inställningar -> Notiser -> HGW, eller med notify_hgw=false / EW_NOTIFY_HGW=0.
Skickar en notis när
hgw_running går från av till på, och inte igen förrän HGW varit av i OFF_MIN minuter.
"""
import os

STATE_KEY = "hgw_watch_state"   # {"on": bool, "off_since": epoch|None}
OFF_MIN = 15


def is_enabled(settings_val=None) -> bool:
    if settings_val is not None:
        return bool(settings_val)
    if os.environ.get("EW_NOTIFY_HGW", "").strip().lower() in ("0", "false", "no", "off"):
        return False
    return True


def realtime(hgw_running, state, now_ts):
    """(nytt tillstånd, ska_notifera: bool). Saknat värde (None) ändrar ingenting."""
    if hgw_running is None:
        return state, False
    active = bool(hgw_running)
    st = dict(state) if isinstance(state, dict) else {"on": False, "off_since": None}
    if active:
        notify = not bool(st.get("on"))
        return {"on": True, "off_since": None}, notify
    if st.get("on"):
        since = st.get("off_since") or now_ts
        if now_ts - since >= OFF_MIN * 60:
            return {"on": False, "off_since": None}, False
        return {"on": True, "off_since": since}, False
    return st, False


def message(water_temp=None, hot_gas_temp=None, forward_temp=None, return_temp=None):
    parts = ["HGW (hetgasvarmvatten) verkar vara igång under husvärme."]
    if water_temp is not None:
        parts.append(f"Varmvatten: {float(water_temp):.1f} °C.")
    if hot_gas_temp is not None:
        parts.append(f"Hetgas: {float(hot_gas_temp):.1f} °C.")
    if forward_temp is not None and return_temp is not None:
        dt = float(forward_temp) - float(return_temp)
        parts.append(f"Framledning/retur: {float(forward_temp):.1f}/{float(return_temp):.1f} °C (ΔT {dt:.1f} °C).")
    parts.append("Gå ner och kolla på pumpen!")
    return " ".join(parts)
