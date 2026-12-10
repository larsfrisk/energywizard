"""Tester för Rego6xxHeatPumpDriver (IVT/Bosch/Carrier via regoheatpump-ha)."""
import pytest

import homeassistant
import house_config
import shadow
from drivers.heatpump_rego6xx import Rego6xxHeatPumpDriver


@pytest.fixture
def ha_fake(monkeypatch):
    states = {}
    writes = []

    monkeypatch.setattr(homeassistant, "_states_cache", states)

    def get_raw(ent):
        row = states.get(ent)
        return None if row is None else row.get("state")

    def get_num(ent):
        raw = get_raw(ent)
        if raw in (None, "unknown", "unavailable", ""):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def set_num(ent, value):
        writes.append((ent, value))
        return True

    monkeypatch.setattr(homeassistant, "_get_raw_state", get_raw)
    monkeypatch.setattr(homeassistant, "_get_numeric_state", get_num)
    monkeypatch.setattr(homeassistant, "set_number", set_num)
    monkeypatch.setattr(shadow, "active", lambda: False)
    return states, writes


def test_offset_normal_is_mandatory_and_finite():
    with pytest.raises(ValueError):
        Rego6xxHeatPumpDriver(entities={}, cfg={})
    with pytest.raises(ValueError):
        Rego6xxHeatPumpDriver(entities={}, cfg={"offset_normal": "abc"})
    with pytest.raises(ValueError):
        Rego6xxHeatPumpDriver(entities={}, cfg={"offset_normal": True})
    with pytest.raises(ValueError):
        Rego6xxHeatPumpDriver(entities={}, cfg={"offset_normal": float("nan")})


def test_house_config_builds_rego6xx():
    drv = house_config.build_heat_pump_driver({
        "heat_pump": {
            "enabled": True,
            "driver": "rego6xx",
            "offset_normal": 1.5,
            "entities": {"indoor_temp": "sensor.indoor"},
        }
    })
    assert isinstance(drv, Rego6xxHeatPumpDriver)
    assert "curve_offset" in drv.capabilities()


def test_read_sensors_and_power_estimate(ha_fake):
    states, _ = ha_fake
    states.update({
        "sensor.indoor": {"state": "21.3"},
        "sensor.outdoor": {"state": "-4.5"},
        "sensor.radiator_forward": {"state": "38.2"},
        "sensor.radiator_return": {"state": "33.1"},
        "sensor.hot_water": {"state": "49.5", "last_reported": "2026-12-10T10:00:00Z"},
        "binary_sensor.compressor": {"state": "on"},
        "binary_sensor.add_3kw": {"state": "on"},
        "binary_sensor.add_6kw": {"state": "off"},
        "sensor.add_pct": {"state": "50"},
    })
    drv = Rego6xxHeatPumpDriver(
        entities={
            "indoor_temp": "sensor.indoor",
            "outdoor_temp": "sensor.outdoor",
            "forward_temp": "sensor.radiator_forward",
            "return_temp": "sensor.radiator_return",
            "water_temp": "sensor.hot_water",
            "compressor": "binary_sensor.compressor",
            "additional_heat_3kw": "binary_sensor.add_3kw",
            "additional_heat_6kw": "binary_sensor.add_6kw",
            "add_heat_power_percent": "sensor.add_pct",
        },
        cfg={"offset_normal": 0.0, "compressor_w": 1800},
    )
    out = drv.read_sensors()
    assert out["indoor_temp"] == 21.3
    assert out["outdoor_temp"] == -4.5
    assert out["forward_temp"] == 38.2
    assert out["return_temp"] == 33.1
    assert out["water_temp"] == 49.5
    assert out["degree_minutes"] is None
    assert out["compressor_running"] is True
    # 1800 W compressor + 3000 W * 50% = 3300 W
    assert out["compressor_power_w"] == 3300.0


def test_power_estimate_unknown_sensor_returns_none(ha_fake):
    states, _ = ha_fake
    states["binary_sensor.compressor"] = {"state": "unavailable"}
    drv = Rego6xxHeatPumpDriver(
        entities={"compressor": "binary_sensor.compressor"},
        cfg={"offset_normal": 0.0, "compressor_w": 1800},
    )
    out = drv.read_sensors()
    assert out["compressor_running"] is None
    assert out["compressor_power_w"] is None


def test_curve_offset_uses_offset_normal_and_clamps(ha_fake):
    _, writes = ha_fake
    drv = Rego6xxHeatPumpDriver(
        entities={"curve_offset": "number.heat_curve_fine_adj"},
        cfg={"offset_normal": 1.5, "offset_min": -3.0, "offset_max": 4.0},
    )
    assert drv.reset_curve_offset() is True
    assert writes[-1] == ("number.heat_curve_fine_adj", 1.5)

    assert drv.set_curve_offset(2.0) is True
    assert writes[-1] == ("number.heat_curve_fine_adj", 3.5)

    assert drv.set_curve_offset(5.0) is True  # 1.5 + 5.0 -> clamped to offset_max 4.0
    assert writes[-1] == ("number.heat_curve_fine_adj", 4.0)

    assert drv._write_curve_offset(float("nan")) is False


def test_set_room_temp_requires_curve_influence(ha_fake):
    states, writes = ha_fake
    drv = Rego6xxHeatPumpDriver(
        entities={
            "room_target": "number.indoor_temp_setting",
            "curve_infl": "number.curve_infl_by_in_temp",
        },
        cfg={"offset_normal": 0.0, "curve_infl_min": 2},
    )
    # Unknown curve_infl -> refuse
    assert drv.set_room_temp(21.0) is False
    assert writes == []

    # Below curve_infl_min -> refuse
    states["number.curve_infl_by_in_temp"] = {"state": "1"}
    assert drv.set_room_temp(21.0) is False
    assert writes == []

    # At or above curve_infl_min -> write clamped value
    states["number.curve_infl_by_in_temp"] = {"state": "2"}
    assert drv.set_room_temp(21.44) is True
    assert writes == [("number.indoor_temp_setting", 21.4)]


def test_set_water_stop_temp_accounts_for_hysteresis(ha_fake):
    states, writes = ha_fake
    drv = Rego6xxHeatPumpDriver(
        entities={
            "hot_water_target": "number.hot_water_target",
            "hot_water_hysteresis": "number.hot_water_target_hysteresis",
        },
        cfg={"offset_normal": 0.0, "dhw_min": 35.0, "dhw_max": 54.0},
    )
    # Missing hysteresis -> refuse
    assert drv.set_water_stop_temp(52.0) is False
    assert writes == []

    states["number.hot_water_target_hysteresis"] = {"state": "6.0"}
    assert drv.set_water_stop_temp(52.0) is True
    assert writes[-1] == ("number.hot_water_target", 49.0)

    # Clamped to dhw_max
    assert drv.set_water_stop_temp(65.0) is True
    assert writes[-1] == ("number.hot_water_target", 54.0)


def test_shadow_mode_records_without_writing(ha_fake, monkeypatch):
    _, writes = ha_fake
    recorded = []
    monkeypatch.setattr(shadow, "active", lambda: True)
    monkeypatch.setattr(shadow, "record", lambda label, detail: recorded.append((label, detail)))

    drv = Rego6xxHeatPumpDriver(
        entities={"curve_offset": "number.heat_curve_fine_adj"},
        cfg={"offset_normal": 1.0},
    )
    assert drv.set_curve_offset(1.0) is True
    assert writes == []
    assert recorded == [("Heatpump (Rego, curve)", "number.heat_curve_fine_adj=2.0")]
