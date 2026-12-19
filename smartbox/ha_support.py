"""Supportåtkomst till Home Assistant i läsläge (2026-12-19, Pavans Zeekr).

Problemet: en användares bil/laddbox syns i Home Assistant men inte i
EnergyWizard, och supporten kan inte se varför utan entitets-ID:n och värden.
Att be användaren skicka sin HA-token och öppna en port vore fel väg: en
long-lived token är full admin i HA (lås, larm, allt) och får aldrig lämna
huset eller lagras hos samlaren.

I stället: ägaren ger tidsbegränsad åtkomst i Inställningar (24 timmar eller
7 dygn, återkallningsbar när som helst). EnergyWizard använder då sin egen
befintliga HA-anslutning lokalt, läser en ögonblicksbild (GET /config +
GET /states, aldrig tjänsteanrop eller skrivningar) och skickar den till
samlaren när en administratör begär den — eller direkt när ägaren trycker
"Skicka ögonblicksbild nu". Ingen port behöver öppnas: huset hämtar begäran
självt, samma väg som loggbegäran (#559).

Ögonblicksbilden innehåller entitets-ID:n, namn och värden (det är hela
poängen), men aldrig: HA-token eller andra hemligheter, IP/adresser,
koordinater, platsnamn, eller domänerna person/device_tracker/zone/camera/
lock/alarm/calendar/todo/notify. Sparas 7 dygn hos samlaren, läses bara av
administratörer, och varje begäran/hämtning skrivs i granskningsloggen.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_GRANT = "ha_support_grant"        # {"until": iso, "granted_at": iso} eller None
_LAST = "ha_support_last"          # {"ref": "EW-XXXXX", "at": iso}
_CASE = "ha_support_case"          # {"ref": supportkod, "at": iso} (variant A)
MAX_HOURS = 7 * 24                 # längst en vecka, sedan måste ägaren ge på nytt
MAX_ENTITIES = 3000

# Domäner som aldrig följer med, hur mycket ägaren än godkänt: var personer är,
# kameror, lås/larm och kalendrar behövs aldrig för energifelsökning.
_EXCLUDED_DOMAINS = {
    "person", "device_tracker", "zone", "camera", "lock", "alarm_control_panel",
    "calendar", "todo", "notify", "tts", "stt", "conversation", "assist_satellite",
    "image", "siren",
}
# Attribut som får följa med. Allt annat (entity_picture, access_token,
# latitude, media_title, ...) stannar hemma.
_ATTR_ALLOW = (
    "friendly_name", "device_class", "unit_of_measurement", "state_class",
    "current_temperature", "temperature", "target_temp_high", "target_temp_low",
    "hvac_mode", "hvac_modes", "fan_mode", "preset_mode", "min", "max", "step",
    "options", "supported_features", "battery_level", "charging", "plugged_in",
    "latest_version", "installed_version", "in_progress", "percentage",
)
_SECRETISH = re.compile(
    r"(?i)(bearer\s+\S+|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}"
    r"|[a-z][a-z0-9+.-]*://\S+|\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"
    r"|\b[0-9a-f]{32,}\b|[\w.+-]+@[\w-]+\.[\w.]+)")


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _parse(iso) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def grant(hours: float, now: datetime | None = None) -> dict:
    """Ägaren ger åtkomst i `hours` timmar (klampas 1 timme–7 dygn)."""
    import ew_settings
    now = _now(now)
    hours = max(1.0, min(float(hours), float(MAX_HOURS)))
    until = now + timedelta(hours=hours)
    ew_settings.update(**{_GRANT: {"until": until.isoformat(), "granted_at": now.isoformat()}})
    return status(now)


def revoke() -> dict:
    import ew_settings
    ew_settings.update(**{_GRANT: None, _CASE: None})
    return status()


def status(now: datetime | None = None) -> dict:
    """{active, until, granted_at, last_ref, last_at}. Utgången åtkomst är av,
    även om raden ligger kvar i inställningarna."""
    import ew_settings
    now = _now(now)
    g = ew_settings.get(_GRANT)
    until = _parse(g.get("until")) if isinstance(g, dict) else None
    last = ew_settings.get(_LAST) if isinstance(ew_settings.get(_LAST), dict) else {}
    case = ew_settings.get(_CASE) if isinstance(ew_settings.get(_CASE), dict) else {}
    return {
        "active": bool(until and until > now),
        "until": until.isoformat() if until and until > now else None,
        "granted_at": str(g.get("granted_at") or "")[:40] if isinstance(g, dict) else None,
        "last_ref": str(last.get("ref") or "") or None,
        "last_at": str(last.get("at") or "")[:40] or None,
        "case_ref": (str(case.get("ref") or "") or None) if until and until > now else None,
    }


def note_case(ref: str, now: datetime | None = None) -> None:
    import ew_settings
    ew_settings.update(**{_CASE: {"ref": str(ref)[:16], "at": _now(now).isoformat()}})


def note_sent(ref: str, now: datetime | None = None) -> None:
    import ew_settings
    ew_settings.update(**{_LAST: {"ref": str(ref)[:16], "at": _now(now).isoformat()}})


def _clean(value, secrets: tuple = ()) -> str:
    """Ett värde som text, med hemligheter/adresser borttagna. Entitets-ID:n
    och namn behålls — de är godkända av ägaren och behövs för felsökningen."""
    s = str(value if value is not None else "")[:300]
    for secret in secrets:
        if secret and len(str(secret)) >= 8 and str(secret) in s:
            s = s.replace(str(secret), "<hemlighet>")
    return _SECRETISH.sub("<dolt>", s)


def _fetch(path: str):
    import homeassistant
    import requests
    r = requests.get(f"{homeassistant._BASE}{path}", headers=homeassistant._HEADERS,
                     timeout=20, verify=homeassistant._VERIFY)
    r.raise_for_status()
    return r.json()


def build_snapshot(fetch=None, secrets: tuple | None = None, now: datetime | None = None) -> str:
    """Ögonblicksbilden som text. Bara läsning (GET). Kastar om HA inte svarar,
    så anroparen kan säga det ärligt i stället för att skicka en tom bild."""
    fetch = fetch or _fetch
    if secrets is None:
        try:
            import homeassistant
            secrets = tuple(t for t in (getattr(homeassistant, "HA_TOKEN", None),
                                        getattr(homeassistant, "SUPERVISOR_TOKEN", None)) if t)
        except Exception:
            secrets = ()
    cfg = fetch("/config") or {}
    states = fetch("/states") or []
    now = _now(now)
    lines = [
        "EnergyWizard: Home Assistant-ögonblicksbild (support, läsläge)",
        f"Skapad: {now.isoformat()}",
        f"Home Assistant: {_clean(cfg.get('version'), secrets)}"
        f" · tidszon {_clean(cfg.get('time_zone'), secrets)}"
        f" · land {_clean(cfg.get('country'), secrets)}"
        f" · valuta {_clean(cfg.get('currency'), secrets)}",
    ]
    components = sorted(str(c) for c in (cfg.get("components") or []) if c)
    if components:
        lines.append(f"Integrationer ({len(components)}): " + ", ".join(_clean(c, secrets) for c in components))
    rows, unavailable, skipped = [], [], 0
    for st in states if isinstance(states, list) else []:
        if not isinstance(st, dict):
            continue
        entity = str(st.get("entity_id") or "")
        domain = entity.split(".", 1)[0].lower()
        if not entity or domain in _EXCLUDED_DOMAINS:
            skipped += 1
            continue
        attrs = st.get("attributes") or {}
        name = _clean(attrs.get("friendly_name") or "", secrets)
        state = _clean(st.get("state"), secrets)
        unit = _clean(attrs.get("unit_of_measurement") or "", secrets)
        extra = []
        for key in _ATTR_ALLOW:
            if key in ("friendly_name", "unit_of_measurement") or key not in attrs:
                continue
            v = attrs[key]
            if isinstance(v, (list, tuple)):
                v = ",".join(str(x) for x in v[:12])
            extra.append(f"{key}={_clean(v, secrets)}")
        row = f"{entity} | {name} | {state}{' ' + unit if unit else ''}"
        if extra:
            row += " | " + " ".join(extra)
        rows.append(row)
        if state.lower() in ("unavailable", "unknown"):
            unavailable.append(row)
    rows.sort()
    unavailable.sort()
    lines.append(f"Entiteter: {len(rows)} med, {skipped} undantagna (person/plats/kamera/lås/larm m.m.), "
                 f"{len(unavailable)} unavailable/unknown")
    if unavailable:
        lines.append("")
        lines.append("--- unavailable/unknown ---")
        lines.extend(unavailable[:MAX_ENTITIES])
    lines.append("")
    lines.append("--- alla entiteter ---")
    lines.extend(rows[:MAX_ENTITIES])
    if len(rows) > MAX_ENTITIES:
        lines.append(f"... och {len(rows) - MAX_ENTITIES} till (avkortad)")
    text = "\n".join(lines)
    for secret in secrets:                      # sista spärr: token får aldrig följa med
        if secret and len(str(secret)) >= 8:
            text = text.replace(str(secret), "<hemlighet>")
    return text
