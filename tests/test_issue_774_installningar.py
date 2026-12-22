"""Alla inställningar i nio sektioner, en i taget, status på System, Dina bilar."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATUS_CARDS = (
    "snapshotstatuscard",
    "hotwaterstatuscard",
    "hotwatercontrolcard",
    "smartplugstatuscard",
)
NOTE = "Det här är vad Home Assistant visade vid skanningen. Det som gäller nu står under Dina bilar."


def _between(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


SEKTIONER = {
    "utrustning": ("Dina bilar", "homesearchbtn", "homesearchresults", "discoverResults", "metercard", "signcard", "sensorcard", "hacard", "mqttcard"),
    "styrning": ("controlownerscard", "shadowcard", "lokalmpccard", "gridrewardscard"),
    "varme": ("setheat",),
    "batteri": ("batplancard", "batpowercard", "arbitrage-card"),
    "bil": ("setcars",),
    "sol": ("setsolar",),
    "elpris": ("pricecard", "setpower"),
    "notiser": ("phonecard", "notifycard", "notifylogcard", "reportmailcard"),
    "appen": ("setlang", "sponsornotice"),
}
# Inställningarna som låg på egna sidor: funktionen som ritar dem, något ur dem, och sidan som nu bara länkar.
FLYTTADE = (
    ("async function mountHeatSettings", "legdays tempcheap indoormin hfmin hfleaddn hwmlseg", "async function renderVarmepump", "varme"),
    ("async function mountCarSettings", "sch-save evrule-save cl-save", "async function renderElbil", "bil"),
    ("async function mountSolarSettings", "solarauto solarlimit solarorder solarforecastsettings solarplant", "async function renderSolceller", "sol"),
    ("async function mountSolarPlant", "spbinv spbsave", "async function renderSolarPayback", "sol"),
    ("async function mountPowerSettings", "peakenabled peaklimit captariffslot", "async function renderElforbrukning", "elpris"),
    ("async function mountReportMail", "mrsmtphost mrsmtpsave", "async function mrCardHtml", "notiser"),
    ("async function mountLokalMpcSetting", "lokalmpcon", "async function mountLokalMpc(", "styrning"),
)


def _funktion(js, start):
    i = js.index(start)
    return js[i:js.index("\n}\n", i)]


def test_varje_sida_lankar_till_sin_sektion_och_har_inte_kvar_inställningen():
    js = (ROOT / "webdashboard/static/app.js").read_text()
    for ny, ord_, sida, sektion in FLYTTADE:
        for o in ord_.split():
            assert o in _funktion(js, ny), (ny, o)
            assert f'"{o}"' not in _funktion(js, sida), (sida, o)
        assert f'setLink("{sektion}")' in _funktion(js, sida), sida


def test_installningar_har_nio_sektioner_och_status_ligger_pa_system():
    js = (ROOT / "webdashboard/static/app.js").read_text()
    settings = _between(js, "async function renderInstallningar", "function wireHomeSearch")
    status = _between(js, "function houseStatusCardsHtml", "function mountHouseStatus")
    system = _between(js, "async function renderSystem", "async function renderInstalls")
    pos = -1
    for sektion, kort in SEKTIONER.items():
        for token in (f'settingsGroupHtml("{sektion}"',) + kort:
            found = settings.index(token)
            assert found > pos, token
            pos = found
    assert "wireSettingsNav({" in settings
    assert "Bilar i house_config.yaml" not in settings
    assert "mountSnapshotStatus" not in settings
    for card in STATUS_CARDS:
        assert card not in settings
        assert card in status
    assert ">Status</h2>" in status
    assert system.index("loadUpdates") < system.index("houseStatusCardsHtml()")
    assert "mountHouseStatus()" in system
    assert 'currentPage !== "system"' in system
    css = (ROOT / "webdashboard/static/style.css").read_text()
    assert ".setnav { position:sticky;" in css
    assert ".setnavbtn { min-height:44px;" in css
    assert NOTE in js


def test_nya_orden_finns_pa_engelska_och_tjeckiska():
    keys = [
        "Dina bilar", "Utrustning", "Styrning", "Värme och varmvatten", "Batteri", "Bil", "Sol",
        "Elpris och nät", "Notiser och rapporter", "Appen",
        "Inställningar", "Status", NOTE,
    ]
    for name in ("en.json", "cs.json"):
        data = json.loads((ROOT / "smartbox/i18n" / name).read_text())
        for key in keys:
            assert data.get(key), (name, key)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_en_sektion_i_taget_med_lat_laddning_och_egen_adress():
    script = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync("webdashboard/static/app.js", "utf8");
const start = source.indexOf("const SETTINGS_GROUPS");
const end = source.indexOf("// Lampmeny (#889)");
const ids = ["utrustning", "styrning", "varme", "batteri", "bil", "sol", "elpris", "notiser", "appen"];
const buttons = ids.map((id) => {
  const b = { dataset: { set: id }, attrs: {}, on: false };
  b.classList = { toggle(name, on) { if (name === "on") b.on = !!on; } };
  b.setAttribute = (k, v) => { b.attrs[k] = v; };
  b.removeAttribute = (k) => { delete b.attrs[k]; };
  return b;
});
const els = { setnavsel: { value: "" } };
for (const id of ids) els["set-" + id] = { id, hidden: true };
els.main = { scrollTop: 500, querySelector: () => ({ querySelectorAll: () => buttons }) };
const clicks = [], opened = [];
const document = { getElementById: (id) => els[id] || null, addEventListener: (t, fn) => clicks.push(fn) };
const ctx = { esc: String, document, assert, els, ids, opened, location: { hash: "#/installningar" }, ignoreHash: "", openPage: (id, o) => opened.push([id, o.fromHash]), ran: [] };
vm.runInNewContext(source.slice(start, end) + `
const html = settingsNavHtml(SETTINGS_GROUPS);
assert.deepEqual([...html.matchAll(/data-set="([^"]+)"/g)].map((m) => m[1]).join(), ids.join());
assert.deepEqual([...html.matchAll(/<option value="([^"]+)"/g)].map((m) => m[1]).join(), ids.join());
const price = settingsGroupHtml("elpris", '<div id="pricecard"></div>');
assert.ok(price.includes('id="set-elpris" hidden') && price.indexOf("Elpris och nät") < price.indexOf("pricecard"));
assert.throws(() => settingsGroupHtml("saknas", ""));
assert.throws(() => setLink("saknas"));
assert.ok(setLink("bil").includes('data-setlink="bil"'));
assert.equal(settingsSectionFromHash("#/installningar/sol"), "sol");
assert.equal(settingsSectionFromHash("#/installningar/hittepa"), "");
assert.equal(settingsSectionFromHash("#/elbil"), "");
const status = houseStatusCardsHtml();
for (const id of ["snapshotstatuscard", "hotwaterstatuscard", "hotwatercontrolcard", "smartplugstatuscard"]) assert.ok(status.includes('id="' + id + '"'), id);
wireSettingsNav({ bil: () => ran.push("bil"), sol: () => ran.push("sol") }, "");
`, ctx);
const visible = () => ids.filter((id) => !els["set-" + id].hidden).join();
assert.equal(visible(), "utrustning");
assert.equal(buttons[0].attrs["aria-current"], "true");
assert.equal(ctx.location.hash, "#/installningar");
buttons[4].onclick();
assert.equal(visible(), "bil");
assert.equal(els.setnavsel.value, "bil");
assert.equal(ctx.location.hash, "#/installningar/bil");
assert.equal(ctx.ignoreHash, "#/installningar/bil");
assert.equal(els.main.scrollTop, 0);
assert.equal(buttons[0].attrs["aria-current"], undefined);
els.setnavsel.value = "sol"; els.setnavsel.onchange();
buttons[4].onclick();
assert.equal(visible(), "bil");
assert.equal(ctx.ran.join(), "bil,sol");
clicks[0]({ preventDefault() {}, target: { closest: () => ({ dataset: { setlink: "varme" } }) } });
assert.equal(ctx.location.hash, "#/installningar/varme");
assert.equal(JSON.stringify(opened), '[["installningar",true]]');
"""
    subprocess.run(["node", "-e", script], cwd=ROOT, check=True)
