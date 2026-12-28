"""Översiktens stil på alla flikar: svaret överst säger bara det som är uppmätt eller planerat, aldrig en gissning,
och lampgruppernas knappar visar lampornas läge i Home Assistant."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
HEAD = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const src = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const cut = (a, b) => { const i = src.indexOf(a); assert.ok(i >= 0, a); return src.slice(i, src.indexOf(b, i)); };
const ctx = { window: {}, Date, Map, Set, Math, esc: (x) => String(x), fmt: (v, n, u) => v == null ? '–' : v.toFixed(n) + u,
  hhmm: (d) => d.toTimeString().slice(0, 5), goalDay: () => 'imorgon', statTile: (l, v, s) => `[${l}|${v}|${s || ''}]` };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('webdashboard/static/wd2/flikar.js', 'utf8'), ctx);
ctx.EWFlik = ctx.window.EWFlik;
const run = (code) => vm.runInContext(code, ctx);
"""


def _node(script):
    if shutil.which("node") is None:
        pytest.skip("Node.js required")
    r = subprocess.run(["node", "-e", HEAD + script], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_elbilens_svar_skiljer_plan_fran_uppmatt_laddning():
    _node(r"""
run(cut('const evPlanCars', 'const WD = ['));
const iso = (min) => { const d = new Date(Math.floor(Date.now() / 9e5) * 9e5 + min * 6e4); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 19); };
const plan = (from, n, car = 'tesla') => Array.from({ length: n }, (_, i) => ({ car, t: iso(from + i * 15), kw: 4, soc0: 50 + i, soc1: 51 + i }));
const ans = (d) => run('evAnswer')(d);
assert.match(ans({ cars: [], plan: [] }), /Ingen laddning planerad just nu/);
// Första passet räknas, inte pass två. 4 kvartar x 4 kW = 4 kWh.
let h = ans({ cars: [], plan: [...plan(60, 4), ...plan(300, 8)] });
assert.match(h, /Nästa laddning<\/span> <span data-noi18n>\d\d:\d\d–\d\d:\d\d/); assert.match(h, /4\.0 kWh/); assert.match(h, /till 54 %/);
// En kvart nu i planen är inte laddning förrän bilen drar ström.
h = ans({ cars: [{ power_kw: 0 }], plan: plan(0, 4) });
assert.match(h, /Laddning planerad till/); assert.doesNotMatch(h, /Laddar nu/);
assert.match(ans({ cars: [{ power_kw: 7 }], plan: plan(0, 4) }), /Laddar nu till/);
// Laddar utanför planen: säg det, och ett gammalt värde räknas inte som laddning.
assert.match(ans({ cars: [{ power_kw: 7 }], plan: plan(60, 4) }), /Laddar just nu/);
assert.match(ans({ cars: [{ power_kw: 7, stale: true }], plan: [] }), /Ingen laddning planerad/);
""")


def test_lampgruppens_lage_kommer_fran_home_assistant():
    _node(r"""
run(cut('const LAMP_DAYS', 'async function mountLampMenu') + cut('function lampGroupOn', 'function lampRefresh'));
const set = (states, groups) => { ctx._l = { entities: Object.entries(states).map(([entity, state]) => ({ entity, state })), config: { groups: groups.map((entities, i) => ({ id: 'g' + i, entities })) } }; run('_lamp = _l'); };
vm.runInContext('var _lamp;', ctx);
set({ 'light.a': 'on', 'light.b': 'off', 'light.c': 'unavailable' }, [['light.a', 'light.b'], ['light.b'], ['light.c'], []]);
assert.deepEqual(run('_lamp.config.groups.map(lampGroupOn)').join(), 'true,false,,');      // okänt läge är varken tänt eller släckt
assert.match(run('lampAnswerHtml()'), /Det lyser hemma[\s\S]*1 \/ 2/);
set({ 'light.b': 'off' }, [['light.b']]);
assert.match(run('lampAnswerHtml()'), /Alla lampgrupper är släckta/);
set({}, [['light.b']]);
assert.equal(run('lampAnswerHtml()'), '');                                                    // hellre inget svar än en gissning
const row = run('lampScheduleRow');
assert.match(row({ action: 'on', trigger: 'sunset', offset_min: -30, days: [] }), /Tänd[\s\S]*Solnedgång[\s\S]*−30 min[\s\S]*Alla dagar/);
assert.match(row({ action: 'off', trigger: 'time', time: '23:15', days: [0, 6], enabled: false }), /Släck[\s\S]*23:15[\s\S]*Mån[\s\S]*Sön[\s\S]*Pausat/);
""")


def test_solmanaden_visar_inget_utan_matdata():
    _node(r"""
run(cut('function solarMonthHtml', 'async function renderSolarPayback').replace('moneyUnit()', '"kr"').replace('moneyUnit()', '"kr"'));
ctx.moneyUnit = () => 'kr';
assert.equal(run('solarMonthHtml(undefined)'), '');
assert.match(run('solarMonthHtml({ own_kwh: 24, sold_kwh: 6, saving_kr: 37, income_kr: null })'), /Egenanvänt[\s\S]*24 kWh[\s\S]*37 kr[\s\S]*Såld solel[\s\S]*6 kWh/);
assert.doesNotMatch(run('solarMonthHtml({ own_kwh: 24, sold_kwh: 6, battery_sold_kwh: 0.2 })'), /batteriet/);
assert.match(run('solarMonthHtml({ own_kwh: 12, sold_kwh: 15, income_kr: 40, battery_sold_kwh: 35, battery_income_kr: 120 })'), /Såld solel[\s\S]*15 kWh[\s\S]*40 kr[\s\S]*--e-bat[\s\S]*Sålt från batteriet[\s\S]*35 kWh[\s\S]*120 kr/);
""")


def test_stilen_ar_inkopplad_och_laddas_fore_app_js():
    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    assert html.index("wd2/flikar.js") < html.index("static/app.js")
    assert '"wd2/flikar.css", "wd2/flikar.js"' in (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
