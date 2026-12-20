"""EnergyWizard-dörren för Home Assistant.

Tunn med flit: checklista + knapp till WD. Ingen styrning, ingen token,
inget moln. Själva EnergyWizard kör som tillägg (Supervisor ger åtkomst
automatiskt) eller i Docker (token bara lokalt i EnergyWizard).
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import CONF_WD_URL, DEFAULT_WD_URL, DOMAIN, NAME

PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    wd_url = (entry.data.get(CONF_WD_URL) or DEFAULT_WD_URL).strip()
    # Enhetssidan i HA får en "Besök"-knapp (configuration_url) som tar
    # användaren rakt till WD. Som tillägg finns dessutom panelen
    # "EnergyWizard" i sidomenyn via Ingress med HA:s inloggning.
    registry = dr.async_get(hass)
    registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, DOMAIN)},
        name=NAME,
        manufacturer="EnergyWizard",
        configuration_url=wd_url,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
