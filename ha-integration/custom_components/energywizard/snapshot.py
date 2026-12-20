"""Ögonblicksbild av HA för checklistan. Läser bara lokalt tillstånd.

Ingen token används: integrationen kör inne i Home Assistant och får
läsa entiteter/integrationer direkt. Ingenting skickas någonstans.
"""
from __future__ import annotations

import os


def supervisor_present(hass) -> bool | None:
    """True om Supervisor finns (HAOS), False om bevisligen inte,
    None om det inte gick att avgöra. Gissar aldrig."""
    # Hassio-integrationen laddas bara när Supervisor svarar.
    components = getattr(getattr(hass, "config", None), "components", None)
    if components is not None and "hassio" in components:
        return True
    if os.environ.get("SUPERVISOR_TOKEN"):
        return True
    # Utan hassio-komponenten och utan token i miljön kör HA som
    # Docker/Core — då finns ingen Supervisor att installera tillägg via.
    if components is not None:
        return False
    return None


def take_snapshot(hass) -> dict:
    domains = set()
    try:
        domains.update(getattr(hass.config, "components", ()) or ())
    except Exception:
        pass
    try:
        for entry in hass.config_entries.async_entries():
            domains.add(entry.domain)
    except Exception:
        pass
    states = {}
    try:
        for state in hass.states.async_all():
            states[state.entity_id] = state.state
    except Exception:
        pass
    return {
        "domains": domains,
        "states": states,
        "supervisor": supervisor_present(hass),
    }
