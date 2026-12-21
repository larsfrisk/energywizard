"""SolaX först, sedan Solis: profiler i Sök i mitt hem, ärlig
skugglägesnotis på preseten, installerad kapacitet som storlek (aldrig
laddnivå i %) och adapterdeklaration med shadow_first."""
import adapter_contract as ac
from discovery import discover_house
from home_search import match_profile
from test_solax_modbus_battery import SOLAX, _gen2
from test_solis_battery import SOLIS


def test_solax_profil_i_sok_i_mitt_hem():
    profile = match_profile({"kind": "battery", "maker": "SolaX",
                             "name": "SolaX X3-Hybrid"})
    assert profile["id"] == "solax_battery"
    assert profile["verified_houses"] == 0 and profile["shadow_first"]
    assert "avstängd som standard" in profile["pitfalls"]
    # Solprofilen för samma växelriktare får inte bli batteriprofilen:
    # den känns igen som sol ur märkesregistret (#1018), med egen nivå.
    solar = match_profile({"kind": "solar", "maker": "SolaX"})
    assert solar["kind"] == "solar" and solar["id"] != "solax_battery"
    assert solar["level"] == "styrbar_skugglage"


def test_solis_profil_i_sok_i_mitt_hem():
    profile = match_profile({"kind": "battery", "maker": "Solis",
                             "name": "Solis S6-EH3P"})
    assert profile["id"] == "solis_battery"
    assert profile["verified_houses"] == 0 and profile["shadow_first"]
    assert "Storage Mode rörs aldrig" in profile["pitfalls"]
    assert "SolisCloud" in profile["pitfalls"]


def test_solax_preset_sager_skugglage_forst():
    battery = discover_house(SOLAX)["battery"]
    assert battery["control_preset"] == "solax_modbus_solax"
    assert "inte verifierad" in battery["note"]
    assert "skuggläge" in battery["note"]


def test_solis_preset_sager_skugglage_forst():
    battery = discover_house(SOLIS)["battery"]
    assert battery["control_preset"] == "solis_modbus"
    assert "inte verifierad" in battery["note"]
    assert "Storage Mode rörs aldrig" in battery["note"]


def test_installerad_kapacitet_ar_storlek_laddniva_ar_det_inte():
    cap = {**SOLAX[0], "e": "sensor.solax_battery_system_installed_capacity",
           "n": "Solax Battery System Installed Capacity",
           "dc": "energy", "u": "kWh", "st": "11.6"}
    battery = discover_house(SOLAX + [cap])["battery"]
    assert battery["battery_kwh_suggestion"] == 11.6
    # Utan kapacitetsentitet: ingen storlek gissas ur laddnivån 70 %.
    assert "battery_kwh_suggestion" not in discover_house(SOLAX)["battery"]


def test_adapterdeklarationer_shadow_first():
    for preset in ("solax_modbus_solax", "solax_modbus_gen2", "solis_modbus"):
        decl = ac.preset_declaration(preset)
        assert decl["shadow_first"] and decl["can_control"]
        assert decl["verification"] == "beta"
        assert ac.validate_declaration(decl) == []
    assert ac.preset_declaration("okand") is None


def test_gen2_preset_oförändrad():
    battery = discover_house(_gen2("dev_a", 1) + _gen2("dev_b", 2))["battery"]
    assert battery["control_preset"] == "solax_modbus_gen2"
    assert "vidöppna" in battery["note"]
