"""Visuell kortredigerare (getConfigElement, #558): alla sex korten, fält per kort, config-changed med
standardvärden ute. Körs i node med en minimal DOM-stub; hoppas över där node saknas."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NODE_TEST = r"""
const fs = require("fs");
class HTMLElement {
  attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [] }; return this.shadowRoot; }
  dispatchEvent(ev) { this._lastEvent = ev; return true; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  appendChild() {}
}
global.HTMLElement = HTMLElement;
const registry = new Map();
global.customElements = { get: (t) => registry.get(t), define: (t, c) => registry.set(t, c) };
global.document = { createElement: (tag) => { const C = registry.get(tag); return C ? new C() : new HTMLElement(); } };
global.window = globalThis;
global.CustomEvent = class { constructor(type, opts) { this.type = type; this.detail = opts.detail; } };
eval(fs.readFileSync(process.argv[1], "utf8"));

const want = {
  "energywizard-house-card": ["entity", "title", "tab", "language", "controls"],
  "energywizard-heat-card": ["entity", "title", "language", "controls"],
  "energywizard-car-card": ["entity", "title", "car", "language", "controls"],
  "energywizard-economy-card": ["entity", "title", "period", "language"],
  "energywizard-battery-card": ["entity", "title", "language"],
  "energywizard-bath-card": ["entity", "title", "language"],
};
for (const [tag, fields] of Object.entries(want)) {
  const Card = registry.get(tag);
  if (!Card || typeof Card.getConfigElement !== "function") throw new Error(tag + ": ingen getConfigElement");
  const ed = Card.getConfigElement();
  if (JSON.stringify(ed._fields) !== JSON.stringify(fields)) throw new Error(tag + ": fält " + ed._fields);
  ed.setConfig({ type: "custom:" + tag });
  ed.hass = { language: "sv", states: {} };
  // Standardvärden och tomma fält ska inte skrivas; avvikande värden och type ska med.
  ed._changed({ entity: "sensor.energywizard_kort", title: "Mitt kort", language: "", tab: "plan",
                period: "week", car: "tesla", controls: false });
  const cfg = ed._lastEvent.detail.config;
  if (ed._lastEvent.type !== "config-changed") throw new Error(tag + ": fel händelse");
  if (cfg.type !== "custom:" + tag || cfg.title !== "Mitt kort" || cfg.controls !== false) throw new Error(tag + ": " + JSON.stringify(cfg));
  if ("entity" in cfg || "language" in cfg) throw new Error(tag + ": standardvärde skrevs " + JSON.stringify(cfg));
  if (tag.endsWith("house-card") && cfg.tab !== "plan") throw new Error("house: tab saknas");
  if (tag.endsWith("economy-card") && cfg.period !== "week") throw new Error("economy: period saknas");
  if (tag.endsWith("car-card") && cfg.car !== "tesla") throw new Error("car: car saknas");
}
console.log("editor-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_alla_sex_korten_har_visuell_redigerare():
    r = subprocess.run(["node", "-e", NODE_TEST, str(ROOT / "ha-cards" / "energywizard-cards.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "editor-ok" in r.stdout, r.stdout + r.stderr


HA_FORM_TEST = r"""
const fs = require("fs");
class El {
  constructor(tag) { this.tagName = (tag || "").toUpperCase(); this.children = []; this._listeners = {}; this.dataset = {}; }
  attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [] }; return this.shadowRoot; }
  dispatchEvent(ev) { this._lastEvent = ev; return true; }
  addEventListener(t, f) { (this._listeners[t] = this._listeners[t] || []).push(f); }
  querySelector(sel) { return this.children.find((c) => c.tagName === sel.toUpperCase()) || null; }
  querySelectorAll() { return []; }
  appendChild(c) { this.children.push(c); return c; }
  set innerHTML(v) { this._html = v; if (v === "") this.children = []; }
  get innerHTML() { return this._html || ""; }
}
global.HTMLElement = El;
const registry = new Map();
global.customElements = { get: (t) => registry.get(t), define: (t, c) => registry.set(t, c) };
global.document = { createElement: (tag) => { const C = registry.get(tag); const el = C ? new C() : new El(tag); el.tagName = tag.toUpperCase(); return el; } };
global.window = globalThis;
global.CustomEvent = class { constructor(type, opts) { this.type = type; this.detail = opts.detail; } };
class HaForm extends El { constructor() { super("ha-form"); } }
registry.set("ha-form", HaForm);   // som i riktig HA: redigeraren ska använda ha-form, inte fallbacken
eval(fs.readFileSync(process.argv[1], "utf8"));

const tags = ["energywizard-house-card", "energywizard-heat-card", "energywizard-car-card",
              "energywizard-economy-card", "energywizard-battery-card", "energywizard-bath-card"];
for (const tag of tags) {
  const ed = registry.get(tag).getConfigElement();
  ed.hass = { language: "en", states: {} };
  ed.setConfig({ type: "custom:" + tag });
  const form = ed.querySelector("ha-form");
  if (!form) throw new Error(tag + ": ingen ha-form");
  if (!Array.isArray(form.schema) || !form.schema.length) throw new Error(tag + ": tomt schema");
  for (const s of form.schema) {
    if (!s.name || !s.selector || !Object.keys(s.selector).length) throw new Error(tag + ": trasig schema-post " + JSON.stringify(s));
    if (!(s.name in form.data)) throw new Error(tag + ": data saknar " + s.name);
    if (!form.computeLabel(s)) throw new Error(tag + ": etikett saknas för " + s.name);
  }
  if (form.data.entity !== "sensor.energywizard_kort") throw new Error(tag + ": standard-sensor visas inte");
  // Språkbyte i redigeraren ska byta redigerarens egna etiketter direkt.
  const value = { ...form.data, language: "sv" };
  form._listeners["value-changed"].forEach((f) => f({ detail: { value } }));
  if (ed._lastEvent.detail.config.language !== "sv") throw new Error(tag + ": language skrevs inte");
  const labels = form.schema.map((s) => form.computeLabel(s));
  if (!labels.includes("Språk")) throw new Error(tag + ": etiketterna bytte inte språk: " + labels);
  // Dialogens rundtur: HA sätter tillbaka den skrivna konfigurationen.
  ed.setConfig(ed._lastEvent.detail.config);
  if (!form.schema.map((s) => form.computeLabel(s)).includes("Språk")) throw new Error(tag + ": etiketter efter rundtur");
}
// Konfiguration före hass (HA:s ordning varierar): etiketterna ska ändå följa HA:s språk.
{
  const ed = registry.get("energywizard-house-card").getConfigElement();
  ed.setConfig({ type: "custom:energywizard-house-card" });
  ed.hass = { language: "en", states: {} };
  const form = ed.querySelector("ha-form");
  if (!form.schema.map((s) => form.computeLabel(s)).includes("Language")) throw new Error("setConfig före hass: fel språk");
}
// Ogiltiga YAML-värden visas som standardval, inte tomt; sv-SE räknas som sv.
{
  const ed = registry.get("energywizard-house-card").getConfigElement();
  ed.hass = { language: "en", states: {} };
  ed.setConfig({ type: "custom:energywizard-house-card", tab: "bogus", language: "sv-SE" });
  const form = ed.querySelector("ha-form");
  if (form.data.tab !== "now" || form.data.language !== "sv") throw new Error("ogiltiga värden: " + JSON.stringify(form.data));
  const card = new (registry.get("energywizard-house-card"))();
  card.setConfig({ tab: "bogus" });
  if (card._tab !== "now") throw new Error("house: ogiltig tab ska bli now");
}
console.log("ha-form-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_redigeraren_anvander_ha_form_med_schema_och_etiketter():
    r = subprocess.run(["node", "-e", HA_FORM_TEST, str(ROOT / "ha-cards" / "energywizard-cards.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "ha-form-ok" in r.stdout, r.stdout + r.stderr


def test_redigeraren_finns_i_dist_och_preview():
    js = (ROOT / "dist" / "energywizard-cards.js").read_text(encoding="utf-8")
    assert "getConfigElement" in js and "config-changed" in js and "ha-form" in js
    assert 'customElements.define("energywizard-card-editor"' in js
    assert "editor" in (ROOT / "ha-cards" / "preview.html").read_text(encoding="utf-8")
    assert "visuell redigerare" in (ROOT / "ha-cards" / "README.md").read_text(encoding="utf-8")
