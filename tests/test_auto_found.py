"""Auto-hitta med verifieringsknapp (Pavan 2026-12-19).

Användaren ska inte behöva veta att hen ska skanna igen: systemet söker
självt i Home Assistant, visar det hittade med verkliga värden på Översikt
och sparar först när verifieringsknappen trycks. Ett färdigt hus (sensorn
redan ägd) ser inget kort, en död sensor föreslås aldrig (#983), och
"Nej tack" tjatar inte igen.
"""
import copy
import json
from pathlib import Path

import pytest

import auto_found

ROOT = Path(__file__).resolve().parents[1]
SOC = "sensor.zeekr_l6tza1s53tn047230_battery_level"
PLUGGED = "binary_sensor.zeekr_l6tza1s53tn047230_plugged_in"

MANUAL_CFG = {"evs": [{
    "id": "Zeekr7x", "name": "Zeekr7x", "driver": "manual",
    "battery_kwh": 100, "manual_soc": 25, "entities": {},
    "charger": {"id": "fox-addbox", "driver": "ocpp"},
}]}
FOUND = {"cars": [{
    "device_name": "L6TZA1S53TN047230", "maker": "Zeekr",
    "model": "1JDY601 (OS Version 2.3)", "soc_entity": SOC, "soc_state": "25",
    "plugged_in_entity": PLUGGED, "climate_entity": None,
    "driver": "generic_ev", "battery_kwh_suggestion": None,
}]}


def test_pavan_manuell_bil_far_forslag_med_verkliga_varden():
    found = auto_found.proposals(copy.deepcopy(MANUAL_CFG), copy.deepcopy(FOUND))
    assert len(found) == 1
    p = found[0]
    assert p["kind"] == "upgrade_manual" and p["target_id"] == "Zeekr7x"
    assert p["soc_now"] == 25 and p["soc_entity"] == SOC
    assert p["battery_kwh"] == 100 and p["charger_id"] == "fox-addbox"


def test_verifieringsknappen_sparar_sensorn_och_behaller_laddboxen():
    cfg = copy.deepcopy(MANUAL_CFG)
    proposal = auto_found.proposals(cfg, copy.deepcopy(FOUND))[0]
    car = auto_found.apply(cfg, proposal)
    assert car["driver"] == "generic_ev"
    assert car["entities"] == {"soc": SOC, "plugged_in": PLUGGED}
    assert car["battery_kwh"] == 100 and car["name"] == "Zeekr7x"
    assert car["charger"] == {"id": "fox-addbox", "driver": "ocpp"}
    assert "manual_soc" not in car
    # Efter sparande är huset färdigt: inget nytt kort.
    assert auto_found.proposals(cfg, copy.deepcopy(FOUND)) == []


def test_fardigt_hus_ser_inget_kort():
    cfg = {"evs": [{"id": "tesla", "driver": "tesla", "battery_kwh": 75,
                    "entities": {"soc": SOC}}]}
    assert auto_found.proposals(cfg, copy.deepcopy(FOUND)) == []


def test_dod_sensor_foreslas_aldrig_983():
    for state in ("0", "unknown", None, ""):
        found = copy.deepcopy(FOUND)
        found["cars"][0]["soc_state"] = state
        assert auto_found.proposals(copy.deepcopy(MANUAL_CFG), found) == []


def test_nej_tack_tjatar_inte_igen():
    p = auto_found.proposals(copy.deepcopy(MANUAL_CFG), copy.deepcopy(FOUND))[0]
    assert auto_found.proposals(copy.deepcopy(MANUAL_CFG), copy.deepcopy(FOUND),
                                dismissed=[p["fingerprint"]]) == []


def test_tva_manuella_bilar_gissas_inte():
    cfg = copy.deepcopy(MANUAL_CFG)
    cfg["evs"].append({"id": "andra", "name": "Andra", "driver": "manual",
                       "battery_kwh": 40, "manual_soc": 50, "entities": {}})
    assert auto_found.proposals(cfg, copy.deepcopy(FOUND)) == []


def test_ny_bil_laggs_till_med_ledig_laddbox_och_kwh_kravs():
    cfg = {"evs": [], "chargers": [{"id": "fox-addbox", "driver": "ocpp"}]}
    p = auto_found.proposals(cfg, copy.deepcopy(FOUND))[0]
    assert p["kind"] == "add_car" and p["charger_id"] == "fox-addbox"
    with pytest.raises(ValueError):
        auto_found.apply(copy.deepcopy(cfg), p)  # ingen känd storlek: fråga först
    car = auto_found.apply(cfg, p, battery_kwh=100)
    assert car["battery_kwh"] == 100 and car["entities"]["soc"] == SOC
    assert car["charger"] == {"id": "fox-addbox", "driver": "ocpp"}
    assert cfg["chargers"] == []  # boxen flyttade till bilen, inte dubbelt


def test_konfigurerad_bil_utan_soc_far_sensorforslag():
    cfg = {"evs": [{"id": "kia_optima", "name": "Kia", "driver": "generic_ev",
                    "battery_kwh": 11.26, "entities": {},
                    "charger": {"id": "carport", "driver": "generic"}}]}
    p = auto_found.proposals(cfg, copy.deepcopy(FOUND))[0]
    assert p["kind"] == "attach_soc" and p["battery_kwh"] == 11.26
    car = auto_found.apply(cfg, p)
    assert car["entities"]["soc"] == SOC and car["battery_kwh"] == 11.26


def test_kort_och_endpoint_finns_och_texterna_ar_oversatta():
    app_js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "autofoundslot" in app_js and "mountAutoFound" in app_js
    assert "Använd den här bilen" in app_js
    app_py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    for route in ("/api/auto-found", "/api/auto-found/accept", "/api/auto-found/dismiss"):
        assert route in app_py
    for lang in ("en", "cs"):
        catalog = json.loads((ROOT / f"smartbox/i18n/{lang}.json").read_text(encoding="utf-8"))
        for text in ("Vi hittade din bil i Home Assistant", "Använd den här bilen",
                     "Laddnivå just nu", "Nej tack"):
            assert catalog.get(text), (lang, text)
