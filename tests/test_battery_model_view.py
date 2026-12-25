"""Husbatteriet i planen (Elförbrukning): samma värden som dygnsplanen räknar med, och varje värde säger varifrån det kommer."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import battery_learning
import battery_limits
import battery_model_view as bmv
import battery_power_test
import house_config

NOW = datetime(2026, 12, 25, 7, 0)


def _limits(**battery):
    cfg = {"battery": {"enabled": True, "driver": "generic", "control": "styr", "capacity_kwh": 38.4, "reserve_soc": 20,
                       "max_soc": 95, "max_power_w": 10000, "cycle_cost": 0.1, **battery}}
    return battery_limits.resolve(house_config.battery_settings(cfg), {})


def _stored(use=None, **more):
    model = battery_learning.model_to_dict({"use": use or {"efficiency": 0.86, "capacity_kwh": 35.2, "charge_kw": 7.0}}, NOW)
    return {battery_learning.SETTING_MODEL: model, **more}


def _test_result():
    at = "2026-12-22T23:05:00"
    return {battery_power_test.SETTING_RESULT: {"charge": {"w": 9450, "at": at}, "discharge": {"w": 9650, "at": at}}}


def test_inlarda_varden_och_batteriprov():
    v = bmv.view(_limits(), _stored(**_test_result()), 86, 2.0, NOW)
    assert (v["capacity_kwh"], v["configured_kwh"], v["capacity_source"]) == (35.2, 38.4, "learned")
    assert (v["efficiency"], v["efficiency_source"]) == (0.86, "learned")
    assert v["stored_kwh"] == pytest.approx(30.27, abs=0.01)
    assert v["available_kwh"] == pytest.approx(0.66 * 35.2 * 0.86 ** 0.5, abs=0.01)
    assert (v["floor_kwh"], v["ceiling_kwh"]) == (7.04, 33.44)
    assert v["charge"]["source"] == v["discharge"]["source"] == "test"
    assert v["charge"]["kw"] == pytest.approx(8.5, abs=0.01) and v["plan_charge_kw"] == pytest.approx(6.8, abs=0.01)
    assert v["storage"] == {"buy": 2.0, "loss": 0.326, "wear": 0.1, "out": 2.426}


def test_effekten_ar_den_planen_anvander():
    for battery, stored in (({}, _stored()), ({}, _stored(**_test_result())), ({"max_charge_w": 5000}, _stored(**_test_result())), ({}, {})):
        limits = _limits(**battery)
        v = bmv.view(limits, stored, 50, None, NOW)
        s = battery_learning.apply(limits, battery_learning.model_from_dict(stored.get(battery_learning.SETTING_MODEL), NOW),
                                   stored.get(battery_power_test.SETTING_RESULT), NOW)
        for d in ("charge", "discharge"):
            assert v[d]["kw"] == round(battery_learning.planning_kw(s, d), 2)
    assert bmv.view(_limits(), _stored(), 50, None, NOW)["charge"]["source"] == "learned"
    assert bmv.view(_limits(max_charge_w=5000), _stored(**_test_result()), 50, None, NOW)["charge"]["source"] == "config"


def test_utan_inlarning_och_matning_hittas_inget_pa():
    v = bmv.view(_limits(), {}, None, None, NOW)
    assert v["capacity_kwh"] == 38.4 and v["capacity_source"] == v["efficiency_source"] == v["charge"]["source"] == "config"
    assert v["stored_kwh"] is None and v["available_kwh"] is None and v["storage"] is None
    assert bmv.view(_limits(capacity_kwh=None), {}, 50, 2.0, NOW) is None
    assert bmv.view(_limits(), {}, 10, None, NOW)["available_kwh"] == 0          # under reserven finns inget att ta ut


def test_mpc_raknar_utan_marginal_och_slitage_i_ore():
    assert bmv.view(_limits(), _stored(), 50, 1.0, NOW, margin=False)["plan_charge_kw"] is None
    v = bmv.view(_limits(), _stored(battery_wear_ore_per_kwh=10), 50, 1.0, NOW)
    assert v["storage"]["wear"] == pytest.approx(0.2 / 0.86 ** 0.5, abs=0.001)


def test_vad_lagrad_el_kostar_stammer_med_planens_kostnad():
    """Ladda 1 kWh ur nätet och ladda ur den: planens egen simulering ska ge samma pris per kWh ut."""
    import battery_plan
    for stored, params in (({}, {"cycle_cost": 0.1}), ({"battery_wear_ore_per_kwh": 10}, {"wear_ore_per_kwh": 10})):
        s = bmv.view(_limits(), _stored(**stored), 50, 2.0, NOW)["storage"]
        slot = {"load_kw": 0.0, "solar_kw": 0.0, "buy": 2.0, "sell": 0.0}
        cost, rows = battery_plan.simulate([{**slot, "t": 0}, {**slot, "t": 1}], 0.0, ["charge", "discharge"], 35.2, 0.0, 35.2, 4.0, 9.0, 0.86, **params)
        assert cost / (-rows[1]["battery_kw"] * battery_plan.DT_H) == pytest.approx(s["out"], abs=0.002)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_kortet_visar_kalla_och_tiger_om_det_okanda():
    v = {**bmv.view(_limits(), _stored(**_test_result()), 86, 2.0, NOW), "saved_yesterday": -22.4, "soc_stale_at": None}
    empty = {**bmv.view(_limits(), {}, None, None, NOW), "saved_yesterday": None, "soc_stale_at": None}
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const src = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const ctx = { window: {}, esc: String, moneyUnit: () => 'kr', fmt: (v, n, u) => v == null ? '–' : v.toFixed(n).replace('.', ',') + u };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('webdashboard/static/wd2/flikar.js', 'utf8'), ctx);
ctx.EWFlik = ctx.window.EWFlik;
vm.runInContext(src.slice(src.indexOf('function batteryModelHtml('), src.indexOf('async function mountBatteryModel(')), ctx);
const text = (d) => ctx.batteryModelHtml(d).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
const [full, empty] = JSON.parse(process.argv[1]);
let t = text(full);
for (const x of ['30,3 kWh i batteriet nu', '86 % verkningsgrad', 'Rymmer 35,2 kWh Uppmätt ur batteriets historik. I husfilen står 38,4 kWh.',
  '8,5 kW Från batteriprovet. Planen räknar med 6,8 kW', '+0,43 kr/kWh El köpt nu för 2,00 per kWh kostar 2,43', '−22 kr', 'syns som minus']) assert.ok(t.includes(x), x + ' | ' + t);
t = text(empty);
assert.doesNotMatch(t, /i batteriet nu|Vad lagrad el|igår|–|undefined|false|null|NaN/);
assert.match(t, /inte uppmätt än/);
// Meningarna med tal finns i ordlistorna så som webben slår upp dem.
const en = JSON.parse(fs.readFileSync('smartbox/i18n/en.json', 'utf8'));
for (const [, s] of ctx.batteryModelHtml(full).matchAll(/<span>([^<]+)<\/span>/g)) assert.ok(en[s.replace(/\d+(?:[.,]\d+)?/g, '#')], s);
"""
    r = subprocess.run(["node", "-e", script, json.dumps([v, empty])], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
