"""#1047 Thermia Sigrin (Genesis) + #1048 Qvantum QE6 via HA-entiteter.

Syntetiskt, overifierat på riktig hårdvara: preseten är ha_entities +
unverified (skuggläge först). Genesis-modellerna får aldrig Husdatas
registermapp, Qvantum aldrig NIBE:s BT-mappning (BT2 = inne där) eller
generic_climate, och room_temp_external skrivs aldrig som börvärde."""
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import home_search  # noqa: E402
import homeassistant  # noqa: E402
import pump_shadow  # noqa: E402
from discovery import _qvantum_entities, _sigrin_entities, discover_house  # noqa: E402
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver  # noqa: E402


def ent(e, n, d="dev1", dn=None, m=None, mo=None, dc=None, u=None, options=None):
    return {"e": e, "n": n, "a": None, "d": d, "dn": dn, "m": m, "mo": mo,
            "dc": dc, "u": u, "st": "1", "options": options}


SIGRIN = [
    ent("sensor.sigrin_outdoor_temperature", "Outdoor temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin", dc="temperature", u="°C"),
    ent("sensor.sigrin_room_temperature", "Room temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin", dc="temperature", u="°C"),
    ent("sensor.sigrin_supply_temperature", "Supply temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin", dc="temperature", u="°C"),
    ent("sensor.sigrin_return_temperature", "Return temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin", dc="temperature", u="°C"),
    ent("sensor.sigrin_tap_water_temperature", "Tap water temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin", dc="temperature", u="°C"),
    ent("number.sigrin_comfort_wheel", "Comfort wheel", dn="Thermia Sigrin", m="Thermia", mo="Sigrin"),
    ent("climate.sigrin_heating", "Heating", dn="Thermia Sigrin", m="Thermia", mo="Sigrin"),
    ent("number.sigrin_tap_water_start", "Tap water start temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin"),
    ent("number.sigrin_tap_water_stop", "Tap water stop temperature", dn="Thermia Sigrin",
        m="Thermia", mo="Sigrin"),
    ent("select.sigrin_tap_water_mode", "Tap water mode", dn="Thermia Sigrin", m="Thermia",
        mo="Sigrin", options=["Smart", "Extra", "Off"]),
]

QVANTUM = [
    ent("sensor.qvantum_bt2", "BT2", dn="Qvantum QE6", m="Qvantum", mo="QE6",
        dc="temperature", u="°C"),
    ent("sensor.qvantum_outdoor_temperature", "Outdoor temperature", dn="Qvantum QE6",
        m="Qvantum", mo="QE6", dc="temperature", u="°C"),
    ent("sensor.qvantum_supply_temperature", "Supply temperature", dn="Qvantum QE6",
        m="Qvantum", mo="QE6", dc="temperature", u="°C"),
    ent("sensor.qvantum_hot_water_temperature", "Hot water temperature", dn="Qvantum QE6",
        m="Qvantum", mo="QE6", dc="temperature", u="°C"),
    ent("climate.qvantum_heating", "Heating", dn="Qvantum QE6", m="Qvantum", mo="QE6"),
    ent("number.qvantum_room_temp_external", "Room temp external", dn="Qvantum QE6",
        m="Qvantum", mo="QE6"),
    ent("water_heater.qvantum_hot_water", "Hot water", dn="Qvantum QE6", m="Qvantum", mo="QE6"),
]


# ---------------------------------------------------------------- discovery

def test_sigrin_preset_aldrig_husdata():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        hp = discover_house(SIGRIN)["heat_pump"]
    assert hp["driver"] == "ha_entities" and hp["driver"] != "thermia_husdata"
    assert hp["preset"] == "thermia_sigrin" and hp["unverified"] is True
    assert "generic_suggestion" not in hp
    e = hp["entities"]
    assert e["room_target"] == "number.sigrin_comfort_wheel"      # komfortratt före climate
    assert e["water_start"] == "number.sigrin_tap_water_start"
    assert e["water_stop"] == "number.sigrin_tap_water_stop"
    assert e["water_comfort_mode"] == "select.sigrin_tap_water_mode"
    assert e["outdoor_temp"].endswith("outdoor_temperature")
    assert e["indoor_temp"].endswith("room_temperature")
    assert e["forward_temp"].endswith("supply_temperature")
    assert e["return_temp"].endswith("return_temperature")
    assert e["water_temp"].endswith("tap_water_temperature")


@pytest.mark.parametrize("model", ["Genesis", "Calibra", "Atlas", "Sigrin"])
def test_genesis_modeller_aldrig_husdata(model):
    ents = [dict(x, dn=f"Thermia {model}", mo=model) for x in SIGRIN]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        hp = discover_house(ents)["heat_pump"]
    assert hp["driver"] == "ha_entities" and hp["preset"] == "thermia_sigrin"


