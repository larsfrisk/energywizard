"""Huawei LUNA2000: riktig drivrutin med håll, discovery-förslag och migrering
av befintliga generiska configar (Anton Solinen, LUNA2000-5KW-C0)."""
from discovery import discover_house
from house_config import build_battery_driver
from drivers.battery_huawei import HuaweiBatteryDriver
from drivers.battery_generic import GenericBatteryDriver


def E(e, n, d="hwbat", m="Huawei", dc=None, u=None, st="50"):
    return {"e": e, "n": n, "a": None, "d": d, "dn": m, "m": m, "mo": "LUNA2000-5KW-C0",
            "dc": dc, "u": u, "st": st}


def test_discovery_foreslar_huawei_drivrutin_med_granser():
    b = discover_house([
        E("sensor.hw_soc", "Batteries State of capacity", dc="battery", u="%"),
        E("sensor.hw_p", "Batteries Charge/Discharge power", dc="power", u="W"),
        E("number.hw_max_dis", "Batteries Maximum discharging power", u="W", st="5000"),
        E("number.hw_max_chg", "Batteries Maximum charging power", u="W", st="5000"),
    ])["battery"]
    gs = b["generic_suggestion"]
    assert gs["driver"] == "huawei" and gs["preset"] == "huawei_solar"
    assert gs["entities"]["device_id"] == "hwbat"
    assert gs["entities"]["max_discharge_power"] == "number.hw_max_dis"
    assert gs["entities"]["max_charge_power"] == "number.hw_max_chg"


def test_discovery_utan_granser_sager_det_rakt_ut():
    b = discover_house([
        E("sensor.hw_soc", "Batteries State of capacity", dc="battery", u="%"),
        E("sensor.hw_p", "Batteries Charge/Discharge power", dc="power", u="W"),
    ])["battery"]
    assert b["generic_suggestion"]["driver"] == "huawei"
    assert "parameter configuration" in b["note"] and "håll stöds inte" in b["note"]


def test_gammal_generisk_config_far_huawei_drivrutinen():
    cfg = {"battery": {"enabled": True, "driver": "generic", "preset": "huawei_solar",
                       "entities": {"soc": "sensor.hw_soc", "power": "sensor.hw_p"},
                       "modes": {"charge": {"service": "huawei_solar.forcible_charge",
                                            "data": {"device_id": "hwbat", "duration": 30},
                                            "power_field": "power"}}}}
    d = build_battery_driver(cfg)
    assert isinstance(d, HuaweiBatteryDriver)
    assert d._device_id == "hwbat"


def test_ny_config_och_annan_generisk_orord():
    cfg = {"battery": {"enabled": True, "driver": "huawei",
                       "entities": {"soc": "sensor.hw_soc", "device_id": "hwbat"}}}
    assert isinstance(build_battery_driver(cfg), HuaweiBatteryDriver)
    cfg = {"battery": {"enabled": True, "driver": "generic",
                       "entities": {"soc": "sensor.x"}, "modes": {"auto": "Self Use"}}}
    d = build_battery_driver(cfg)
    assert isinstance(d, GenericBatteryDriver) and not isinstance(d, HuaweiBatteryDriver)
