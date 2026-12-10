"""#774: samma sifferregler på webben, i appen, i korten och i plantexten.

Komma på svenska, punkt på engelska. Pris är alltid två decimaler och valuta per kWh, aldrig öre.
Effekt under 1 kW visas i watt, så 80 W inte blir 0,0 kW.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import live_flow
import plan_brief

ROOT = Path(__file__).resolve().parents[1]


def test_planen_skriver_pris_i_kronor_med_två_decimaler():
    assert plan_brief._kr(0.31) == "0,31 kr"
    assert plan_brief._kr(1.5) == "1,50 kr"
    assert plan_brief._kr(0) == "0,00 kr"
    assert plan_brief._kr(-0.1) == "-0,10 kr"
    assert plan_brief._kr(0.31, "AUD", "A$") == "0,31 A$"
    assert "öre" not in plan_brief._kr(0.85)


def test_flodet_visar_watt_under_en_kilowatt():
    row = {"pv_power_w": 47.4, "net_power": 80, "house_consumption_w": 30,
           "ev_power_kw": 0.08, "nissan_soc": 40}
    n = {x["key"]: x for x in live_flow.nodes(row, cars=[("nissan", "Nissan", "ev_power_kw")])["nodes"]}
    assert n["sol"]["detail"] == "47 W"
    assert n["nat"]["detail"] == "Köper 80 W"
    assert n["hus"]["detail"] == "30 W"
    assert n["ev_nissan"]["detail"] == "Laddar 80 W · 40 %"
    selling = live_flow.nodes({"pv_power_w": 2000, "net_power": -1500, "house_consumption_w": 500})
    grid = next(x for x in selling["nodes"] if x["key"] == "nat")
    assert grid["detail"] == "Säljer 1,5 kW"


NODE = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class HTMLElement { attachShadow() { return { innerHTML: '', querySelectorAll: () => [] }; } }
const cards = vm.createContext({
  HTMLElement, customElements: { define() {}, get() {} },
  document: { createElement: () => new HTMLElement() }, window: {}, CustomEvent: class {} });
vm.runInContext(fs.readFileSync('ha-cards/energywizard-cards.js', 'utf8'), cards);
assert.equal(cards.powerW(80, 'sv'), '80 W');
assert.equal(cards.powerW(30, 'sv'), '30 W');
assert.equal(cards.powerW(0.4, 'sv'), '1 W');
assert.equal(cards.powerW(0, 'sv'), '0 W');
assert.equal(cards.powerW(1230, 'sv'), '1,2 kW');
assert.equal(cards.powerW(-1500, 'en'), '-1.5 kW');
assert.equal(cards.powerW(null, 'sv'), '–');
assert.equal(cards.fmtPrice(0.31, 'kr', 'sv'), '0,31 kr/kWh');
assert.equal(cards.fmtPrice(0.85, 'kr', 'sv'), '0,85 kr/kWh');
assert.equal(cards.fmtPrice(0.31, 'A$', 'en'), '0.31 A$/kWh');
assert.equal(cards.fmtPrice(null, 'kr', 'sv'), '–');
assert.ok(!String(cards.fmtPrice(0.31, 'kr', 'sv')).includes('öre'));

const flow = vm.createContext({ window: {} });
vm.runInContext(fs.readFileSync('smartbox/static/liveflow.js', 'utf8'), flow);
const hub = (w) => flow.window.EWLiveFlow.svg({ nodes: [{ key: 'hus', label: 'Hemmet', role: 'hub', w }] }, {});
assert.match(hub(80), />80 W</);
assert.match(hub(30), />30 W</);
assert.match(hub(1500), />1,5 kW</);
assert.doesNotMatch(hub(80), /0,0 kW|0\.0 kW/);
flow.window.I18N = { lang: 'en' };
assert.match(hub(1500), />1\.5 kW</);

const web = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const fmt = vm.runInNewContext('(' + web.match(/function fmt\([^\n]+/)[0] + ')');
assert.equal(fmt(1.25, 2, ' kr'), '1,25 kr');
assert.equal(fmt(-0.04, 1, ' °C'), '0,0 °C');
const app = fs.readFileSync('ewapp/static/app.js', 'utf8');
const effekt = vm.runInNewContext('const window = {}; ' + app.match(/function effekt\([^\n]+/)[0] + '; effekt');
assert.equal(effekt(80), '80 W');
assert.equal(effekt(0.08 * 1000), '80 W');
assert.equal(effekt(11), '11 W');
assert.equal(effekt(11000), '11,0 kW');
console.log('number-format-ok');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node saknas")
def test_ytorna_anvander_samma_sifferregler():
    result = subprocess.run(["node", "-e", NODE], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "number-format-ok" in result.stdout
