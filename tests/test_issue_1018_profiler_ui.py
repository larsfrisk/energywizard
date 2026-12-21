"""#1018: hittad utrustning blir igenkänt märke med ett tryck.

Handprofilerna i home_search täckte ~40 märken; resten av
brand_control-registret (175 profiler) stod som "okänd enhet" i Sök i
mitt hem trots känd nivå/väg/fallgropar. Här bevisas: minst tre i dag
generiska modeller känns igen med profil + föreslagen mappning med
verkliga entiteter, läses-märken får aldrig styrägare, okänd enhet
namnges med väg framåt, adapterdiagnostiken är inkopplad i produkten
och auto-hitta-kortet bär profil/nivå.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import adapter_engine
import auto_found
import home_search as hs

ROOT = Path(__file__).resolve().parents[1]


def _device(kind, name, maker, roles, can_control=True):
    return {"kind": kind, "name": name, "maker": maker,
            "paths": [{"source": "ha", "can_read": True,
                       "can_control": can_control, "local": True,
                       "entities": sorted(roles.values()),
                       "entity_roles": dict(roles)}]}


def test_tre_generiska_modeller_igenkanda_med_profil_och_mappning():
    cases = [
        _device("battery", "Sungrow SH10RT", "Sungrow",
                {"soc": "sensor.sungrow_battery_soc",
                 "mode_select": "select.sungrow_ems_mode"}),
        _device("battery", "Sigenergy SigenStor", "Sigenergy",
                {"soc": "sensor.sigen_soc",
                 "mode_select": "select.sigen_remote_ems"}),
        _device("heat_pump", "CTC EcoHeat 406", "CTC",
                {"climate": "climate.ctc_ecoheat"}),
        _device("charger", "Alfen Eve Single", "Alfen",
                {"status": "sensor.alfen_status",
                 "switch": "switch.alfen_charging"}),
    ]
    for raw in cases:
        device = hs.dedupe([raw])[0]
        profile = device["profile"]
        assert profile, raw["name"]
        assert profile["level"] == "styrbar_skugglage", raw["name"]
        assert "skuggläge" in profile["level_sv"]
        assert profile["pitfalls"]
        assert device["guidance"] is None
        assert device["recommendation"]["shadow_first"] is True
        # Föreslagen mappning bär de verkliga entiteterna skanningen såg.
        mapped = {r["key"]: r["entity"] for r in device["proposed_mapping"]}
        for key, entity in raw["paths"][0]["entity_roles"].items():
            assert mapped.get(key) == entity, (raw["name"], key, mapped)
        # Adapterdiagnostiken är inkopplad, aldrig tyst.
        assert device["diagnostics"], raw["name"]
        assert device["diagnostics"][0]["code"] in (
            "ok_shadow_first", "control_unconfirmed")


def test_lases_marke_far_aldrig_styragare_eller_styrlofte():
    device = hs.dedupe([_device(
        "battery", "SMA Sunny Boy Storage", "SMA",
        {"soc": "sensor.sma_soc"})])[0]
    assert device["profile"]["level"] == "lases"
    assert device["profile"]["can_control"] is False
    assert all(not p["can_control"] for p in device["paths"])
    assert device["diagnostics"][0]["code"] == "read_only_brand"
    steps = " ".join(device["profile"]["install"]["steps"])
    assert "läser bara" in steps and "skuggläge" not in steps


def test_okand_enhet_namnges_med_vag_framat():
    device = hs.dedupe([_device(
        "heat_pump", "Acme Heat3000", "Acme", {}, can_control=False)])[0]
    assert device["profile"] is None
    assert "Acme" in device["guidance"]["why"]
    assert len(device["guidance"]["wanted"]) == 3


def test_adapterdiagnostik_skiljer_saknad_integration_fran_obekraftad():
    missing = adapter_engine.diagnostics("Sungrow", "battery", [])
    assert missing[0]["code"] == "missing_required_signal"
    unconfirmed = adapter_engine.diagnostics(
        "Sungrow", "battery", [{"e": "sensor.sungrow_battery_soc"}])
    assert unconfirmed[0]["code"] == "control_unconfirmed"
    assert "Installera" not in unconfirmed[0]["message"]


def test_ha_kandidat_behaller_entitetsroller_till_mappningen():
    devices = hs.ha_candidates({"battery": {
        "device_name": "Sungrow SH10RT", "maker": "Sungrow",
        "soc_entity": "sensor.sungrow_battery_soc", "soc_state": "54",
        "generic_suggestion": {"entities": {
            "mode_select": "select.sungrow_ems_mode"}}}})
    device = hs.dedupe(devices)[0]
    mapped = {r["key"]: r["entity"] for r in device["proposed_mapping"]}
    assert mapped["soc"] == "sensor.sungrow_battery_soc"
    assert mapped["mode_select"] == "select.sungrow_ems_mode"


def test_auto_hitta_forslag_bar_profil_och_niva():
    cfg = {"evs": [{"id": "Zeekr7x", "name": "Zeekr7x", "driver": "manual",
                    "battery_kwh": 100, "manual_soc": 25, "entities": {}}]}
    found = {"cars": [{
        "device_name": "Zeekr 7X", "maker": "Zeekr", "model": "7X",
        "soc_entity": "sensor.zeekr_battery_level", "soc_state": "25",
        "plugged_in_entity": None, "climate_entity": None,
        "driver": "generic_ev"}]}
    proposal = auto_found.proposals(cfg, found)[0]
    assert proposal["profile"]["maker"] == "Zeekr"
    assert proposal["profile"]["level"] == "lases"
    assert proposal["profile"]["can_control"] is False


def test_wd_kortet_visar_niva_mappning_och_diagnostik():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "level_sv" in js and "proposed_mapping" in js
    assert "device.diagnostics" in js and "autoFoundProfile" in js
    css = (ROOT / "webdashboard/static/style.css").read_text(encoding="utf-8")
    assert ".hs-mapping code" in css  # långa entitets-id: ingen sidledsscroll
