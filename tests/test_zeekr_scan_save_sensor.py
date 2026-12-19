"""Pavan (Perth): manuell Zeekr + Zeekr hittad i HA ska gå att spara med sensor.

Logg EW-K2JPN: Fox-laddboxen sparad via OCPP, manuella Zeekr 7X sparad med
handskriven laddnivå, skanningen hittar Zeekr-profilen i Home Assistant men
systemtestet säger ändå "No sensor selected for the battery charge level".
Rotorsak: den manuella bilen matchades 1-mot-1 mot skanningsbilen och
raderade dess laddnivåsensor (guiden i app.js och merge_setup_config),
eftersom manuell bil per definition saknar sensor.
"""
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import home_search
from discovery import discover_house
from house_config import merge_setup_config

ROOT = Path(__file__).resolve().parents[1]

SOC = "sensor.zeekr_l6tza1s53tn047230_battery_level"
PLUGGED = "binary_sensor.zeekr_l6tza1s53tn047230_plugged_in"

MANUAL = {
    "id": "Zeekr7x", "name": "Zeekr7x", "driver": "manual",
    "battery_kwh": 100, "manual_soc": 25, "entities": {},
    "charger": {"id": "fox-addbox", "driver": "ocpp"},
}
GENERATED = {
    "id": "Zeekr7x", "driver": "generic_ev", "battery_kwh": 95,
    "entities": {"soc": SOC, "plugged_in": PLUGGED},
}


def test_manuell_bil_uppgraderas_med_hittad_sensor_laddboxen_kvar():
    merged = merge_setup_config({"evs": [dict(MANUAL)]}, {"evs": [dict(GENERATED)]})
    assert len(merged["evs"]) == 1
    car = merged["evs"][0]
    assert car["driver"] == "generic_ev"
    assert car["entities"]["soc"] == SOC
    assert car["entities"]["plugged_in"] == PLUGGED
    # Det användaren redan ställt in vinner: id, namn, storlek, OCPP-box.
    assert car["id"] == "Zeekr7x" and car["name"] == "Zeekr7x"
    assert car["battery_kwh"] == 100
    assert car["charger"] == {"id": "fox-addbox", "driver": "ocpp"}
    # Handskriven laddnivå ska inte ligga kvar och låtsas vara sensorn.
    assert "manual_soc" not in car


def test_manuell_bil_utan_hittad_sensor_behalls_som_manuell():
    generated = {"id": "Zeekr7x", "driver": "generic_ev", "battery_kwh": 95,
                 "entities": {"plugged_in": PLUGGED}}
    merged = merge_setup_config({"evs": [dict(MANUAL)]}, {"evs": [generated]})
    car = merged["evs"][0]
    assert car["driver"] == "manual" and car["manual_soc"] == 25
    assert car["charger"] == {"id": "fox-addbox", "driver": "ocpp"}


def test_konfigurerad_bil_utan_soc_skyddas_fortfarande_983():
    """#983 (odlan): en konfigurerad HA-bil utan SOC får inte få skanningens
    döda sensor insmugen. Skyddet gäller bara icke-manuella bilar."""
    kia = {"id": "kia_optima", "driver": "generic_ev", "battery_kwh": 11.26,
           "entities": {"plugged_in": "binary_sensor.kia_kontakt"},
           "charger": {"id": "carport", "driver": "generic"}}
    generated = {"id": "generic_ev", "driver": "generic_ev", "battery_kwh": 60,
                 "entities": {"soc": "sensor.optima_dod_soc"}}
    merged = merge_setup_config({"evs": [kia]}, {"evs": [generated]})
    assert len(merged["evs"]) == 1
    car = merged["evs"][0]
    assert car["id"] == "kia_optima" and car["battery_kwh"] == 11.26
    assert "soc" not in car["entities"]


def _e(eid, name, **kw):
    row = {"e": eid, "n": name, "a": None, "d": "dev_zeekr",
           "dn": "L6TZA1S53TN047230", "m": "Zeekr", "mo": "1JDY601 (OS Version 2.3)",
           "dc": None, "u": None, "st": "1"}
    row.update(kw)
    return row


ZEEKR = [
    _e(SOC, "Battery Level", dc="battery", u="%", st="25"),
    _e("sensor.zeekr_l6tza1s53tn047230_range", "Range", u="km", st="210"),
    _e(PLUGGED, "Plugged In", st="on"),
]


def test_skanningskortet_visar_laddnivan_och_kabelgivaren():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        result = discover_house(ZEEKR)
    car = result["cars"][0]
    assert car["soc_entity"] == SOC and car["soc_state"] == "25"
    device = next(d for d in home_search.ha_candidates(result) if d["kind"] == "car")
    path = device["paths"][0]
    assert path["live_value"] == "25" and path["unit"] == "%"
    assert SOC in path["entities"] and PLUGGED in path["entities"]


def test_guiden_raderar_inte_sensorn_for_manuell_bil():
    if shutil.which("node") is None:
        raise AssertionError("Node.js required")
    script = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync("webdashboard/static/app.js", "utf8");
const slice = (from, to) => source.slice(source.indexOf(from), source.indexOf(to));
const ctx = {};
vm.createContext(ctx);
vm.runInContext(slice("function applyConfiguredCars(", "async function runDiscovery("), ctx);
// Pavan: en manuell bil sparad, skanningen hittar samma bil i HA med sensor.
const cars = [{device_name: "L6TZA1S53TN047230", driver: "generic_ev",
  soc_entity: "sensor.zeekr_battery_level",
  soc_candidates: [{entity: "sensor.zeekr_battery_level", name: "Battery Level", state: "25"}],
  plugged_in_entity: "binary_sensor.zeekr_plugged_in", battery_kwh_suggestion: null}];
ctx.applyConfiguredCars(cars, [{id: "Zeekr7x", driver: "manual", manual: true,
  battery_kwh: 100, soc: null, plugged_in: null, climate: null}]);
assert.equal(cars[0].soc_entity, "sensor.zeekr_battery_level");
assert.equal(cars[0].soc_candidates.length, 1);
assert.equal(cars[0].configured_id, "Zeekr7x");
assert.equal(cars[0].configured_kwh, 100);
assert.equal(cars[0].configured_manual, true);
// #983-skyddet kvar: konfigurerad HA-bil utan sensor raderar skanningens förslag.
const kia = [{device_name: "Optima", driver: "generic_ev", soc_entity: "sensor.dod",
  soc_candidates: [{entity: "sensor.dod"}], plugged_in_entity: "binary_sensor.kia"}];
ctx.applyConfiguredCars(kia, [{id: "kia_optima", driver: "generic_ev", manual: false,
  battery_kwh: 11.26, soc: null, plugged_in: "binary_sensor.kia", climate: null}]);
assert.equal(kia[0].soc_entity, null);
assert.equal(kia[0].soc_candidates.length, 0);
"""
    completed = subprocess.run(["node", "-e", script], cwd=ROOT, check=False,
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
