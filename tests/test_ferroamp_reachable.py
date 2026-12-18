"""#1049: Ferroamp ska gå att nå på riktigt - profilen i Sök i mitt hem
pekade på ferroamp_mqtt (som inte finns i drivrutinsregistret) och sade
"läser, inte styr", fast egen Modbus-drivrutin med styrning finns. Och
guidens Spara (merge_setup_config) ersatte en handuppsatt
ferroamp_modbus-konfiguration med generisk/avstängd generering när
skanningen inte hittade den. Ärligt kvar: overifierad på riktig
hårdvara, skuggläge först, styrning bara med opt-in i YAML.
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))

import home_search
import house_config


def _ferroamp_profile():
    return home_search.match_profile(
        {"kind": "battery", "name": "EnergyHub", "maker": "Ferroamp",
         "paths": [{"source": "mqtt", "detail": "ferroamp"}]})


def test_profil_pekar_pa_riktig_drivrutin_som_kan_styra():
    profile = _ferroamp_profile()
    assert profile and profile["id"] == "ferroamp"
    # ferroamp_mqtt finns inte i registret - profilen måste peka på
    # drivrutinen som faktiskt kan instansieras, för batteri OCH sol.
    assert profile["driver"] == "ferroamp_modbus"
    assert profile["driver"] in house_config.BATTERY_DRIVER_REGISTRY
    assert profile["driver"] in house_config.SOLAR_DRIVER_REGISTRY
    assert profile["can_control"] is True
    # Ärligt overifierad: skuggläge först, aldrig påstådd verifiering.
    assert profile["shadow_first"] is True
    assert profile["verified_houses"] == 0
    assert "skuggläge först" in profile["pitfalls"]
    assert "opt-in" in profile["pitfalls"]
    assert "läser, inte styr" not in profile["pitfalls"]


def test_rekommendationen_ar_skugglage_forst():
    devices = home_search.dedupe([{
        "kind": "battery", "name": "Ferroamp EnergyHub", "maker": "Ferroamp",
        "paths": [{"source": "mqtt", "can_read": True,
                   "detail": "ferroamp"}]}])
    assert devices[0]["profile"]["driver"] == "ferroamp_modbus"
    assert devices[0]["recommendation"]["shadow_first"] is True


BATTERY = {
    "enabled": True, "driver": "ferroamp_modbus", "control": "styr",
    "capacity_kwh": 15, "reserve_soc": 20, "max_power_w": 5000,
    "default_mode_verified": True, "mqtt_control_verified": True,
    "live_control_confirmed": True, "exclusive_owner_confirmed": True,
    "command_transport": "modbus_mqtt_auto",
    "modbus": {"host": "192.0.2.10", "port": 502, "unit_id": 1},
    "mqtt": {"host": "192.0.2.20", "port": 1883},
}
SOLAR = {
    "enabled": True, "driver": "ferroamp_modbus",
    "control_enabled": True, "max_export_w": 7000,
    "modbus": {"host": "192.0.2.10", "port": 502, "unit_id": 1},
}


def test_generisk_eller_avstangd_generering_ror_inte_ferroamp():
    existing = {"battery": copy.deepcopy(BATTERY),
                "solar": copy.deepcopy(SOLAR), "evs": []}
    for generated in (
            # Skanningen hittade bara generiskt batteri/sol.
            {"battery": {"enabled": True, "driver": "generic",
                         "capacity_kwh": 10},
             "solar": {"enabled": True, "driver": "generic_number"},
             "evs": []},
            # Skanningen hittade ingenting: avstängd generering.
            {"battery": {"enabled": False}, "solar": {"enabled": False},
             "evs": []},
            # Tom generering utan drivrutin.
            {"battery": {}, "solar": {}, "evs": []}):
        merged = house_config.merge_setup_config(
            copy.deepcopy(existing), copy.deepcopy(generated))
        assert merged["battery"] == BATTERY
        assert merged["solar"] == SOLAR
    # Befintlig konfiguration muteras aldrig av merge.
    assert existing["battery"] == BATTERY
    assert existing["solar"] == SOLAR


def test_ferroamp_generering_tappar_inte_anslutning_och_verifiering():
    existing = {"battery": copy.deepcopy(BATTERY),
                "solar": copy.deepcopy(SOLAR), "evs": []}
    # Generering som säger ferroamp_modbus men med tomma/standardvärden
    # får uppdatera övrigt, aldrig radera driftsättningen.
    generated = {
        "battery": {"enabled": True, "driver": "ferroamp_modbus",
                    "capacity_kwh": 20, "cycle_cost": 0.42,
                    "command_transport": "modbus",
                    "default_mode_verified": False,
                    "mqtt_control_verified": False,
                    "live_control_confirmed": False,
                    "exclusive_owner_confirmed": False,
                    "modbus": {}, "mqtt": {}},
        "solar": {"enabled": True, "driver": "ferroamp_modbus",
                  "control_enabled": False, "modbus": {}},
        "evs": []}
    merged = house_config.merge_setup_config(existing, generated)
    bat = merged["battery"]
    assert bat["cycle_cost"] == 0.42            # genereringen får uppdatera
    assert bat["capacity_kwh"] == 15            # befintlig storlek behålls
    assert bat["modbus"] == BATTERY["modbus"]
    assert bat["mqtt"] == BATTERY["mqtt"]
    assert bat["command_transport"] == "modbus_mqtt_auto"
    assert bat["default_mode_verified"] is True
    assert bat["mqtt_control_verified"] is True
    assert bat["live_control_confirmed"] is True
    assert bat["exclusive_owner_confirmed"] is True
    assert merged["solar"]["modbus"] == SOLAR["modbus"]
    assert merged["solar"]["control_enabled"] is True


def test_verifiering_kan_slas_pa_och_drivrutin_byts_uttryckligen():
    # Driftsättning som genererar verified: true blockeras inte av ett
    # gammalt false i filen.
    existing = {"battery": {**copy.deepcopy(BATTERY),
                            "default_mode_verified": False}, "evs": []}
    generated = {"battery": {"enabled": True, "driver": "ferroamp_modbus",
                             "default_mode_verified": True}, "evs": []}
    merged = house_config.merge_setup_config(existing, generated)
    assert merged["battery"]["default_mode_verified"] is True
    assert merged["battery"]["modbus"] == BATTERY["modbus"]

    # Uttryckligt byte till en annan namngiven drivrutin är användarens
    # val, inte skanningens generiska gissning - det ska fortfarande gå.
    generated = {"battery": {"enabled": True, "driver": "huawei",
                             "capacity_kwh": 10}, "evs": []}
    merged = house_config.merge_setup_config(
        {"battery": copy.deepcopy(BATTERY), "evs": []}, generated)
    assert merged["battery"] == generated["battery"]
