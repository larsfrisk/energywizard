"""Förinställningar SAJ / AlphaESS / Deye-Sunsynk / SMA (2026-12-17).

Entitets- och lägesnamn enligt integrationernas publika dokumentation samma dag:
stanus74/home-assistant-saj-h2-modbus (Passive Mode), senalse/ha-alphaess-modbus
(Force Charging/Discharging), deye-modbus-ha (Work Mode) och Kellerzas Sunsynk-add-on
(Load Limit). SMA:s HA-integration är bara avläsning. Inget är verifierat mot riktig
hårdvara, och utan styrentiteter ska skuggrecepten (#395) stå kvar.
"""
from discovery import discover_house


def E(e, n, d="dev1", m="X", dc=None, u=None, st="50", mo=""):
    return {"e": e, "n": n, "a": None, "d": d, "dn": m, "m": m, "mo": mo, "dc": dc, "u": u, "st": st}


def bat(ents):
    return discover_house(ents)["battery"]


def saj_ents(with_numbers=True):
    ents = [E("sensor.saj_battery_energy_percent", "SAJ Battery Energy Percent", m="SAJ", dc="battery", u="%", st="62"),
            E("sensor.saj_battery_power", "SAJ Battery Power", m="SAJ", dc="power", u="W", st="-400"),
            E("switch.saj_passive_charge_control", "SAJ Passive Charge Control", m="SAJ", st="off"),
            E("switch.saj_passive_discharge_control", "SAJ Passive Discharge Control", m="SAJ", st="off")]
    if with_numbers:
        ents += [E("number.saj_passive_bat_charge_power", "SAJ Passive Bat Charge Power", m="SAJ", u="‰", st="0"),
                 E("number.saj_passive_bat_discharge_power", "SAJ Passive Bat Discharge Power", m="SAJ", u="‰", st="0")]
    return ents


def test_saj_passive_mode_full_styrning():
    b = bat(saj_ents())
    gs = b["generic_suggestion"]
    assert gs["preset"] == "saj_h2_modbus" and b["control_preset"] == "saj_h2_modbus"
    assert "shadow_recipe" not in b                      # riktig styrning ersätter skuggreceptet
    assert gs["modes"]["charge"][-1] == {"service": "switch.turn_on",
                                         "data": {"entity_id": "switch.saj_passive_charge_control"}}
    assert {"number": "number.saj_passive_bat_charge_power", "value": 1000} in gs["modes"]["charge"]
    assert {"number": "number.saj_passive_bat_discharge_power", "value": 1000} in gs["modes"]["discharge"]
    assert gs["modes"]["auto"] == [{"service": "switch.turn_off",
                                    "data": {"entity_id": "switch.saj_passive_charge_control"}},
                                   {"service": "switch.turn_off",
                                    "data": {"entity_id": "switch.saj_passive_discharge_control"}}]
    assert {"number": "number.saj_passive_bat_charge_power", "value": 0} in gs["modes"]["hold"]
    assert "Inte verifierat" in b["note"] and "promille" in b["note"]


def test_saj_utan_borvarden_far_ingen_hall():
    gs = bat(saj_ents(with_numbers=False))["generic_suggestion"]
    assert gs["preset"] == "saj_h2_modbus" and "hold" not in gs["modes"]
    assert set(gs["modes"]) == {"auto", "charge", "discharge"}


def test_saj_utan_brytare_behaller_skuggrecept():
    b = bat(saj_ents()[:2])
    assert b["shadow_recipe"] == "saj_h2" and not (b.get("generic_suggestion") or {}).get("modes")


def alpha_ents(with_hold=True, with_power=True):
    ents = [E("sensor.alphaess_battery_soc", "Battery SOC", m="AlphaESS", dc="battery", u="%", st="58"),
            E("sensor.alphaess_battery_power", "Battery Power", m="AlphaESS", dc="power", u="W", st="-200"),
            E("switch.alphaess_force_charging", "Force Charging", m="AlphaESS", st="off"),
            E("switch.alphaess_force_discharging", "Force Discharging", m="AlphaESS", st="off")]
    if with_hold:
        ents.append(E("switch.alphaess_force_charging_hold", "Force Charging Hold", m="AlphaESS", st="off"))
    if with_power:
        ents += [E("number.alphaess_force_charging_power", "Force Charging Power", m="AlphaESS", u="kW", st="5"),
                 E("number.alphaess_force_discharging_power", "Force Discharging Power", m="AlphaESS", u="kW", st="5")]
    return ents


