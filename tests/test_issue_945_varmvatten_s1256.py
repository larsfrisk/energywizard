"""#945: NIBE S1256 - BT5/BT6/BT7 var för sig, inte en av dem.

Användarens entiteter: sensor.hot_water_start_bt5_32015 (startgivare),
sensor.hot_water_charging_bt6_30010 (laddning), sensor.hot_water_top_bt7_30009
(topp). BT-koden står mellan understreck i entity-id:t och parameternumren är
S-seriens (30009/30010/32015), inte F-seriens 40013/40014 - guiden missade dem,
och BT5 fanns inte som val alls. BT5 är en temperaturgivare, aldrig
startbörvärdet: laddnivån räknas mot start/stopp-number-entiteterna (#938).
"""
import ast
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import homeassistant  # noqa: E402
from discovery import _nibe_bt_entities  # noqa: E402
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BT5 = "sensor.hot_water_start_bt5_32015"
BT6 = "sensor.hot_water_charging_bt6_30010"
BT7 = "sensor.hot_water_top_bt7_30009"


def ent(e, n=None, dc="temperature", u="°C", st="50"):
    return {"e": e, "n": n or e, "a": None, "d": "dev_s1256", "dn": "S1256",
            "m": "NIBE", "mo": "S1256", "dc": dc, "u": u, "st": st}


S1256 = [
    ent("sensor.outdoor_temperature_bt1_40004", st="2"),
    ent("sensor.supply_line_bt2_40008", st="35"),
    ent(BT5, "Hot water start (BT5)", st="44"),
    ent(BT6, "Hot water charging (BT6)", st="48"),
    ent(BT7, "Hot water top (BT7)", st="52"),
    # Börvärdena är number-entiteter med omvänd ordning i namnet, utan F-seriens register.
    ent("number.hot_water_start_temperature_normal", "Hot water start temperature Normal", dc=None, u="°C", st="45"),
    ent("number.hot_water_stop_temperature_normal", "Hot water stop temperature Normal", dc=None, u="°C", st="55"),
    ent("number.hot_water_stop_temperature_periodic", "Hot water stop temperature Periodic", dc=None, u="°C", st="65"),
]


def test_guiden_hittar_bt5_bt6_bt7_var_for_sig_pa_s1256():
    got = _nibe_bt_entities(S1256)
    assert got["water_temp_start"] == BT5
    assert got["water_temp_mid"] == BT6
    assert got["water_temp_top"] == BT7
    assert got["water_temp"] == BT7                      # huvudgivare: topp, som förut
    # BT5-givaren kopplas aldrig som startbörvärde; det är number-entiteten.
    assert got["water_start"] == "number.hot_water_start_temperature_normal"
    assert got["water_stop"] == "number.hot_water_stop_temperature_normal"
    assert "periodic" not in " ".join(got.values())


def test_guiden_hittar_s_serien_pa_parameternummer_utan_bt_kod():
    ents = [ent("sensor.outdoor_40004", "Outdoor"), ent("sensor.supply_40008", "Supply"),
            ent("sensor.tank_a_32015", "Tank A"), ent("sensor.tank_b_30010", "Tank B"),
            ent("sensor.tank_c_30009", "Tank C")]
    got = _nibe_bt_entities(ents)
    assert (got["water_temp_start"], got["water_temp_mid"], got["water_temp_top"]) == (
        "sensor.tank_a_32015", "sensor.tank_b_30010", "sensor.tank_c_30009")


def test_bt_kod_mellan_understreck_och_bt1_matchar_inte_bt10():
    ents = [ent("sensor.ute_bt10_40004", "Ute"), ent("sensor.fram_bt2", "Fram"),
            ent(BT7, "Topp")]
    got = _nibe_bt_entities(ents)
    assert got["water_temp_top"] == BT7
    # BT10 är inte BT1: ute kommer från parameternumret, inte från koden.
    assert got["outdoor_temp"] == "sensor.ute_bt10_40004"


def _read(entities, states):
    d = HaEntitiesHeatPumpDriver(entities)
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch.object(homeassistant, "_get_raw_state", return_value=None):
        return d.read_sensors()


