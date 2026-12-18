"""Homey-upptäckt (#1046): vilka Homey-enheter kan EnergyWizard använda, och var i installationen.

Läser bara Homeys enhetslista (samma klient och allowlist som drivrutinerna). Lås, larm och
garageport visas aldrig. Varje förslag är overifierat: control_unverified står som false i
utdraget, så skrivningar blockeras tills ägaren själv slår på det, och skuggläget gäller först.
Nyckeln (HOMEY_API_KEY) lämnar aldrig servern och står aldrig i utdraget.
"""
from __future__ import annotations

import re

from drivers.homey import ALLOWED_CAPABILITIES, ALLOWED_CLASSES, DENIED_CAPABILITY_PREFIXES, DENIED_CLASSES

_SPA = re.compile(r"spa|bubbel|jacuzzi|hot ?tub|badtunna|pool", re.I)
_SAFE = re.compile(r"[^A-Za-z0-9 ._()/+åäöÅÄÖ-]")

# klass -> (sektion i house_config, vad den kan styra via capabilities)
_SECTIONS = {
    "thermostat": "heat_pump",
    "heater": "heat_pump",
    "evcharger": "charger",
    "electricvehicle": "ev",
    "solarpanel": "solar",
    "battery": "battery",
}
_CONTROL = {
    "heat_pump": ("target_temperature",),
    "spa": ("target_temperature",),
    "charger": ("evcharger_charging", "target_power"),
    "ev": (),
    "solar": ("target_power",),
    "battery": ("target_power", "target_power_mode"),
}


def _clean(text, limit=60) -> str:
    return _SAFE.sub("", str(text or ""))[:limit].strip()


def _snippet(section: str, device_id: str, name: str) -> str:
    did = _clean(device_id, 80)
    label = _clean(name) or did
    if section in ("charger",):
        return (f"chargers:\n  - id: {did[:12] or 'homey'}\n    driver: homey\n    device_id: {did}\n"
                f"    control_unverified: false   # {label}: overifierad, skuggläge först\n")
    if section == "ev":
        return (f"evs:\n  - id: {did[:12] or 'homey'}\n    driver: homey\n    device_id: {did}\n"
                f"    battery_kwh: 0              # fyll i bilens kapacitet\n")
    extra = "  enabled: true\n" if section in ("heat_pump", "spa", "battery", "solar") else ""
    return (f"{section}:\n{extra}  driver: homey\n  device_id: {did}\n"
            f"  control_unverified: false     # {label}: overifierad, skuggläge först\n")


def suggest(devices: dict) -> list:
    """Förslag per användbar enhet, sorterade på sektion och namn."""
    out = []
    for device_id, dev in (devices or {}).items():
        if not isinstance(dev, dict):
            continue
        cls = str(dev.get("class") or "").strip().lower()
        if cls in DENIED_CLASSES or cls not in ALLOWED_CLASSES:
            continue
        caps = dev.get("capabilitiesObj") or {}
        if not isinstance(caps, dict):
            caps = {}
        allowed = sorted(c for c in caps if c in ALLOWED_CAPABILITIES and not c.startswith(DENIED_CAPABILITY_PREFIXES))
        section = _SECTIONS.get(cls)
        name = str(dev.get("name") or "")
        if section == "heat_pump" and _SPA.search(name):
            section = "spa"
        if section is None or not allowed:
            continue
        setable = sorted(c for c in allowed if isinstance(caps.get(c), dict) and caps[c].get("setable") is True)
        can_control = any(c in setable for c in _CONTROL.get(section, ()))
        out.append({
            "device_id": str(device_id),
            "name": _clean(name) or str(device_id),
            "class": cls,
            "section": section,
            "capabilities": allowed,
            "setable": setable,
            "can_control": can_control,
            "verified": False,
            "yaml": _snippet(section, str(device_id), name),
        })
    order = ("heat_pump", "spa", "battery", "solar", "charger", "ev")
    out.sort(key=lambda d: (order.index(d["section"]), d["name"].lower()))
    return out


def scan(client=None) -> dict:
    """{configured, reachable, devices}. Utan HOMEY_URL/HOMEY_API_KEY: configured False."""
    if client is None:
        from drivers.homey import HomeyClient
        client = HomeyClient(cache_ttl_s=0)
    if not client.configured:
        return {"configured": False, "reachable": False, "devices": []}
    devices = client.devices()
    return {"configured": True, "reachable": bool(devices), "devices": suggest(devices)}
