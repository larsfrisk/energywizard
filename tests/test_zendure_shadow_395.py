"""#395: Zendure Solarflow loggar ett skuggrecept och skriver ingenting."""
import yaml

from discovery import discover_house
from house_config import battery_settings, build_battery_driver
from i18n_py import tr
from test_solax_modbus_battery import _builder
from zendure_shadow import describe, observation


def _entity(eid, name, dc=None, unit=None, state="40", maker="Zendure", device="Zendure SolarFlow", model="SolarFlow"):
    return {"e": eid, "n": name, "a": None, "d": "dev_zendure", "dn": device,
            "m": maker, "mo": model, "dc": dc, "u": unit, "st": state}


READ_ONLY = [
    _entity("sensor.zendure_battery_soc", "Battery SOC", "battery", "%", "55"),
    _entity("sensor.zendure_battery_power", "Battery Power", "power", "W", "-300"),
]


def _cfg(**extra):
    battery = {"enabled": True, "control": "samarbete", "max_power_w": 5000, "capacity_kwh": 10}
    battery.update(extra)
    return battery_settings({"battery": battery})


def _state(**extra):
    state = {"soc": 40, "price": 1.2, "meter_fresh": True, "avg_net_w": 800, "battery_w": 0,
             "prices_rest_of_day": [1.2, 1.2, 1.2]}
    state.update(extra)
    return state


def test_zendure_utan_lagen_far_skuggrecept_och_inga_modes():
    battery = discover_house(READ_ONLY)["battery"]
    assert battery["shadow_recipe"] == "zendure_solarflow"
    assert battery["maker"] == "Zendure"
    assert not (battery.get("generic_suggestion") or {}).get("modes")
    assert "skrivs" in battery["note"].lower()
    assert "395" in battery["note"]


def test_solarflow_far_samma_recept():
    ents = [
        _entity("sensor.solarflow_soc", "Battery SOC", "battery", "%", "44",
                maker="Okänt", device="SolarFlow Hub"),
        _entity("sensor.solarflow_power", "Battery Power", "power", "W", "0",
                maker="Okänt", device="SolarFlow Hub"),
    ]
    assert discover_house(ents)["battery"]["shadow_recipe"] == "zendure_solarflow"


def test_annat_batteri_far_inte_receptet():
    ents = [
        _entity("sensor.other_soc", "Battery SOC", "battery", "%", "50",
                maker="Okänt", device="Husbatteri", model="HB"),
        _entity("sensor.other_power", "Battery Power", "power", "W", "100",
                maker="Okänt", device="Husbatteri", model="HB"),
    ]
    assert "shadow_recipe" not in discover_house(ents)["battery"]


def test_yaml_lamnar_styrningen_i_samarbete():
    text = _builder()({"cars": [], "battery": discover_house(READ_ONLY)["battery"]})
    assert "shadow_recipe: zendure_solarflow" in text
    assert "control: samarbete" in text
    assert "\n  modes:" not in text
    driver = build_battery_driver(yaml.safe_load(text))
    assert driver.supported_intents() == set()


def test_fyra_lagen_beskrivs_och_resten_tigs():
    cfg = _cfg()
    auto = describe("auto", None, cfg)
    hold = describe("hold", None, cfg)
    charge = describe("charge", 5000, cfg)
    discharge = describe("discharge", 5000, cfg)
    assert "smartMode 0" in auto and "acMode 2" in auto and "inputLimit 0" in auto
    assert "smartMode 1" in hold and "håller utan urladdning" in hold
    assert "acMode 1" in charge and "enhetens laddeffekt" in charge
    assert "urladdeffekt" in discharge and "Zendure-appen" in discharge
    assert describe("charge", 800, cfg) is None
    assert describe("charge", 2500, _cfg(max_charge_w=2500)) is None
    assert describe("charge", 5000, _cfg(max_charge_w=2500)) is None
    assert describe("discharge", 800, cfg) is None
    assert describe("discharge", 5000, _cfg(max_discharge_w=2500)) is None
    assert describe("idle", None, cfg) is None
    assert describe("auto", 5000, cfg) is None
    assert describe("hold", 5000, cfg) is None
    for line in (auto, hold, charge, discharge):
        assert line.endswith("Skriver inte.")
        assert "http" not in line and "serial" not in line.lower()


def test_samarbete_loggar_minuspris_utan_att_andra_laget():
    cfg = _cfg()
    line = observation("zendure_solarflow", _state(price=-0.4), cfg)
    assert "laddar från nätet" in line
    assert "acMode 1" in line
    assert cfg["control"] == "samarbete"


def test_styrlage_och_okant_recept_ar_tysta():
    cfg = _cfg()
    cfg["control"] = "styr"
    assert observation("zendure_solarflow", _state(price=-0.4), cfg) is None
    assert observation("saj_h2", _state(price=-0.4), _cfg()) is None
    assert observation("zendure_solarflow", _state(price=-0.4), None) is None


def test_delad_sakringsurladdning_loggas_inte_men_hel_effekt_gor_det():
    assert observation("zendure_solarflow", _state(fuse_state="overload", fuse_excess_a=1), _cfg()) is None
    line = observation("zendure_solarflow", _state(fuse_state="overload", fuse_excess_a=10), _cfg())
    assert "laddar ur till nätet" in line


def test_export_av_gor_inte_en_hel_urladdning():
    assert observation("zendure_solarflow", _state(fuse_state="overload", fuse_excess_a=10),
                       _cfg(allow_export=False)) is None


def test_elbil_fran_natet_blir_hall_i_skuggan():
    line = observation("zendure_solarflow", _state(ev_charging_grid=True), _cfg())
    assert "håller utan urladdning" in line
    assert "smartMode 1" in line


def test_vila_har_inget_lage():
    assert observation("zendure_solarflow", _state(solar_yield_to="elbilen"), _cfg()) is None


def test_loggraden_oversatts():
    assert tr(describe("auto", None, _cfg()), "en").startswith("Zendure shadow: self-consumption")
    assert "Nezapisuje" in tr(describe("hold", None, _cfg()), "cs")
    note = discover_house(READ_ONLY)["battery"]["note"]
    assert "Nothing is written" in tr(note, "en")