def test_drivern_laser_bt5_bt6_bt7_och_borvarden_var_for_sig():
    ents = {"water_temp_start": BT5, "water_temp_mid": BT6, "water_temp_top": BT7,
            "water_start": "number.hot_water_start_temperature_normal",
            "water_stop": "number.hot_water_stop_temperature_normal"}
    s = _read(ents, {BT5: 44.0, BT6: 48.0, BT7: 52.0,
                     ents["water_start"]: 45.0, ents["water_stop"]: 55.0})
    assert (s["water_temp_start"], s["water_temp_mid"], s["water_temp_top"]) == (44.0, 48.0, 52.0)
    assert s["water_temp"] == 52.0                       # huvudgivare topp
    assert s["water_start_temp"] == 45.0 and s["water_setpoint"] == 55.0


def test_bakatkompatibel_bara_huvudgivare_eller_bara_bt5():
    # Gammal konfiguration med bara water_temp fungerar exakt som förut.
    s = _read({"water_temp": BT7}, {BT7: 51.0})
    assert s["water_temp"] == 51.0 and s["water_temp_start"] is None
    # Bara BT5 vald: den blir huvudgivare i stället för ingen varmvatten alls.
    s = _read({"water_temp_start": BT5}, {BT5: 43.0})
    assert s["water_temp"] == 43.0 and s["water_temp_start"] == 43.0


def test_loggern_har_kolumner_for_bt7_och_bt5():
    import logger
    cols = {c for c, _ in logger._SENSOR_LOG_COLUMNS}
    assert {"water_temp_top", "water_temp_mid", "water_temp_start_sensor"} <= cols
    src = (ROOT / "smartbox" / "logger.py").read_text(encoding="utf-8")
    assert '"water_temp_start_sensor": p.get("water_temp_start")' in src


def _overview_helpers():
    """_heat_battery/_hot_water ur webdashboard/app.py utan att importera hela appen."""
    tree = ast.parse((ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8"))
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)
           and n.name in ("_heat_battery", "_hot_water")]
    ns = {"_n": lambda v: float(v) if isinstance(v, (int, float)) else None}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "app.py", "exec"), ns)
    return ns["_heat_battery"], ns["_hot_water"]


def test_laddniva_kraver_borvarden_givarna_visas_anda():
    heat_battery, hot_water = _overview_helpers()
    row = {"water_temp": 52.0, "water_temp_top": 52.0, "water_temp_mid": 48.0,
           "water_temp_start_sensor": 44.0, "water_start_temp": None, "water_setpoint": None,
           "compressor_running": 0}
    assert heat_battery(row) is None                     # ingen påhittad laddnivå ur BT5
    assert hot_water(row) == {"bt5": 44.0, "bt6": 48.0, "bt7": 52.0,
                              "start_setpoint": None, "stop_setpoint": None}
    row.update(water_start_temp=45.0, water_setpoint=55.0)
    hb = heat_battery(row)
    assert hb["charge_pct"] == 70.0 and hb["floor"] == 45.0 and hb["ceiling"] == 55.0
    assert hot_water(row)["start_setpoint"] == 45.0


def test_ui_valjare_hjalp_och_oversattningar():
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert '["water_temp_start", "Varmvatten startgivare (BT5, valfri)", "temperature"]' in js
    assert '["water_temp_top", "Varmvatten topp (BT7, valfri)", "temperature"]' in js
    assert '["water_temp_mid", "Varmvatten laddning (BT6, valfri)", "temperature"]' in js
    assert "hotWaterSensorsHtml(d.hot_water)" in js
    assert "Hjälp: varmvatten och givare" in js and "hotWaterHelpUrl()" in js
    for lang in ("en", "cs"):
        d = json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        for key in ("Varmvatten startgivare (BT5, valfri)", "Varmvatten topp (BT7)",
                    "Varmvatten laddning (BT6)", "Varmvatten start, börvärde",
                    "Hjälp: varmvatten och givare",
                    "NIBE via Home Assistant (givare och varmvatten)"):
            assert key in d, (lang, key)
    for doc in ("docs/kunskapsbank/styra-varmepump-efter-elpris.html",
                "docs/en/kunskapsbank/controlling-a-heat-pump-by-price.html"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert BT5 in text and BT6 in text and BT7 in text, doc