def test_alphaess_dispatch_brytare():
    b = bat(alpha_ents())
    gs = b["generic_suggestion"]
    assert gs["preset"] == "alphaess_modbus" and gs["keepalive_s"] == 600
    assert "shadow_recipe" not in b
    assert gs["modes"]["charge"] == [
        {"service": "switch.turn_off", "data": {"entity_id": "switch.alphaess_force_discharging"}},
        {"service": "switch.turn_on", "data": {"entity_id": "switch.alphaess_force_charging_hold"}},
        {"service": "switch.turn_on", "data": {"entity_id": "switch.alphaess_force_charging"}}]
    assert gs["modes"]["discharge"][-1]["data"]["entity_id"] == "switch.alphaess_force_discharging"
    assert all(step["service"] == "switch.turn_off" for step in gs["modes"]["auto"])
    assert "hold" not in gs["modes"]                     # ingen ren håll finns
    assert gs["entities"]["charge_power"] == "number.alphaess_force_charging_power"
    assert "Inte verifierat" in b["note"]


def test_alphaess_utan_brytare_behaller_skuggrecept():
    b = bat(alpha_ents()[:2])
    assert b["shadow_recipe"] == "alphaess_smile" and not (b.get("generic_suggestion") or {}).get("modes")


def test_force_brytare_hos_annat_marke_ar_inte_alphaess():
    ents = [E("sensor.x_soc", "Battery SOC", m="Growatt", dc="battery", u="%", st="58"),
            E("sensor.x_power", "Battery Power", m="Growatt", dc="power", u="W", st="-200"),
            E("switch.x_force_charging", "Force Charging", m="Growatt", st="off"),
            E("switch.x_force_discharging", "Force Discharging", m="Growatt", st="off")]
    assert (bat(ents).get("generic_suggestion") or {}).get("preset") != "alphaess_modbus"


def deye_ents(options=("Selling First", "Zero Export To Load", "Zero Export To CT"),
              maker="Deye", sel_name="Work Mode", with_current=True):
    ents = [E("sensor.deye_battery_soc", "Battery SOC", m=maker, dc="battery", u="%", st="62"),
            E("sensor.deye_battery_power", "Battery Power", m=maker, dc="power", u="W", st="-400"),
            {**E("select.deye_work_mode", sel_name, m=maker, st=options[0] if options else ""), "options": list(options)}]
    if with_current:
        ents.append(E("number.deye_battery_max_discharge_current", "Battery Max Discharge Current",
                      m=maker, u="A", st="100"))
    return ents


def test_deye_work_mode_och_hall_med_aterstallning():
    b = bat(deye_ents())
    gs = b["generic_suggestion"]
    assert gs["preset"] == "deye_sunsynk_ha" and "shadow_recipe" not in b
    assert gs["modes"]["discharge"] == [
        {"number": "number.deye_battery_max_discharge_current", "value": 100.0},
        {"service": "select.select_option",
         "data": {"entity_id": "select.deye_work_mode", "option": "Selling First"}}]
    assert gs["modes"]["hold"][0] == {"number": "number.deye_battery_max_discharge_current", "value": 0}
    assert gs["modes"]["auto"][-1]["data"]["option"] == "Zero Export To CT"
    assert "charge" not in gs["modes"]                   # nätladdning kräver omskrivet TOU-program
    assert "Time-of-Use" in b["note"] and "Inte verifierat" in b["note"]


def test_sunsynk_load_limit():
    b = bat(deye_ents(options=("Allow Export", "Essentials", "Zero Export"),
                      maker="Sunsynk", sel_name="Load Limit", with_current=False))
    gs = b["generic_suggestion"]
    assert gs["preset"] == "deye_sunsynk_ha"
    assert gs["modes"]["auto"][0]["data"]["option"] == "Zero Export"
    assert gs["modes"]["discharge"][0]["data"]["option"] == "Allow Export"
    assert "hold" not in gs["modes"]                     # ingen strömgräns att hålla med


def test_deye_bara_lagen_selecten_erbjuder():
    # Utan normalläget i listan föreslås ingen styrning alls, skuggreceptet står kvar.
    b = bat(deye_ents(options=("Selling First",)))
    assert b["shadow_recipe"] == "deye_hybrid" and not (b.get("generic_suggestion") or {}).get("modes")
    # Utan Selling First blir det auto (och håll), aldrig ett gissat urladdningsläge.
    gs = bat(deye_ents(options=("Zero Export to CT", "Zero Export to Load")))["generic_suggestion"]
    assert gs["modes"]["auto"][-1]["data"]["option"] == "Zero Export to CT"   # selectens egen stavning
    assert "discharge" not in gs["modes"] and "hold" in gs["modes"]


def test_sma_bara_avläsning_med_arlig_notis():
    b = bat([E("sensor.sbs_battery_soc", "Battery state of charge", m="SMA", dc="battery", u="%", st="70",
               mo="Sunny Boy Storage 5.0"),
             E("sensor.sbs_battery_power", "Battery power", m="SMA", dc="power", u="W", st="-800",
               mo="Sunny Boy Storage 5.0")])
    assert b["control_preset"] == "sma_monitor"
    assert not (b.get("generic_suggestion") or {}).get("modes")
    assert "bara läsa" in b["note"]
