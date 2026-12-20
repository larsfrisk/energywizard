"""Minimal HA-stubb så checklistelogiken kan testas utan Home Assistant."""
import sys
import types

for name in (
    "homeassistant", "homeassistant.config_entries", "homeassistant.core",
    "homeassistant.helpers", "homeassistant.helpers.device_registry",
):
    sys.modules.setdefault(name, types.ModuleType(name))

sys.modules["homeassistant.config_entries"].ConfigEntry = object
sys.modules["homeassistant.core"].HomeAssistant = object
sys.modules["homeassistant.helpers.device_registry"].async_get = lambda hass: None
