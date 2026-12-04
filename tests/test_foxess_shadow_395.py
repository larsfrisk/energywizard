"""#395: FoxESS H3 loggar ett skuggrecept och skriver inga register."""
import yaml

from discovery import discover_house
from foxess_shadow import describe, observation
from house_config import battery_settings, build_battery_driver
from i18n_py import tr
from test_foxess_battery import CLOUD, MODBUS
from test_solax_modbus_battery import _builder


def _entity(eid, name, dc=None, unit=None, state="40", maker="FoxESS", device="FoxESS H3"):
    return {"e": eid, "n": name, "a": None, "d": "dev_fox_ro", "dn": device,
            "m": maker, "mo": "H3", "dc": dc, "u": unit, "st": state}


READ_ONLY = [
    _entity("sensor.fox_h3_soc", "Battery SOC", "battery", "%", "61"),
    _entity("sensor.fox_h3_power", "Battery Power", "power", "W", "-300"),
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


def test_foxess_utan_lagen_far_skuggrecept():
    battery = discover_house(READ_ONLY)["battery"]
    assert battery["shadow_recipe"] == "foxess_h3"
    assert battery["maker"] == "FoxESS"
    assert not (battery.get("generic_suggestion") or {}).get("modes")
    assert "skrivs" in battery["note"].lower()
    assert "395" in battery["note"]


def test_fox_ess_med_mellanslag_far_samma_recept():
    ents = [
        _entity("sensor.fox_ess_soc", "Battery SOC", "battery", "%", "40",
                maker="Fox ESS", device="Fox ESS Hybrid"),
        _entity("sensor.fox_ess_power", "Battery Power", "power", "W", "0",
                maker="Fox ESS", device="Fox ESS Hybrid"),
    ]
    assert discover_house(ents)["battery"]["shadow_recipe"] == "foxess_h3"


def test_kanda_lagen_styrs_som_forut_utan_skuggrecept():
    assert "shadow_recipe" not in discover_house(MODBUS)["battery"]
    assert discover_house(MODBUS)["battery"]["control_preset"] == "foxess_modbus"
    assert "shadow_recipe" not in discover_house(CLOUD)["battery"]
    assert discover_house(CLOUD)["battery"]["control_preset"] == "foxess_cloud"


def test_annat_batteri_far_inte_receptet():
    ents = [
        _entity("sensor.other_soc", "Battery SOC", "battery", "%", "50",
                maker="Okänt", device="Husbatteri"),
        _entity("sensor.other_power", "Battery Power", "power", "W", "100",
                maker="Okänt", device="Husbatteri"),
    ]
    assert "shadow_recipe" not in discover_house(ents)["battery"]


def test_yaml_lamnar_styrningen_i_samarbete():
    text = _builder()({"cars": [], "battery": discover_house(READ_ONLY)["battery"]})
    assert "shadow_recipe: foxess_h3" in text
    assert "control: samarbete" in text
    assert "\n  modes:" not in text
    driver = build_battery_driver(yaml.safe_load(text))
    assert driver.supported_intents() == set()


def test_bara_tva_lagen_beskrivs():
    cfg = _cfg()
    assert "44000 = 0 och 41000 = 0" in describe("auto", None, cfg)
    assert "41008 = 0" in describe("hold", None, cfg)
    assert "30 s" in describe("hold", None, cfg)
    assert describe("charge", 5000, cfg) is None
    assert describe("discharge", 5000, cfg) is None
    assert describe("idle", None, cfg) is None
    assert describe("auto", 5000, cfg) is None
    assert describe("hold", 5000, cfg) is None
    assert describe("auto", None, None) is None
    for line in (describe("auto", None, cfg), describe("hold", None, cfg)):
        assert line.endswith("Skriver inte.")


def test_samarbete_loggar_sjalvforbrukning_utan_att_andra_laget():
    cfg = _cfg()
    line = observation("foxess_h3", _state(), cfg)
    assert "självförbrukning" in line
    assert "44000 = 0" in line
    assert cfg["control"] == "samarbete"


def test_minuspris_och_sakring_har_ingen_rad():
    assert observation("foxess_h3", _state(price=-0.4), _cfg()) is None
    assert observation("foxess_h3", _state(fuse_state="overload", fuse_excess_a=10), _cfg()) is None


def test_elbil_fran_natet_blir_hall_i_skuggan():
    line = observation("foxess_h3", _state(ev_charging_grid=True), _cfg())
    assert "håller utan urladdning" in line
    assert "41008 = 0" in line
    assert "30 s" in line


def test_vila_har_ingen_rad():
    assert observation("foxess_h3", _state(solar_yield_to="elbilen"), _cfg()) is None


def test_styrlage_och_okant_recept_ar_tysta():
    cfg = _cfg()
    cfg["control"] = "styr"
    assert observation("foxess_h3", _state(), cfg) is None
    assert observation("alphaess_smile", _state(), _cfg()) is None
    assert observation("foxess_h3", _state(), None) is None


def test_loggraden_oversatts():
    cfg = _cfg()
    assert tr(describe("auto", None, cfg), "en") == (
        "FoxESS shadow: self-consumption, register 44000 = 0 and 41000 = 0. Does not write.")
    assert "Nezapisuje" in tr(describe("hold", None, cfg), "cs")
    assert "41008" in tr(describe("hold", None, cfg), "en")
    note = discover_house(READ_ONLY)["battery"]["note"]
    assert "No registers are written" in tr(note, "en")
