"""#644: NIBE S1156 via Home Assistant. Driftprioritering och momentan effekt
delar pumpens el på värme, varmvatten och övrigt."""
import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

from discovery import _nibe_bt_entities
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver
import pump_duty


def test_texten_fran_nibe():
    assert pump_duty.classify("Varmvatten") == "hot_water"
    assert pump_duty.classify("Varvatten") == "hot_water"
    assert pump_duty.classify("Värme") == "heat"
    assert pump_duty.classify("Hot water") == "hot_water"
    assert pump_duty.classify("Heating") == "heat"
    assert pump_duty.classify("Pool") == "other"
    assert pump_duty.classify("Värme och varmvatten") is None
    assert pump_duty.classify("Av") is None
    assert pump_duty.classify("unknown") is None
    assert pump_duty.classify("") is None


def test_lag_effekt_ar_ovrigt_och_noll_delas_inte():
    assert pump_duty.assign("heat", 963) == "heat"
    assert pump_duty.assign("hot_water", 963) == "hot_water"
    assert pump_duty.assign("heat", 40) == "other"
    assert pump_duty.assign("other", 800) == "other"
    assert pump_duty.assign("heat", 0) is None
    assert pump_duty.assign(None, 963) is None
    assert pump_duty.assign("heat", None) is None


def test_remsan_foljer_elen_och_tillsatsen_vinner():
    assert pump_duty.slot_mode(0, 1, 9000, 100, 0, 10, 0, 1) == "aux1"
    assert pump_duty.slot_mode(0, 0, 100, 5000, 40, 10, 0, 0) == "hotwater"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 10, 1, 1) == "idle"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 0, 1, 1) == "hotwater"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 0, 0, 1) == "heat"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 0, 0, 0) == "idle"


_BASE = dict(dc="temperature", u="°C", d="dev", m="NIBE")


def test_skanningen_kopplar_registren_men_inte_en_energimatare():
    ents = [{"e": "sensor.nibe_bt1", "n": "Ute (BT1)", **_BASE},
            {"e": "sensor.nibe_bt2", "n": "Fram (BT2)", **_BASE},
            {"e": "sensor.driftprioritering_eb100_ep14_14950", "n": "Driftprioritering",
             "dc": None, "u": None, "d": "dev", "m": "NIBE"},
            {"e": "sensor.momentan_anvand_effekt_22130", "n": "Momentan använd effekt",
             "dc": "power", "u": "W", "d": "dev", "m": "NIBE"},
            {"e": "sensor.nibe_energi_varmvatten", "n": "Energi varmvatten",
             "dc": "energy", "u": "kWh", "d": "dev", "m": "NIBE"}]
    got = _nibe_bt_entities(ents)
    assert got["duty"] == "sensor.driftprioritering_eb100_ep14_14950"
    assert got["power_w"] == "sensor.momentan_anvand_effekt_22130"


def test_utan_temperaturgivare_hittas_ingen_pump():
    ents = [{"e": "sensor.driftprioritering_eb100_ep14_14950", "n": "Driftprioritering",
             "dc": None, "u": None, "d": "dev", "m": "NIBE"},
            {"e": "sensor.momentan_anvand_effekt_22130", "n": "Momentan använd effekt",
             "dc": "power", "u": "W", "d": "dev", "m": "NIBE"}]
    assert _nibe_bt_entities(ents) == {}


STATES = {"sensor.momentan_anvand_effekt_22130": {"state": "963", "attributes": {"unit_of_measurement": "W"}},
          "sensor.driftprioritering_eb100_ep14_14950": {"state": "Varmvatten", "attributes": {}},
          "sensor.ute": {"state": "3", "attributes": {}},
          "sensor.varme_w": {"state": "1000", "attributes": {"unit_of_measurement": "W"}},
          "sensor.vv_w": {"state": "200", "attributes": {"unit_of_measurement": "W"}}}


