"""#774: flödesnodernas namn kommer ur nyckeln, på webb, i appen och på Hemmet-kortet."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

FLOW = r"""
const fs = require("fs");
const assert = require("assert");
global.window = globalThis;
global.matchMedia = () => ({ matches: true });
global.I18N = { lang: "en", tr(s) { return String(s).replaceAll("Sol", "SOL-FEL"); } };
eval(fs.readFileSync(process.argv[1], "utf8"));

const nodes = [
  { key: "sol", label: "Sol", icon: "S", w: 1500, active: true, detail: "1.5 kW", role: "source" },
  { key: "nat", label: "Elnät", icon: "N", w: 8200, active: true, detail: "Köper 8.2 kW", role: "grid" },
  { key: "hus", label: "Hemmet", icon: "H", w: 4000, active: true, detail: "4.0 kW", role: "hub" },
  { key: "batteri", label: "Batteri", icon: "B", w: -500, active: true, detail: "Laddar ur · 40 %", role: "battery" },
  { key: "varmepump", label: "Värmepump", icon: "V", w: 2700, active: true, detail: "Går", role: "load" },
  { key: "ev_sol", label: "Sol EX40", icon: "C", w: 0, active: false, detail: "Laddar inte", role: "load" },
];
let svg = EWLiveFlow.svg({ nodes }, { icons: false });
assert.ok(svg.includes("Solar"), svg);
assert.ok(svg.includes("Grid"), svg);
assert.ok(svg.includes("Battery"), svg);
assert.ok(svg.includes("Heat pump"), svg);
assert.ok(!svg.includes(">Sol<"), "solnoden ska inte heta Sol på engelska");
assert.ok(svg.includes("Sol EX40"), "bilen som heter Sol ska behålla namnet");
assert.ok(svg.includes('data-noi18n=""'), "bilnamnet ska inte översättas av ordlistan");
assert.ok(!svg.includes("SOL-FEL"), "svg ska inte köra ordlistan på namnet");
assert.equal(EWLiveFlow.name(nodes[0]), "Solar");
assert.equal(EWLiveFlow.fixed(nodes[0]), true);
assert.equal(EWLiveFlow.fixed(nodes[5]), false);
assert.equal(EWLiveFlow.name(nodes[5]), "Sol EX40");

global.I18N.lang = "cs";
svg = EWLiveFlow.svg({ nodes }, { compact: true, icons: false });
assert.ok(svg.includes("Slunce"), svg);
assert.ok(svg.includes("Tepelné čerpadlo"), "hela namnet, inte bara första ordet");
assert.ok(svg.includes(">Sol<") || svg.includes(">Sol EX40<") || svg.includes("Sol<"), svg);
assert.ok(!svg.includes("Tepelné<"), "kompakt läge ska inte klippa ett fast namn");

global.I18N.lang = "de";
svg = EWLiveFlow.svg({ nodes }, { icons: false });
assert.ok(svg.includes(">Sol<"), "okänt språk faller tillbaka på svenska");
assert.ok(svg.includes("Elnät"), svg);
console.log("flow-ok");
"""

CARD = r"""
const fs = require("fs");
const assert = require("assert");
class HTMLElement {}
global.HTMLElement = HTMLElement;
const registry = new Map();
global.customElements = { get: (t) => registry.get(t), define: (t, c) => registry.set(t, c) };
global.window = globalThis;
global.console.info = () => {};
eval(fs.readFileSync(process.argv[1], "utf8"));

const flow = [
  { k: "sol", l: "Sol", r: "source", w: 1500, on: true, d: "1.5 kW" },
  { k: "nat", l: "Elnät", r: "grid", w: -2000, on: true, d: "Säljer 2.0 kW" },
  { k: "hus", l: "Hemmet", r: "hub", w: 4000, on: true, d: "4.0 kW" },
  { k: "batteri", l: "Batteri", r: "battery", w: 800, on: true, d: "Laddar · 70 %" },
  { k: "varmepump", l: "Värmepump", r: "load", w: 2700, on: true, d: "Går · inne 21 °C" },
  { k: "varmvatten", l: "Varmvatten", r: "load", w: 0, on: false, d: "48 °C" },
  { k: "spabad", l: "Spabad", r: "load", w: 2000, on: true, d: "38.0 °C · värms" },
  { k: "ev_sol", l: "Sol", r: "load", w: 0, on: false, d: "Laddar inte · 80 %" },
];
const card = new (customElements.get("energywizard-house-card"))();
card._tab = "now";
function draw(language) {
  card._config = { language };
  card._hass = { language, states: {} };
  return card._now({ flow }, card._t());
}
let html = draw("en");
for (const word of ["Solar", "Grid", "Battery", "Heat pump", "Hot water", "Spa", "selling", "charging", "running", "indoors", "being heated", "not charging"]) {
  assert.ok(html.includes(word), word + " saknas: " + html);
}
assert.ok(html.includes(">Sol<"), "bilen Sol ska stå kvar");
assert.equal((html.match(/>Sol</g) || []).length, 1);
flow[4].d = "ingen tillsats · uppskattad";
html = draw("en");
assert.ok(html.includes("no aux heat") && html.includes("estimated"), html);
flow[4].d = "Går · inne 21 °C";

html = draw("cs-CZ");
for (const word of ["Slunce", "Síť", "Baterie", "Tepelné čerpadlo", "Teplá voda", "Vířivka", "prodej", "nabíjení", "běží", "uvnitř", "ohřívá se", "nenabíjí se"]) {
  assert.ok(html.includes(word), word + " saknas");
}
assert.equal((html.match(/>Sol</g) || []).length, 1, "bilnamnet ska inte bli Slunce");
flow[4].d = "ingen tillsats · uppskattad";
html = draw("cs");
assert.ok(html.includes("bez dotopu") && html.includes("odhad"), html);
flow[4].d = "Går · inne 21 °C";

html = draw("sv");
assert.ok(html.includes(">Sol<") && html.includes(">Elnät<") && html.includes("Köper") === false);
assert.ok(html.includes("Säljer") && html.includes("Går") && html.includes("inne 21"));
assert.ok(!html.includes("selling") && !html.includes("Solar"));

html = draw("de");
assert.ok(html.includes(">Sol<") && html.includes("Säljer") && !html.includes("Solar"));
console.log("card-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_just_nu_namn_ur_nyckel():
    result = subprocess.run(
        ["node", "-e", FLOW, str(ROOT / "smartbox" / "static" / "liveflow.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0 and "flow-ok" in result.stdout, result.stdout + result.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_hemmet_kortet_namn_ur_nyckel():
    result = subprocess.run(
        ["node", "-e", CARD, str(ROOT / "ha-cards" / "energywizard-cards.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0 and "card-ok" in result.stdout, result.stdout + result.stderr