def test_sigrin_svenska_namn_och_climate_utan_ratt():
    ents = [
        ent("sensor.ute", "Utetemperatur", dc="temperature", u="°C"),
        ent("sensor.rum", "Rumstemperatur", dc="temperature", u="°C"),
        ent("sensor.fram", "Framledningstemperatur", dc="temperature", u="°C"),
        ent("sensor.vv", "Varmvattentemperatur", dc="temperature", u="°C"),
        ent("climate.varme", "Värme"),
        ent("number.vv_start", "Varmvatten starttemperatur"),
        ent("number.vv_stopp", "Varmvatten stopptemperatur"),
    ]
    e = _sigrin_entities(ents)
    assert e["room_target"] == "climate.varme"
    assert e["water_start"] == "number.vv_start" and e["water_stop"] == "number.vv_stopp"
    assert e["outdoor_temp"] == "sensor.ute" and e["indoor_temp"] == "sensor.rum"
    assert e["forward_temp"] == "sensor.fram" and e["water_temp"] == "sensor.vv"


def test_qvantum_preset_bt2_ar_inne_aldrig_generic_eller_nibe():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        hp = discover_house(QVANTUM)["heat_pump"]
    assert hp["driver"] == "ha_entities" and hp["preset"] == "qvantum_qe6"
    assert hp["unverified"] is True and "generic_suggestion" not in hp
    e = hp["entities"]
    assert e["indoor_temp"] == "sensor.qvantum_bt2"               # BT2 = inne
    assert e["forward_temp"] == "sensor.qvantum_supply_temperature"
    assert e["room_target"] == "climate.qvantum_heating"
    assert "room_temp_external" not in " ".join(e.values())       # aldrig börvärde/givare
    assert e["water_heater"] == "water_heater.qvantum_hot_water"


def test_qvantum_utan_enhet_fangas_fore_nibe_bt():
    # Entiteter NIBE-mappningen annars skulle ta (BT1/BT2/BT7) - Qvantum-grenen
    # ligger före den globala BT-sökningen.
    ents = [
        ent("sensor.qvantum_bt1_outdoor", "Qvantum BT1 Outdoor", d=None, dc="temperature", u="°C"),
        ent("sensor.qvantum_bt2", "Qvantum BT2", d=None, dc="temperature", u="°C"),
        ent("sensor.qvantum_bt7_hot_water", "Qvantum BT7 Hot water", d=None, dc="temperature", u="°C"),
        ent("climate.qvantum_heating", "Qvantum Heating", d=None),
    ]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        hp = discover_house(ents)["heat_pump"]
    assert hp["preset"] == "qvantum_qe6" and hp["driver"] == "ha_entities"
    assert hp["entities"]["indoor_temp"] == "sensor.qvantum_bt2"
    assert hp["entities"].get("forward_temp") != "sensor.qvantum_bt2"


def test_qvantum_bt2_supply_namn_blir_inte_framledning():
    e = _qvantum_entities([ent("sensor.bt2_supply", "BT2 Supply temperature",
                               dc="temperature", u="°C")])
    assert "forward_temp" not in e


# ---------------------------------------------------------------- profiler/skugga

def test_pump_shadow_presets():
    assert "thermia_sigrin" in pump_shadow.PRESETS
    assert "qvantum_qe6" in pump_shadow.PRESETS
    assert pump_shadow.applies({"enabled": True, "preset": "thermia_sigrin"})
    assert pump_shadow.applies({"enabled": True, "preset": "qvantum_qe6"})


def test_home_search_profiler_och_husdata_utesluter_genesis():
    sigrin = home_search.match_profile(
        {"kind": "heat_pump", "name": "Thermia Sigrin Modbus", "maker": "Thermia"})
    assert sigrin["id"] == "thermia_sigrin" and sigrin["verified_houses"] == 0
    assert sigrin["driver"] == "ha_entities" and sigrin["pitfalls"]
    genesis = home_search.match_profile(
        {"kind": "heat_pump", "name": "Thermia Genesis", "maker": "Thermia"})
    assert genesis["id"] == "thermia_sigrin"
    qvantum = home_search.match_profile(
        {"kind": "heat_pump", "name": "Qvantum QE6", "maker": "Qvantum"})
    assert qvantum["id"] == "qvantum_qe6" and qvantum["verified_houses"] == 0
    assert "BT2" in qvantum["pitfalls"] and "room_temp_external" in qvantum["pitfalls"]
    husdata = home_search.match_profile(
        {"kind": "heat_pump", "name": "Husdata H66 Thermia Modbus", "maker": "Husdata"})
    assert husdata["id"] == "husdata_thermia"


# ---------------------------------------------------------------- drivrutinen

