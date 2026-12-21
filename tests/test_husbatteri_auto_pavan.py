"""Pavan/FoxESS 2026-12-19: husbatteriet sparades utan sensorer.

FoxESS Cloud (macxq/foxess-ha) har Bat SoC + Bat SoC1/SoC2 (unknown vid
ett batteri) + Bat SoH + minSoC, alla i %, och Bat Charge/Discharge
Power i kW. Skanningen ska välja riktig laddnivå och delad effekt, och
auto-hitta ska föreslå att koppla sensorerna till det sparade tomma
batteriet med en knapp - användaren ska inte skanna igen själv.
Systemtestet ska varna, inte fela, i samarbetsläge.
"""
import copy
import json
from pathlib import Path

import auto_found
import system_check
from discovery import discover_house

ROOT = Path(__file__).resolve().parents[1]


def _e(eid, name, dc=None, u=None, st="1"):
    return {"e": eid, "n": name, "a": None, "d": "dev_foxinv",
            "dn": "60BH1234567", "m": "FoxESS", "mo": "H3-10",
            "dc": dc, "u": u, "st": st}


FOX_CLOUD = [
    _e("sensor.foxess_bat_soc1", "FoxESS - Bat SoC1", "battery", "%", "unknown"),
    _e("sensor.foxess_bat_soh", "FoxESS - Bat SoH", "battery", "%", "100"),
    _e("sensor.foxess_bat_minsoc", "FoxESS - Bat minSoC", None, "%", "10"),
    _e("sensor.foxess_generation_power", "FoxESS - Generation Power", "power", "kW", "3.1"),
    _e("sensor.foxess_bat_soc", "FoxESS - Bat SoC", "battery", "%", "64"),
    _e("sensor.foxess_bat_charge_power", "FoxESS - Bat Charge Power", "power", "kW", "1.2"),
    _e("sensor.foxess_bat_discharge_power", "FoxESS - Bat Discharge Power", "power", "kW", "0"),
    _e("sensor.foxess_pv_power", "FoxESS - PV Power", "power", "kW", "3.1"),
    _e("select.foxess_work_mode", "FoxESS - Work Mode", st="Self-Use"),
]

PAVAN_CFG = {"evs": [], "battery": {
    "enabled": True, "driver": "generic", "capacity_kwh": 10,
    "control": "samarbete", "entities": {}}}


def test_skanningen_valjer_riktig_laddniva_och_delad_effekt():
    b = discover_house(copy.deepcopy(FOX_CLOUD))["battery"]
    assert b["soc_entity"] == "sensor.foxess_bat_soc"
    assert b["soc_state"] == "64"
    ents = b["generic_suggestion"]["entities"]
    assert ents["soc"] == "sensor.foxess_bat_soc"
    assert ents["power_charge"] == "sensor.foxess_bat_charge_power"
    assert ents["power_discharge"] == "sensor.foxess_bat_discharge_power"
    assert "power" not in ents  # aldrig Generation/PV som batteriets effekt


def test_auto_hitta_foreslar_koppla_sensorerna_en_knapp():
    found = discover_house(copy.deepcopy(FOX_CLOUD))
    proposals = auto_found.proposals(copy.deepcopy(PAVAN_CFG), found)
    assert len(proposals) == 1
    p = proposals[0]
    assert p["kind"] == "attach_battery_sensors" and p["soc_now"] == 64
    cfg = copy.deepcopy(PAVAN_CFG)
    bat = auto_found.apply(cfg, p)
    assert bat["entities"]["soc"] == "sensor.foxess_bat_soc"
    assert bat["entities"]["power_charge"] == "sensor.foxess_bat_charge_power"
    assert bat["control"] == "samarbete" and bat["capacity_kwh"] == 10
    # Färdigt hus: inget nytt kort.
    assert auto_found.proposals(cfg, found) == []


def test_fardigt_eller_avstangt_batteri_far_inget_kort():
    found = discover_house(copy.deepcopy(FOX_CLOUD))
    done = copy.deepcopy(PAVAN_CFG)
    done["battery"]["entities"] = {"soc": "sensor.foxess_bat_soc",
                                   "power_charge": "sensor.foxess_bat_charge_power"}
    assert auto_found.proposals(done, found) == []
    off = copy.deepcopy(PAVAN_CFG)
    off["battery"]["enabled"] = False
    assert auto_found.proposals(off, found) == []
    # En annan vald sensor byts aldrig tyst.
    other = copy.deepcopy(PAVAN_CFG)
    other["battery"]["entities"] = {"soc": "sensor.annan_soc"}
    assert auto_found.proposals(other, found) == []


def test_systemtestet_varnar_i_samarbete_felar_i_styr():
    for control, want in (("samarbete", system_check.WARN),
                          ("av", system_check.WARN),
                          ("styr", system_check.FAIL)):
        cfg = copy.deepcopy(PAVAN_CFG)
        cfg["battery"]["control"] = control
        notes = system_check.context_notes(cfg)
        row = next(r for label, r in notes if label == "Batteri")
        assert row["status"] == want, control


