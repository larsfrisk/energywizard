"""Checklistan som sensor: syns på enhetssidan, uppdateras lokalt."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .checklist import build_checklist, summary
from .const import DOMAIN, NAME
from .snapshot import take_snapshot


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([InstallCheckSensor(hass, entry)], update_before_add=True)


class InstallCheckSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "install_check"
    _attr_icon = "mdi:clipboard-check-outline"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._attr_unique_id = f"{DOMAIN}_install_check"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, DOMAIN)},
            "name": NAME,
            "manufacturer": "EnergyWizard",
        }
        self._rows: list[dict] = []

    @property
    def native_value(self) -> str:
        return summary(self._rows)["state"] if self._rows else "unknown"

    @property
    def extra_state_attributes(self) -> dict:
        result = summary(self._rows) if self._rows else {}
        return {
            "checklist": self._rows,
            "ok": result.get("ok"),
            "missing": result.get("missing"),
            "unknown": result.get("unknown"),
        }

    async def async_update(self) -> None:
        self._rows = build_checklist(**take_snapshot(self._hass))
