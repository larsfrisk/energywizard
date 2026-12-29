"""Den valbara stilen Mjuk (Soft Nordisk): ändrar ingenting förrän den väljs, och husbilden behåller sina färger."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "webdashboard/static"
APP = ROOT / "ewapp/static"


def _selectors(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for head in re.findall(r"([^{}]+)\{", css):
        head = head.strip()
        if head.startswith("@"):
            continue
        while (flat := re.sub(r"\([^()]*\)", "", head)) != head:      # komman inne i :is(...) delar inte väljaren
            head = flat
        yield from (sel.strip() for sel in head.split(","))


def test_mjuk_galler_bara_nar_den_ar_vald():
    web = (WEB / "wd2/mjuk.css").read_text(encoding="utf-8")
    app = (APP / "style.css").read_text(encoding="utf-8").split("===== Mjuk:")
    assert len(app) == 2
    for css in (web, "/*" + app[1]):
        sels = list(_selectors(css))
        assert len(sels) > 40
        assert [s for s in sels if "[data-soft]" not in s] == []


def test_husbilden_behaller_den_vanliga_stilens_farger():
    std = (WEB / "style.css").read_text(encoding="utf-8")
    soft = (WEB / "wd2/mjuk.css").read_text(encoding="utf-8")
    pairs = ((r"^:root \{(.*?)\}", r"^:root\[data-soft\] \.w2-housewrap \{(.*?)\}"),
             (r"^:root\[data-theme=dark\] \{(.*?)\}", r"^:root\[data-soft\]\[data-theme=dark\] \.w2-housewrap \{(.*?)\}"))
    for a, b in pairs:
        want, got = (dict(re.findall(r"(--[\w-]+):([^;]+);", re.search(rx, css, re.S | re.M).group(1))) for rx, css in ((a, std), (b, soft)))
        assert got == {k: want[k] for k in got}
        assert {"--txt", "--mut", "--line", "--primary", "--deep", "--ok", "--warn", "--bad"} <= set(got)


def test_stilen_laddas_sist_och_satts_fore_forsta_ritningen():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.index("wd2/tesla.css") < html.index("wd2/mjuk.css") < html.index('getItem("ew_style") === "soft"') < html.index("<body>")
    assert '"wd2/mjuk.css"' in (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")


def test_valet_sparas_och_klassisk_i_mobilappen_rors_inte():
    if shutil.which("node") is None:
        pytest.skip("Node.js required")
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const src = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const i = src.indexOf('const softStyle ='), code = src.slice(i, src.indexOf('// Alla inställningar ligger här', i));
const attrs = new Set(), store = { ew_style: 'classic' };
const btn = (v) => ({ dataset: { v }, on: false, aria: '', classList: { toggle(_, x) { this.o.on = x; } }, setAttribute(_, x) { this.aria = x; } });
const buttons = [btn('new'), btn('soft')]; buttons.forEach((b) => { b.classList.o = b; });
const ctx = { localStorage: { setItem: (k, v) => { store[k] = v; } }, document: { querySelectorAll: () => buttons,
  documentElement: { hasAttribute: (a) => attrs.has(a), toggleAttribute: (a, on) => { on ? attrs.add(a) : attrs.delete(a); } } } };
vm.createContext(ctx); vm.runInContext(code + ';mountStyleSetting()', ctx);
assert.deepEqual(buttons.map((b) => b.on), [true, false]);
buttons[0].onclick(); assert.equal(store.ew_style, 'classic');           // redan vanlig stil: mobilappens Klassisk är kvar
buttons[1].onclick(); assert.equal(store.ew_style, 'soft'); assert.ok(attrs.has('data-soft'));
assert.deepEqual(buttons.map((b) => b.aria), ['false', 'true']);
buttons[0].onclick(); assert.equal(store.ew_style, 'new'); assert.ok(!attrs.has('data-soft'));
"""
    r = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