def _num(entity):
    try:
        return float(STATES[entity]["state"])
    except (KeyError, ValueError):
        return None


def _raw(entity):
    state = (STATES.get(entity) or {}).get("state")
    return None if state in (None, "", "unknown", "unavailable") else state


def _drv(**entities):
    return HaEntitiesHeatPumpDriver({"outdoor_temp": "sensor.ute", **entities})


def test_drivrutinen_sager_varmvatten_vid_963_w():
    with patch("homeassistant._get_numeric_state", side_effect=_num), \
            patch("homeassistant._get_raw_state", side_effect=_raw), \
            patch("homeassistant._states_cache", STATES):
        out = _drv(power_w="sensor.momentan_anvand_effekt_22130",
                   duty="sensor.driftprioritering_eb100_ep14_14950").read_sensors()
    assert out["compressor_power_w"] == 963.0
    assert out["pump_duty"] == "hot_water"


def test_utan_lage_eller_med_tva_effektgivare_delas_inget():
    with patch("homeassistant._get_numeric_state", side_effect=_num), \
            patch("homeassistant._get_raw_state", side_effect=_raw), \
            patch("homeassistant._states_cache", STATES):
        only_power = _drv(power_w="sensor.momentan_anvand_effekt_22130").read_sensors()
        split_meters = _drv(power_w=["sensor.varme_w", "sensor.vv_w"],
                            duty="sensor.driftprioritering_eb100_ep14_14950").read_sensors()
    assert only_power["compressor_power_w"] == 963.0 and only_power["pump_duty"] is None
    assert split_meters["compressor_power_w"] == 1200.0 and split_meters["pump_duty"] is None


def test_varmepumpskortet_far_lage_och_dagens_kwh():
    root = Path(__file__).resolve().parent.parent
    mod = sys.modules.get("webdashboard_app")
    if mod is None:
        cwd = os.getcwd()
        os.chdir(root / "webdashboard")
        try:
            spec = importlib.util.spec_from_file_location("webdashboard_app", root / "webdashboard" / "app.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["webdashboard_app"] = mod
            spec.loader.exec_module(mod)
        finally:
            os.chdir(cwd)
    today = {"heat_kwh": 4.2, "hot_water_kwh": 1.5, "other_kwh": 0.2}
    block = mod._pump_block({"compressor_power_w": 963, "pump_duty": "hot_water"}, today)
    assert block["duty"] == "hot_water" and block["compressor_power_w"] == 963
    assert block["today"] == today
    assert mod._pump_block({})["duty"] is None
    assert mod._pump_block({"pump_duty": "okänt"})["duty"] is None


def test_remsan_rymmer_inte_mer_an_fonstret_752():
    """#752: 145 tiominutersrutor i ett 24-timmarsfönster gav "Värme 24 h 10 min" i förklaringen."""
    slots = [{"t": i * 600, "m": "heat"} for i in range(145)]
    trimmed = pump_duty.trim_slots(slots, 24)
    assert len(trimmed) == 144
    assert trimmed[0]["t"] == 600 and trimmed[-1]["t"] == 144 * 600
    assert len(pump_duty.trim_slots(slots, 72)) == 145          # större fönster rörs inte
    assert pump_duty.trim_slots([], 24) == []


def test_slot_mode_hgw():
    """#587: HGW vinner över värme/varmvatten men inte över tillsats; utan rapporterad
    hgw (0/None) ändras ingenting."""
    assert pump_duty.slot_mode(0, 0, 100, 5000, 0, 10, 0, 1, hgw=1) == "hgw"
    assert pump_duty.slot_mode(0, 1, 0, 0, 0, 0, 0, 1, hgw=1) == "aux1"
    assert pump_duty.slot_mode(1, 1, 0, 0, 0, 0, 0, 1, hgw=1) == "aux2"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 0, 0, 1, hgw=None) == "heat"
    assert pump_duty.slot_mode(0, 0, 0, 0, 0, 0, 0, 1) == "heat"
