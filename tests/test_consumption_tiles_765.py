"""#765: Elförbrukning-sidans första ruta visade värmepumpens el (avg_w_tot) under rubriken
"⚡ Just nu", så en vilande pump såg ut som ett hus som drog 0,00 kW fast huset drog ~1,45 kW.
Husets totala effekt (house_consumption_w = sol + nät − batteri, som översiktens flöde) ska stå
först under egen tydlig rubrik och pumpen ska ha en egen ruta."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_consumption_tiles_show_house_total_first_and_pump_separately():
    root = Path(__file__).resolve().parents[1]
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
let html = '';
const ctx = {
  window: {},
  payload: null,
  loadPage: async (url, cb) => { assert.equal(url, 'api/consumption'); html = cb(ctx.payload); return null; },
  statTile: (label, value, sub) => `<div class="stat"><div class="v">${value}</div><div class="l">${label}</div>${sub ? `<div class="l">${sub}</div>` : ''}</div>`,
  fmt: (v, dec, unit) => v == null ? '–' : v.toFixed(dec) + unit,
  badge: (kind, text) => text,
  phaseBar: () => '',
  esc: (x) => x,
  setLink: (id) => `<button data-setlink="${id}"></button>`,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('webdashboard/static/wd2/flikar.js', 'utf8'), ctx);
ctx.EWFlik = ctx.window.EWFlik;
vm.runInContext(source.slice(source.indexOf('async function renderElforbrukning('),
                             source.indexOf('async function renderSpabad(')), ctx);
const base = { breakdown: null, fuse_size_a: 25, predicted_base_load_kw: 2.54,
               peak_shaving_active: false, has_heat: true };
(async () => {
  // Pumpen vilar, huset drar 1,45 kW: totalen först, pumpens 0,00 i egen ruta.
  ctx.payload = { ...base, avg_w_tot: 0, house_consumption_w: 1450 };
  await ctx.renderElforbrukning();
  assert.ok(html.includes('1.45 kW') && html.includes('Husets elförbrukning just nu'), html);
  assert.ok(html.includes('nät + sol − batteri'), html);
  assert.ok(html.includes('0.00 kW') && html.includes('Värmepump nu'), html);
  assert.ok(html.indexOf('Husets elförbrukning just nu') < html.indexOf('Värmepump nu'));
  const big = () => html.match(/<div class="fl-tal"><span[^>]*>([^<]*)/)[1].trim();     // svaret överst är husets total
  assert.equal(big(), '1.45 kW');
  assert.ok(html.indexOf('Värmepump nu') < html.indexOf('Prognos baslast'));
  assert.ok(!html.includes('⚡ Just nu') && !html.includes('Hus (bas)'), html);

  // Pumpen går: båda siffrorna syns var för sig.
  ctx.payload = { ...base, avg_w_tot: 800, house_consumption_w: 2100 };
  await ctx.renderElforbrukning();
  assert.ok(html.includes('2.10 kW') && html.includes('0.80 kW'), html);

  // Hus utan värmepump: ingen tom pumpruta, totalen kvar.
  ctx.payload = { ...base, avg_w_tot: 0, house_consumption_w: 900, has_heat: false };
  await ctx.renderElforbrukning();
  assert.ok(!html.includes('Värmepump nu') && html.includes('0.90 kW'), html);

  // Saknad total visas som –, aldrig som pumpens siffra eller 0.
  ctx.payload = { ...base, avg_w_tot: 800, house_consumption_w: null };
  await ctx.renderElforbrukning();
  assert.equal(big(), '–');
  assert.ok(html.includes('0.80 kW'), html);
})().catch((e) => { console.error(e); process.exitCode = 1; });
"""
    subprocess.run(["node", "-e", script], cwd=root, check=True, capture_output=True, text=True)


def test_consumption_tile_labels_are_translated():
    root = Path(__file__).resolve().parents[1]
    for lang in ("en", "cs"):
        catalog = json.loads((root / "smartbox" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        for key in ("Husets elförbrukning just nu", "Värmepump nu", "nät + sol − batteri"):
            assert catalog.get(key), f"{lang}: {key}"
