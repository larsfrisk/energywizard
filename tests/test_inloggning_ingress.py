"""Inloggningen visas bara när någon verkligen är utloggad (lokal utgåva).

Lars 2026-12-29: inloggningen dök upp då och då utan orsak. Home Assistants session för tillägget går ut när telefonen sover, och
då svarar Home Assistant 401 på allt tills den har förnyats. Där hjälper inget lösenord.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "webdashboard/static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")


def _node(path, script):
    if shutil.which("node") is None:
        pytest.skip("Node.js krävs")
    start, end = APP.index("const INGRESS ="), APP.index("function showLogin()")
    boot = APP[APP.index("async function boot()"):APP.index('document.getElementById("loginform").onsubmit')]
    head = """
const assert = require('assert/strict');
let logins = 0, sent = [], answers = [], shell = 0;
const res = (status, body) => ({ status, ok: status < 400, statusText: '', json: async () => { if (body === undefined) throw new Error('inte JSON'); return body; } });
global.location = { pathname: '%s' };
global.setTimeout = (f, ms) => { if (ms < 90000) setImmediate(f); };
global.fetch = async (p, o) => { sent.push(((o && o.method) || 'GET') + ' ' + p); const a = answers.length > 1 ? answers.shift() : answers[0]; if (a instanceof Error) throw a; return a; };
const box = { setAttribute() {}, lastChild: {}, remove() { box.gone = true; } };
global.document = { createElement: () => box, body: { appendChild() {} }, getElementById: () => null };
const showLogin = () => { logins++; }, setupVisible = () => false;
const setupStatus = async () => null, hideSetup = () => {}, showShell = () => { shell++; }, showRunningVersion = () => {}, refreshRunningVersion = () => {}, showSponsorBanner = () => {}, pageIdFromHash = () => 'x', openPage = () => {};
let PAGES, moneyCurrency, moneySymbol, houseTimezone;
""" % path
    r = subprocess.run(["node", "-e", head + APP[start:end] + boot + "(async () => {" + script + "})().catch((e) => { console.error(e); process.exit(1); });"],
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr


HA = "/api/hassio_ingress/abc/"


def test_utgangen_session_i_home_assistant_ansluter_igen():
    _node(HA, """
answers = [res(401), res(401), res(401), res(200, { role: 'owner' }), res(200, { ok: 1 })];
assert.deepEqual(await api('api/shadow'), { ok: 1 });
assert.equal(logins, 0); assert.equal(sent[0], 'GET api/shadow'); assert.equal(sent.at(-1), 'GET api/shadow'); assert.ok(box.gone);
""")


def test_en_knapptryckning_skickas_inte_i_efterhand():
    _node(HA, """
answers = [res(401), res(200, {})];
await assert.rejects(api('api/car/x/access', { method: 'POST' }), /Home Assistant förnyas/);
await new Promise((ok) => setImmediate(() => setImmediate(() => setImmediate(ok))));
assert.equal(sent.filter((x) => x.startsWith('POST')).length, 1); assert.equal(logins, 0);
""")


def test_fel_losenord_i_home_assistant_ar_inte_utloggad():
    _node(HA, """
answers = [res(401, { detail: 'Fel lösenord' })];
await assert.rejects(api('api/unlock', { method: 'POST' }), /^Error: Fel lösenord$/);
assert.equal(sent.length, 1); assert.equal(logins, 0);
""")


def test_utan_home_assistant_visas_inloggningen_nar_man_ar_utloggad():
    _node("/", """
answers = [res(401, { detail: 'Inte inloggad' })];
await assert.rejects(api('api/shadow'), /not authed/); assert.equal(logins, 1);
answers = [res(200, { role: null })]; await boot(); assert.equal(logins, 2); assert.equal(shell, 0);
""")


@pytest.mark.parametrize("path", [HA, "/"])
def test_start_utan_svar_visar_inte_inloggningen(path):
    _node(path, """
answers = [new TypeError('Load failed'), res(502), res(200, { role: 'owner', pages: [] })];
await boot(); assert.equal(logins, 0); assert.equal(shell, 1);
""")


def test_inloggningen_ar_dold_fran_borjan():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<div id="login" class="off">' in html and html.index('id="shell"') < html.index('id="starting"')
