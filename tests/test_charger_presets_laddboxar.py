"""Namngivna discovery-presets för Wallbox, NexBlue, Charge Amps, GARO och DEFA.

Entitetsnamnen är integrationernas dokumenterade engelska namn (HA:s
officiella wallbox/nexblue-dokumentation, hass-chargeamps/garo_wallbox/
ha-defa-power README) plus svenska begrepp för samma sak. Ingen riktig
hårdvara: syntetiska HA-svar, samma form som /api/template ger.
"""
from unittest.mock import patch

from discovery import discover_house


def _ent(e, n, d, m, mo=None, dn=None, dc=None, u=None, st="0", options=None, ids=None):
    row = {"e": e, "n": n, "a": "Garage", "d": d, "dn": dn or m, "m": m,
           "mo": mo, "dc": dc, "u": u, "st": st, "ids": ids}
    if options is not None:
        row["options"] = options
    return row


def _charger(entities):
    chargers = discover_house(entities)["chargers"]
    assert len(chargers) == 1
    return chargers[0]


def test_wallbox_hela_kontraktet_och_icp_ar_inte_grans():
    ents = [
        _ent("sensor.wallbox_portal_status_description", "Status description", "dev_wb", "Wallbox", "Pulsar Plus", st="Charging"),
        _ent("switch.wallbox_portal_pause_resume", "Pause/Resume", "dev_wb", "Wallbox", "Pulsar Plus", st="on"),
        _ent("number.wallbox_portal_max_charging_current", "Max charging current", "dev_wb", "Wallbox", "Pulsar Plus", u="A", st="16"),
        _ent("number.wallbox_portal_max_icp_current", "Max ICP current", "dev_wb", "Wallbox", "Pulsar Plus", u="A", st="32"),
        _ent("sensor.wallbox_portal_charging_power", "Charging power", "dev_wb", "Wallbox", "Pulsar Plus", dc="power", u="kW", st="7.2"),
        _ent("sensor.wallbox_portal_max_charging_current", "Max charging current", "dev_wb", "Wallbox", "Pulsar Plus", u="A", st="16"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "wallbox"
    assert charger["generic_suggestion"] == {"driver": "generic", "preset": "wallbox", "entities": {
        "status": "sensor.wallbox_portal_status_description",
        "switch": "switch.wallbox_portal_pause_resume",
        "current_limit": "number.wallbox_portal_max_charging_current",
        "power": "sensor.wallbox_portal_charging_power",
    }}
    assert "skuggläge" in charger["note"]


def test_wallbox_saknad_grans_namnges():
    ents = [
        _ent("sensor.pulsar_status_description", "Status description", "dev_wb2", "Wallbox", "Pulsar", st="Ready"),
        _ent("switch.pulsar_pause_resume", "Pause/Resume", "dev_wb2", "Wallbox", "Pulsar", st="off"),
    ]
    charger = _charger(ents)
    assert "current_limit" not in charger["generic_suggestion"]["entities"]
    assert "max laddström" in charger["note"]


def test_nexblue_hela_kontraktet_och_max_sensor_ar_inte_grans():
    ents = [
        _ent("sensor.nexblue_charging_state", "Charging state", "dev_nb", "NexBlue", "Edge", st="charging"),
        _ent("switch.nexblue_charging", "Charging", "dev_nb", "NexBlue", "Edge", st="on"),
        _ent("binary_sensor.nexblue_charging_enabled", "Charging enabled", "dev_nb", "NexBlue", "Edge", st="on"),
        _ent("number.nexblue_current_limit", "Current limit", "dev_nb", "NexBlue", "Edge", u="A", st="16"),
        _ent("sensor.nexblue_max_charging_current", "Max charging current", "dev_nb", "NexBlue", "Edge", u="A", st="32"),
        _ent("sensor.nexblue_charging_power", "Charging power", "dev_nb", "NexBlue", "Edge", dc="power", u="kW", st="11"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "nexblue"
    assert charger["generic_suggestion"]["entities"] == {
        "status": "sensor.nexblue_charging_state",
        "switch": "switch.nexblue_charging",
        "current_limit": "number.nexblue_current_limit",
        "power": "sensor.nexblue_charging_power",
    }
    assert "pågående laddning" in charger["note"]


def test_nexblue_zen_ar_smartmatare_inte_laddbox():
    ents = [
        _ent("sensor.zen_consumption_today", "Consumption today", "dev_zen", "NexBlue", "Zen", dn="NexBlue Zen", dc="energy", u="kWh"),
        _ent("sensor.zen_status", "Status", "dev_zen", "NexBlue", "Zen", dn="NexBlue Zen", st="online"),
        _ent("switch.zen_charging", "Charging", "dev_zen", "NexBlue", "Zen", dn="NexBlue Zen", st="on"),
    ]
    assert discover_house(ents)["chargers"] == []


def test_chargeamps_hela_kontraktet():
    ents = [
        _ent("sensor.halo_status", "Status", "dev_ca", "Charge Amps", "Halo", st="charging"),
        _ent("switch.halo_1", "Halo 1", "dev_ca", "Charge Amps", "Halo", st="on"),
        _ent("number.halo_max_current", "Max current", "dev_ca", "Charge Amps", "Halo", u="A", st="16"),
        _ent("sensor.halo_power", "Power", "dev_ca", "Charge Amps", "Halo", dc="power", u="W", st="7200"),
        _ent("sensor.halo_total_energy", "Total Energy", "dev_ca", "Charge Amps", "Halo", dc="energy", u="kWh"),
        _ent("light.halo_downlight", "Downlight", "dev_ca", "Charge Amps", "Halo", st="off"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "chargeamps"
    assert charger["generic_suggestion"]["entities"] == {
        "status": "sensor.halo_status",
        "switch": "switch.halo_1",
        "current_limit": "number.halo_max_current",
        "power": "sensor.halo_power",
    }


def test_chargeamps_utan_number_grans_foreslar_tjansten_automatiskt():
    # pearldrums fork: äldre hass-chargeamps saknar number-entitet, gränsen
    # sätts med chargeamps.set_max_current. Skanningen ska föreslå tjänsten
    # själv (chargepoint ur identifieraren, connector ur vald switch) i
    # stället för att kräva handskriven config.
    ids = [["chargeamps", "2409085367M"]]
    ents = [
        _ent("sensor.aura_status", "Status", "dev_ca2", "Charge Amps", "Aura", st="available", ids=ids),
        _ent("switch.aura_connector_1", "Connector 1", "dev_ca2", "Charge Amps", "Aura", st="off", ids=ids),
        _ent("switch.aura_connector_2", "Connector 2", "dev_ca2", "Charge Amps", "Aura", st="off", ids=ids),
        _ent("sensor.aura_power", "Power", "dev_ca2", "Charge Amps", "Aura", dc="power", u="W", st="0", ids=ids),
    ]
    charger = _charger(ents)
    ents_out = charger["generic_suggestion"]["entities"]
    assert ents_out["switch"] == "switch.aura_connector_1"
    assert "current_limit" not in ents_out
    assert charger["generic_suggestion"]["current_limit_service"] == {
        "service": "chargeamps.set_max_current", "field": "max_current",
        "data": {"chargepoint": "2409085367M", "connector": 1}}
    assert "chargeamps.set_max_current" in charger["note"]
    assert "för hand" not in charger["note"]
    assert "Flera uttag" in charger["note"]


def test_chargeamps_tjanst_connector_ur_vald_switch_utan_id():
    ents = [
        _ent("sensor.halo_status", "Status", "dev_ca3", "Charge Amps", "Halo", st="available"),
        _ent("switch.halo_connector_2", "Connector 2", "dev_ca3", "Charge Amps", "Halo", st="off"),
    ]
    charger = _charger(ents)
    svc = charger["generic_suggestion"]["current_limit_service"]
    assert svc["data"] == {"connector": 2}  # inget id: tjänstens standard (första laddpunkten)
    assert "första laddpunkten" in charger["note"]


def test_chargeamps_med_number_grans_foreslar_ingen_tjanst():
    charger = _charger([
        _ent("sensor.halo_status", "Status", "dev_ca4", "Charge Amps", "Halo", st="charging"),
        _ent("switch.halo_1", "Halo 1", "dev_ca4", "Charge Amps", "Halo", st="on"),
        _ent("number.halo_max_current", "Max current", "dev_ca4", "Charge Amps", "Halo", u="A", st="16"),
    ])
    assert "current_limit_service" not in charger["generic_suggestion"]


def test_garo_lagesvaljare_ar_start_stopp_inte_charge_limiter():
    ents = [
        _ent("sensor.garage_charger_status", "Status", "dev_garo", "GARO", "GLB", dn="Garo Wallbox", st="CHARGING"),
        _ent("select.garage_charger", "Mode", "dev_garo", "GARO", "GLB", dn="Garo Wallbox",
             st="On", options=["On", "Off", "Schedule"]),
        _ent("switch.garage_charger_charge_limiter", "Charge Limiter", "dev_garo", "GARO", "GLB", dn="Garo Wallbox", st="on"),
        _ent("number.garage_charger_current_limit", "Current limit", "dev_garo", "GARO", "GLB", dn="Garo Wallbox", u="A", st="16"),
        _ent("sensor.garage_charger_power", "Power", "dev_garo", "GARO", "GLB", dn="Garo Wallbox", dc="power", u="W", st="7200"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "garo_wallbox"
    assert charger["generic_suggestion"]["entities"] == {
        "status": "sensor.garage_charger_status",
        "current_limit": "number.garage_charger_current_limit",
        "power": "sensor.garage_charger_power",
        "mode_select": "select.garage_charger",
        "mode_on": "On",
        "mode_off": "Off",
    }
    assert "switch" not in charger["generic_suggestion"]["entities"]


def test_garo_utan_lagesvaljare_far_ingen_styrning_och_ingen_switchgissning():
    ents = [
        _ent("sensor.garo_status", "Status", "dev_garo2", "GARO", "GLB", st="IDLE"),
        _ent("switch.garo_charge_limiter", "Charge Limiter", "dev_garo2", "GARO", "GLB", st="on"),
        _ent("number.garo_current_limit", "Current limit", "dev_garo2", "GARO", "GLB", u="A", st="16"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "garo_wallbox"
    assert "generic_suggestion" not in charger
    assert charger["entities"]["current_limit"] == "number.garo_current_limit"
    assert "inte start/stopp" in charger["note"]


def test_defa_med_laddningsswitch_far_hela_kontraktet():
    ents = [
        _ent("sensor.defa_charging_state", "Charging state", "dev_defa", "DEFA", "Power", st="charging"),
        _ent("switch.defa_charging", "Charging", "dev_defa", "DEFA", "Power", st="on"),
        _ent("switch.defa_eco_mode", "Eco mode", "dev_defa", "DEFA", "Power", st="off"),
        _ent("number.defa_ampere", "Ampere", "dev_defa", "DEFA", "Power", u="A", st="16"),
        _ent("sensor.defa_power", "Power", "dev_defa", "DEFA", "Power", dc="power", u="kW", st="11"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "defa_power"
    assert charger["generic_suggestion"]["entities"] == {
        "status": "sensor.defa_charging_state",
        "switch": "switch.defa_charging",
        "current_limit": "number.defa_ampere",
        "power": "sensor.defa_power",
    }


def test_defa_utan_kand_switch_gissar_inte_eco():
    ents = [
        _ent("sensor.defa_charging_state", "Charging state", "dev_defa2", "DEFA", "Power", st="connected"),
        _ent("switch.defa_eco_mode", "Eco mode", "dev_defa2", "DEFA", "Power", st="off"),
        _ent("switch.defa_schedule", "Schedule", "dev_defa2", "DEFA", "Power", st="off"),
        _ent("number.defa_ampere", "Ampere", "dev_defa2", "DEFA", "Power", u="A", st="16"),
    ]
    charger = _charger(ents)
    assert charger["preset"] == "defa_power"
    assert "generic_suggestion" not in charger
    assert charger["entities"] == {
        "status": "sensor.defa_charging_state",
        "current_limit": "number.defa_ampere",
    }
    assert "gissar inte" in charger["note"]


def test_svenska_begrepp_matchar_nexblue():
    ents = [
        _ent("sensor.garage_laddningsstatus", "Laddningsstatus", "dev_nb_sv", "NexBlue", "Edge", st="charging"),
        _ent("switch.garage_laddning", "Laddning", "dev_nb_sv", "NexBlue", "Edge", st="on"),
        _ent("number.garage_stromgrans", "Strömgräns", "dev_nb_sv", "NexBlue", "Edge", u="A", st="16"),
        _ent("sensor.garage_laddeffekt", "Laddeffekt", "dev_nb_sv", "NexBlue", "Edge", dc="power", u="kW", st="7"),
    ]
    charger = _charger(ents)
    assert charger["generic_suggestion"]["entities"]["current_limit"] == "number.garage_stromgrans"
    assert charger["generic_suggestion"]["entities"]["switch"] == "switch.garage_laddning"


def test_mode_select_wrapper_vaxlar_lage_aven_via_set_limit_noll():
    """GARO: generiska drivrutinen (vendored) kan bara switch/knapp, så core
    växlar lägesväljaren. set_limit_a(0) går via turn_off och ska stoppa."""
    import house_config

    cfg = {"evs": [{"id": "bil", "charger": {"id": "garo", "driver": "generic", "entities": {
        "status": "sensor.garo_status",
        "mode_select": "select.garage_charger", "mode_on": "On", "mode_off": "Off",
        "current_limit": "number.garo_current_limit",
    }}}]}
    with patch("house_config.homeassistant.set_select", return_value=True) as set_select, \
            patch("house_config.homeassistant.set_number", return_value=True):
        drv = house_config.build_charger_drivers(cfg)["bil"]
        drv.turn_on()
        drv.turn_off()
        drv.set_limit_a(0)
    assert [c.args for c in set_select.call_args_list] == [
        ("select.garage_charger", "On"),
        ("select.garage_charger", "Off"),
        ("select.garage_charger", "Off"),
    ]


def test_home_search_profiler_for_mankena():
    import home_search

    for maker, profile_id in (("Wallbox Pulsar", "wallbox"), ("NexBlue Edge", "nexblue"),
                              ("Charge Amps Halo", "chargeamps"), ("Garo Wallbox", "garo_wallbox"),
                              ("DEFA Power", "defa_power")):
        profile = home_search.match_profile({"name": maker, "maker": maker})
        assert profile["id"] == profile_id, maker
        assert profile["verified_houses"] == 0
        assert profile["kind"] == "charger"


def test_guidens_yaml_skriver_current_limit_service_och_validerar():
    """Förslaget ska överleva hela vägen till house_config.yaml (bil + lös
    laddare), och obetrodd frontend-data ska aldrig hamna i configen."""
    import importlib.util
    import os
    import sys
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parent.parent
    cwd = os.getcwd()
    os.chdir(root / "webdashboard")
    try:
        mod = sys.modules.get("webdashboard_app")
        if mod is None:
            spec = importlib.util.spec_from_file_location(
                "webdashboard_app", root / "webdashboard" / "app.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["webdashboard_app"] = mod
            spec.loader.exec_module(mod)
        svc = {"service": "chargeamps.set_max_current", "field": "max_current",
               "data": {"chargepoint": "2409085367M", "connector": 1}}
        charger = {"device_name": "Aura", "driver": "generic",
                   "entities": {"status": "sensor.aura_status",
                                "switch": "switch.aura_connector_1"},
                   "current_limit_service": svc}
        text = mod._build_house_config_yaml(
            {"cars": [{"id": "bil", "battery_kwh": 60, "charger": charger}],
             "chargers": [charger]})
        cfg = yaml.safe_load(text)
        assert cfg["evs"][0]["charger"]["current_limit_service"] == svc
        assert cfg["chargers"][0]["current_limit_service"] == svc
        # Ogiltig tjänst/fält/data tappas, skrivs aldrig in i configen.
        bad = {**charger, "current_limit_service": {
            "service": "chargeamps.set_max_current; rm -rf", "field": "x",
            "data": {"connector": 1}}}
        assert "current_limit_service" not in mod._build_house_config_yaml(
            {"chargers": [bad]})
        bad_data = {**charger, "current_limit_service": {
            "service": "chargeamps.set_max_current", "field": "max_current",
            "data": {"chargepoint": 'x"\ninjected: true', "connector": 2}}}
        cfg2 = yaml.safe_load(mod._build_house_config_yaml({"chargers": [bad_data]}))
        assert cfg2["chargers"][0]["current_limit_service"]["data"] == {"connector": 2}
        assert "injected" not in cfg2
    finally:
        os.chdir(cwd)
