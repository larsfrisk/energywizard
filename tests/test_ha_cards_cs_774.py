"""#774: Home Assistant-korten har tjeckiska texter, samma nycklar som engelskan."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NODE = r"""
const fs = require("fs");
const assert = require("assert");
class HTMLElement {
  querySelector() { return null; }
  querySelectorAll() { return []; }
  appendChild() {}
}
global.HTMLElement = HTMLElement;
const registry = new Map();
global.customElements = { get: (t) => registry.get(t), define: (t, c) => registry.set(t, c) };
global.document = { createElement: (tag) => { const C = registry.get(tag); return C ? new C() : new HTMLElement(); } };
global.window = globalThis;
global.CustomEvent = class { constructor(type, opts) { this.type = type; this.detail = opts && opts.detail; } };
eval(fs.readFileSync(process.argv[1], "utf8") + "\nglobalThis.__EW={text:EW_TEXT,editor:EW_EDITOR_TEXT};");

function keys(o, prefix) {
  const out = [];
  for (const k of Object.keys(o)) {
    const v = o[k];
    if (v && typeof v === "object" && !Array.isArray(v)) out.push(...keys(v, prefix + k + "."));
    else out.push(prefix + k);
  }
  return out.sort();
}
const en = globalThis.__EW.text.en, cs = globalThis.__EW.text.cs;
assert.deepStrictEqual(keys(cs, ""), keys(en, ""), "cs ska ha samma nycklar som en");
assert.equal(cs.house, "Dům");
assert.equal(cs.awayModes.Borta, "Pryč");
assert.equal(cs.cheapUntil("07:00"), "Levné do 07:00");
assert.equal(cs.batPlan.discharge, "Vybíjí");
assert.equal(globalThis.__EW.editor.cs.language, "Jazyk");
assert.deepStrictEqual(keys(globalThis.__EW.editor.cs, ""), keys(globalThis.__EW.editor.en, ""));

const card = new (customElements.get("energywizard-house-card"))();
card._config = { language: "cs-CZ" };
assert.equal(card._t().house, "Dům", "cs-CZ ska bli cs");
card._config = { language: "de" };
assert.equal(card._t().house, "Hemmet", "okänt språk faller tillbaka på svenska");

const ed = customElements.get("energywizard-house-card").getConfigElement();
ed.setConfig({ language: "cs" });
assert.equal(ed._data().language, "cs");
ed.setConfig({ language: "de" });
assert.equal(ed._data().language, "");
console.log("cs-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_korten_har_tjeckiska():
    result = subprocess.run(
        ["node", "-e", NODE, str(ROOT / "ha-cards" / "energywizard-cards.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0 and "cs-ok" in result.stdout, result.stdout + result.stderr