def test_climate_room_target_skrivs_med_set_climate_temperature():
    d = HaEntitiesHeatPumpDriver({"room_target": "climate.sigrin_heating"})
    with patch("shadow.active", return_value=False), \
            patch.object(homeassistant, "set_climate_temperature", return_value=True) as sct, \
            patch.object(homeassistant, "set_number") as sn:
        assert d.set_room_temp(21.0) is True
    sct.assert_called_once_with("climate.sigrin_heating", 21.0)
    sn.assert_not_called()


def test_kalibrering_ratt_plan_plus_offset_och_klamp_wheel_normal():
    d = HaEntitiesHeatPumpDriver(
        {"room_target": "number.sigrin_comfort_wheel"},
        cfg={"target_offset_c": 1.5, "wheel_normal": 20.0})
    with patch("shadow.active", return_value=False), \
            patch.object(homeassistant, "set_number", return_value=True) as sn:
        assert d.set_room_temp(21.0)          # ratt = 21 + 1,5 = 22,5 inom 20±3
        assert d.set_room_temp(25.0)          # ratt 26,5 kläms till 23,0
        assert d.set_room_temp(15.0)          # ratt 16,5 kläms till 17,0
    assert [c.args[1] for c in sn.call_args_list] == [22.5, 23.0, 17.0]
    # Tillbakaläsningen är kalibrerad till planens skala.
    with patch.object(homeassistant, "_get_numeric_state", return_value=22.5):
        assert d.read_room_target() == 21.0


def test_room_temp_setpoint_i_read_sensors_kalibrerad():
    d = HaEntitiesHeatPumpDriver(
        {"room_target": "number.sigrin_comfort_wheel", "outdoor_temp": "sensor.ute"},
        cfg={"target_offset_c": 1.5})
    states = {"number.sigrin_comfort_wheel": 22.5, "sensor.ute": 2.0}
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch.object(homeassistant, "_states_cache", {}):
        s = d.read_sensors()
    assert s["room_temp_setpoint"] == 21.0 and s["outdoor_temp"] == 2.0


def test_water_heater_bara_stopp_start_arligt_false():
    d = HaEntitiesHeatPumpDriver({"water_heater": "water_heater.qvantum_hot_water"})
    cache = {"water_heater.qvantum_hot_water":
             {"attributes": {"min_temp": 40, "max_temp": 60,
                             "current_temperature": 48.0, "temperature": 55.0}}}
    with patch("shadow.active", return_value=False), \
            patch.object(homeassistant, "_states_cache", cache), \
            patch.object(homeassistant, "call_service", return_value=True) as cs, \
            patch.object(homeassistant, "set_number") as sn:
        assert d.set_water_stop_temp(65.0) is True     # kläms till entitetens max 60
        assert d.set_water_start_temp(50.0) is False   # ingen start att sätta
    cs.assert_called_once_with("water_heater", "set_temperature",
                               {"entity_id": "water_heater.qvantum_hot_water", "temperature": 60.0})
    sn.assert_not_called()
    with patch.object(homeassistant, "_states_cache", cache), \
            patch.object(homeassistant, "_get_numeric_attribute",
                         side_effect=lambda e, a: cache[e]["attributes"].get(a)), \
            patch.object(homeassistant, "_get_numeric_state", return_value=None), \
            patch.object(homeassistant, "_get_raw_state", return_value=None):
        s = d.read_sensors()
    assert s["water_temp"] == 48.0 and s["water_setpoint"] == 55.0
    assert s["water_start_temp"] is None
    assert d.read_water_setpoints() is None            # start kan inte verifieras


def test_water_heater_skugggrindad():
    d = HaEntitiesHeatPumpDriver({"water_heater": "water_heater.sigrin_tap_water"},
                                 cfg={"preset": "thermia_sigrin", "unverified": True})
    with patch("shadow.active", return_value=False), \
            patch("pump_shadow.allowed", return_value=False), \
            patch("shadow.record") as rec, \
            patch.object(homeassistant, "_states_cache", {}), \
            patch.object(homeassistant, "call_service") as cs:
        assert d.set_water_stop_temp(55.0) is True     # journalförs, skickas inte
    cs.assert_not_called()
    rec.assert_called_once()


@pytest.mark.parametrize("mode", ["Smart", "Extra", "Off"])
def test_smart_extra_off_varnas_och_byts_aldrig(mode, capsys):
    d = HaEntitiesHeatPumpDriver(
        {"water_heater": "water_heater.sigrin_tap_water",
         "water_comfort_mode": "select.sigrin_tap_water_mode"})
    with patch("shadow.active", return_value=False), \
            patch.object(homeassistant, "_get_raw_state", return_value=mode), \
            patch.object(homeassistant, "_states_cache", {}), \
            patch.object(homeassistant, "call_service", return_value=True), \
            patch.object(homeassistant, "set_select") as ss:
        assert d.set_water_stop_temp(55.0) is True
        assert d._comfort_mode() == mode.lower()
    ss.assert_not_called()                              # läget rörs aldrig
    out = capsys.readouterr().out
    assert mode in out and "byter aldrig" in out