def test_kort_och_oversattningar_finns():
    app_js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "attach_battery_sensors" in app_js
    assert "Vi hittade ditt husbatteri i Home Assistant" in app_js
    assert "Koppla sensorerna" in app_js
    for lang in ("en", "cs"):
        catalog = json.loads((ROOT / f"smartbox/i18n/{lang}.json").read_text(encoding="utf-8"))
        for text in ("Vi hittade ditt husbatteri i Home Assistant", "Koppla sensorerna"):
            assert catalog.get(text), (lang, text)


def _fox_med_soc(soc):
    ents = copy.deepcopy(FOX_CLOUD)
    for e in ents:
        if e["e"] == "sensor.foxess_bat_soc":
            e["st"] = soc
        if "power" in e["e"]:
            e["st"] = "0"
    return ents


def test_tomt_husbatteri_0_procent_foreslas_med_effektsensorer():
    # Pavan på kvällen i Perth: Bat SoC 0 % är ett tomt batteri, inte en
    # död sensor. Delad ladd-/urladdningseffekt i HA är beviset, så kortet
    # ska visas och sensorerna kopplas med en knapp.
    found = discover_house(_fox_med_soc("0"))
    assert found["battery"]["soc_state"] == "0"
    proposals = auto_found.proposals(copy.deepcopy(PAVAN_CFG), found)
    assert len(proposals) == 1
    p = proposals[0]
    assert p["kind"] == "attach_battery_sensors" and p["soc_now"] == 0
    cfg = copy.deepcopy(PAVAN_CFG)
    bat = auto_found.apply(cfg, p)
    assert bat["entities"]["soc"] == "sensor.foxess_bat_soc"
    assert bat["entities"]["power_charge"] == "sensor.foxess_bat_charge_power"
    assert bat["entities"]["power_discharge"] == "sensor.foxess_bat_discharge_power"
    assert auto_found.proposals(cfg, found) == []


def test_unknown_eller_0_utan_effekt_foreslas_aldrig():
    # Unknown: skanningen väljer ingen laddnivåsensor, inget kort.
    found = discover_house(_fox_med_soc("unknown"))
    assert auto_found.proposals(copy.deepcopy(PAVAN_CFG), found) == []
    # 0 % utan någon effektsensor som bevis: fortfarande död sensor.
    utan_effekt = {"battery": {"soc_entity": "sensor.foxess_bat_soc",
                               "soc_state": "0", "power_entity": None,
                               "generic_suggestion": {"entities": {}}}}
    assert auto_found.proposals(copy.deepcopy(PAVAN_CFG), utan_effekt) == []
    # Unknown direkt mot auto-hitta, även med effektsensorer: aldrig.
    unknown = {"battery": {"soc_entity": "sensor.foxess_bat_soc",
                           "soc_state": "unknown", "power_entity": None,
                           "generic_suggestion": {"entities": {
                               "power_charge": "sensor.foxess_bat_charge_power"}}}}
    assert auto_found.proposals(copy.deepcopy(PAVAN_CFG), unknown) == []


def test_okant_marke_0_procent_med_delad_effekt_kastas_inte():
    # Samma bevisregel i skanningen för okända märken: delad ladd-/
    # urladdningseffekt (båda 0 just nu) är ett riktigt tomt batteri,
    # inte "troligen inget batteri inkopplat".
    def e(eid, name, dc, u, st):
        return {"e": eid, "n": name, "a": None, "d": "dev_acme",
                "dn": "Acme Hybrid", "m": "Acme", "mo": "H1",
                "dc": dc, "u": u, "st": st}
    ents = [
        e("sensor.acme_bat_soc", "Acme - Bat SoC", "battery", "%", "0"),
        e("sensor.acme_bat_charge_power", "Acme - Bat Charge Power", "power", "kW", "0"),
        e("sensor.acme_bat_discharge_power", "Acme - Bat Discharge Power", "power", "kW", "0"),
    ]
    b = discover_house(ents)["battery"]
    assert b is not None and b["soc_entity"] == "sensor.acme_bat_soc"
    assert not b.get("maybe_absent")

def test_autofound_kort_aven_pa_system_och_tom_sokning_cachas_kort():
    # Pavan EW-FY37S stod på System-sidan där felet visades, men kortet
    # fanns bara på Översikt; och en tom sökning under HA-omstart (502)
    # cachades i 10 minuter så kortet förblev gömt.
    import os
    root = os.path.join(os.path.dirname(__file__), "..")
    app_js = open(os.path.join(root, "webdashboard/static/app.js"),
                  encoding="utf-8").read()
    system = app_js.split("async function loadUpdates", 1)[1].split(
        "async function loadImageUpdates", 1)[0]
    assert "autofoundslot" in system and "mountAutoFound()" in system
    web_app = open(os.path.join(root, "webdashboard/app.py"),
                   encoding="utf-8").read()
    assert "_discovery_has_content" in web_app
    assert "else 60" in web_app
    systest_js = open(os.path.join(root, "webdashboard/static/news_systest.js"),
                      encoding="utf-8").read()
    assert "Skicka felrapport" in systest_js  # felrapportformuläret ger EW-koden som kvitto
    import json
    for lang in ("en", "cs"):
        data = json.load(open(os.path.join(
            root, "smartbox/i18n", f"{lang}.json"), encoding="utf-8"))
        assert data["Skriv den i ett ärende på GitHub."]
