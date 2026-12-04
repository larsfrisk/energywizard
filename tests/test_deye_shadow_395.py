"""#395: Deye hybrid loggar ett skuggrecept och skriver inga register."""
import yaml

from discovery import discover_house
from house_config import battery_settings, build_battery_driver
from deye_shadow import describe, observation
from test_solax_modbus_battery import _builder


def _entity(eid, name, dc=None, unit=None, state="40", maker="Deye", device="Deye SUN-5K"):
    return {"e": eid, "n": name, "a": None, "d": "dev_deye", "dn": device,
            "m": maker, "mo": "SUN-5K-SG04LP3", "dc": dc, "u": unit, "st": state}


DEYE = [
    _entity("sensor.deye_battery_soc", "Battery SOC", "battery", "%", "62"),
    _entity("sensor.deye_battery_power", "Battery Power", "power", "W", "-400"),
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


def test_deye_utan_lagen_far_skuggrecept_och_inga_modes():
    battery = discover_house(DEYE)["battery"]
    assert battery["shadow_recipe"] == "deye_hybrid"
    assert battery["maker"] == "Deye"
    assert not (battery.get("generic_suggestion") or {}).get("modes")
    assert "skrivs" in battery["note"].lower()
    assert "395" in battery["note"]


def test_sunsynk_far_samma_recept():
    ents = [
        _entity("sensor.sunsynk_battery_soc", "Battery SOC", "battery", "%", "62",
                maker="Sunsynk", device="Sunsynk 5kW"),
        _entity("sensor.sunsynk_battery_power", "Battery Power", "power", "W", "-400",
                maker="Sunsynk", device="Sunsynk 5kW"),
    ]
    battery = discover_house(ents)["battery"]
    assert battery["shadow_recipe"] == "deye_hybrid"
    assert "Sunsynk" in battery["note"]


def test_annat_marke_far_inte_deyereceptet():
    ents = [
        _entity("sensor.sofar_battery_soc", "Battery SOC", "battery", "%", "62", maker="Sofar", device="Sofar HYD"),
        _entity("sensor.sofar_battery_power", "Battery Power", "power", "W", "-400", maker="Sofar", device="Sofar HYD"),
    ]
    assert discover_house(ents)["battery"].get("shadow_recipe") != "deye_hybrid"


def test_yaml_lamnar_styrningen_i_samarbete():
    text = _builder()({"cars": [], "battery": discover_house(DEYE)["battery"]})
    assert "shadow_recipe: deye_hybrid" in text
    assert "control: samarbete" in text
    assert "\n  modes:" not in text
    driver = build_battery_driver(yaml.safe_load(text))
    assert driver.supported_intents() == set()


def test_tre_lagen_beskrivs_utan_att_hitta_pa_ampere():
    cfg = _cfg()
    auto = describe("auto", None, cfg)
    hold = describe("hold", None, cfg)
    charge = describe("charge", 5000, cfg)
    assert "130 = 1, 146 = 255 och 127 = 20" in auto
    assert "109 = 0, 146 = 255 och 127 = 20" in hold
    assert "130 = 1, 146 = 0, 127 = 100" in charge
    assert "128 = nätets laddström" in charge
    assert "5000" not in charge
    assert describe("charge", 800, cfg) is None
    assert describe("charge", 5000, _cfg(max_charge_w=2500)) is None
    assert describe("discharge", 5000, cfg) is None
    assert describe("idle", None, cfg) is None
    assert describe("auto", 5000, cfg) is None
    assert describe("hold", None, _cfg(reserve_soc=20.4)) is None
    for line in (auto, hold, charge):
        assert line.endswith("Skriver inte.")


def test_samarbete_loggar_minuspris_utan_att_andra_laget():
    cfg = _cfg()
    line = observation("deye_hybrid", _state(price=-0.4), cfg)
    assert "laddar från nätet" in line
    assert "128 = nätets laddström" in line
    assert "5000" not in line
    assert cfg["control"] == "samarbete"


def test_styrlage_och_okant_recept_ar_tysta():
    cfg = _cfg()
    cfg["control"] = "styr"
    assert observation("deye_hybrid", _state(price=-0.4), cfg) is None
    assert observation("sofar_g3", _state(price=-0.4), _cfg()) is None
    assert observation("deye_hybrid", _state(price=-0.4), None) is None


def test_delad_urladdning_vid_sakring_loggas_inte():
    assert observation("deye_hybrid", _state(fuse_state="overload", fuse_excess_a=1), _cfg()) is None


def test_elbil_fran_natet_blir_hall_i_skuggan():
    line = observation("deye_hybrid", _state(ev_charging_grid=True), _cfg())
    assert "håller utan urladdning" in line
    assert "109 = 0" in line


def test_vila_har_inget_register():
    assert observation("deye_hybrid", _state(solar_yield_to="elbilen"), _cfg()) is None
