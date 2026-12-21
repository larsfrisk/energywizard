"""Den lokala utgåvan: inget lämnar huset till EnergyWizards servrar, och planeringen går inte att flytta ut."""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
import requests

import ew_settings
import genomlysning
import lokal
import news_feed
import news_signup
import planner_bridge
import planner_status
import portal_signup
import telemetry
import update_check
import weather

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.lokal_drift


@pytest.fixture
def nat(monkeypatch):
    """Alla nätanrop registreras och stoppas."""
    calls = []

    def stop(self, request, **kw):
        calls.append(request.url)
        raise requests.exceptions.ConnectionError("test: inget nät")

    monkeypatch.setattr(requests.Session, "send", stop)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open",
                        lambda self, u, *a, **k: calls.append(getattr(u, "full_url", u)) or (_ for _ in ()).throw(OSError("inget nät")))
    return calls


@pytest.fixture
def sparat(monkeypatch, tmp_path):
    p = tmp_path / "energywizard.json"
    p.write_text(json.dumps({
        "planner_token": "hemlig", "planner_mode": "remote", "planner_url": "https://energywizzard.profitalgos.com/planner",
        "planner_status": "active", "planner_email": "a@b.se", "genomlysning_enabled": True,
        "genomlysning_shown_at": "2026-12-01T00:00:00+00:00", "news_signup": {"token": "t", "status": "pending"}}))
    monkeypatch.setattr(ew_settings, "PATH", str(p))
    monkeypatch.setattr(ew_settings, "_cache", {"mtime": None, "data": {}})
    return p


def test_laset_ar_pa():
    assert lokal.LOKAL is True


@pytest.mark.parametrize("env", [{}, {"EW_PLANNER_MODE": "remote"}, {"EW_PLANNER_MODE": "shadow"},
                                 {"EW_PLANNER_MODE": "remote", "EW_PLANNER_URL": "https://annan.example", "EW_PLANNER_TOKEN": "x"}])
def test_planeringen_ar_alltid_lokal(monkeypatch, sparat, nat, env):
    for k in ("EW_PLANNER_MODE", "EW_PLANNER_URL", "EW_PLANNER_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    klocka = [0.0]
    bridge = planner_bridge.Bridge(echo=lambda *_: None, clock=lambda: klocka[0])

    class Motor:
        def evaluate(self, state):
            return {"från": "motorn", "state": state}

    for t in (0.0, 60.0, 3600.0):
        klocka[0] = t
        assert bridge.evaluate(Motor(), {"a": 1}) == {"från": "motorn", "state": {"a": 1}}
        assert bridge.mode == "local"
    assert nat == []
    assert planner_status.cloud_status(ew_settings.get)["status"] == "local"
    assert planner_status.cloud_status(ew_settings.get)["active"] is False


def test_inget_skickas(monkeypatch, sparat, nat):
    import ha_support
    monkeypatch.setattr(ha_support, "status", lambda *a, **k: {"active": True})
    cfg = {"house_id": "x"}
    fore = sparat.read_text()
    telemetry.maybe_send_daily(cfg)
    telemetry.send_driver_snapshot(cfg, True)
    telemetry.report_error(cfg, "m", "ValueError")
    telemetry.maybe_poll_log_request(cfg)
    telemetry.maybe_poll_ha_support(cfg)
    assert genomlysning.maybe_send(cfg) == "off"
    for f in (lambda: telemetry.send_support_bundle("logg", cfg), lambda: telemetry.register_ha_grant(cfg, None),
              lambda: telemetry.open_ha_support_case(cfg, "2027-01-01", "x"), lambda: telemetry.send_ha_snapshot(cfg)):
        with pytest.raises(telemetry.CollectorOff):
            f()
    with pytest.raises(portal_signup.PortalError):
        portal_signup.register("a@b.se")
    with pytest.raises(news_signup.NewsError):
        news_signup.subscribe("a@b.se", "sv")
    assert news_signup.state(refresh=True)["dismissed"] is True
    assert news_feed.issues("sv") == []
    monkeypatch.delenv("EW_GEOCODING_URL", raising=False)
    assert weather.place_name(59.61, 16.54, "sv") is None
    assert nat == []
    assert sparat.read_text() == fore                  # inget telemetri-id skapas


def test_versionsfragan_stannar_hos_supervisor(monkeypatch, nat):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    update_check._refresh()
    monkeypatch.delenv("SUPERVISOR_TOKEN")
    monkeypatch.setenv("APP_VERSION", "1.500")
    update_check._refresh()
    assert update_check.android_status(block=True) is None
    assert nat == ["http://supervisor/addons/self/info"]


@pytest.mark.parametrize("url,stopp", [
    ("https://energywizzard.profitalgos.com/telemetry/x", True), ("https://PROFITALGOS.com./", True),
    ("https://nominatim.openstreetmap.org/reverse", True), ("https://api.github.com/repos/murre87/x/actions", True),
    ("https://murre87.github.io/energywizard/data/channels.json", True),
    ("https://inteprofitalgos.com/", False), ("https://www.elprisetjustnu.se/api/v1/prices/", False),
    ("https://api.open-meteo.com/v1/forecast", False), ("http://supervisor/core/api", False)])
def test_sparrlistan(url, stopp):
    assert lokal.blocked(url) is stopp


def test_sparren_ligger_under_requests_och_urllib():
    kod = """
import sys, urllib.request; sys.path.insert(0, 'smartbox')
import requests, lokal
lokal.install(); lokal.install()
for f in (lambda: requests.get('https://x.profitalgos.com/'), lambda: requests.Session().post('https://profitalgos.com/')):
    try: f(); raise SystemExit('släpptes igenom')
    except requests.exceptions.ConnectionError as e: assert 'spärrad' in str(e), e
try: urllib.request.urlopen('https://profitalgos.com/'); raise SystemExit('släpptes igenom')
except lokal.BlockedHost: pass
"""
    r = subprocess.run([sys.executable, "-c", kod], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_alla_processer_lagger_pa_sparren_fore_ovriga_moduler():
    for f, forst in (("smartbox/main.py", "import nordpool"), ("webdashboard/app.py", "import webauth"),
                     ("ewapp/app.py", "import homeassistant")):
        s = (ROOT / f).read_text(encoding="utf-8")
        assert 0 < s.index("lokal.install()") < s.index(forst), f


def test_ingen_adress_till_originalets_servrar_i_koden():
    fel = []
    for d in ("smartbox", "webdashboard", "ewapp", "ha-addon"):
        for p in (ROOT / d).rglob("*"):
            if p.suffix not in (".py", ".js", ".html", ".css", ".sh", ".yaml", ".yml", ".json") and p.name != "Dockerfile":
                continue
            if p.name == "lokal.py":
                continue
            for n, rad in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if "profitalgos" in rad.lower():
                    fel.append(f"{p.relative_to(ROOT)}:{n}")
    assert not fel, "Anrop till originalets servrar har kommit tillbaka: " + ", ".join(fel)


def test_webbsidorna_laddar_inget_fran_andra_servrar():
    for f in ("webdashboard/static/index.html", "ewapp/static/index.html"):
        s = (ROOT / f).read_text(encoding="utf-8")
        assert not re.findall(r'<(?:script|link|img|iframe)[^>]+(?:src|href)="(?:https?:)?//[^"]+"', s), f
    assert (ROOT / "webdashboard/static/vendor/echarts/echarts.min.js").stat().st_size > 500_000


# ---- flytten av data (lokal/flytta_filer.py) ----
@pytest.fixture
def appar(tmp_path):
    d = {k: tmp_path / k for k in ("oc", "od", "nc", "nd")}
    for p in d.values():
        p.mkdir()
    pg = d["oc"] / "pgdata"
    (pg / "base" / "1").mkdir(parents=True)
    (pg / "pg_notify").mkdir()                         # tomma mappar måste med, annars startar inte databasen
    (pg / "PG_VERSION").write_text("17\n")
    (pg / "base" / "1" / "1259").write_bytes(os.urandom(300_000))
    os.chmod(pg, 0o700)
    (d["oc"] / "house_config.yaml").write_text("house_id: x\n")
    (d["od"] / "options.json").write_text('{"dashboard_password": "gammalt"}')
    (d["nd"] / "options.json").write_text("{}")
    (d["od"] / "energywizard.json").write_text(json.dumps({
        "telemetry_id": "abc", "planner_token": "hemlig", "planner_url": "u", "genomlysning_id": "g", "price_area": "SE3",
        "ha_token": "behåll", "portal_signup": {"api_key": "k"}, "sharp_verification": {"ok": 1}}))
    os.chmod(d["od"] / "energywizard.json", 0o600)
    (d["od"] / ".energywizard.json.telemetry_id").write_text("abc")
    (d["od"] / "battery-commands.sqlite3").write_bytes(b"x" * 1000)
    return d


def flytta(lage, d):
    return subprocess.run([sys.executable, str(ROOT / "lokal/flytta_filer.py"), lage, *(str(d[k]) for k in ("oc", "od", "nc", "nd"))],
                          capture_output=True, text=True, timeout=60)


def test_flytten_tar_med_allt_inlart_och_lamnar_kallan_orord(appar):
    fore = {p: p.read_bytes() for k in ("oc", "od") for p in appar[k].rglob("*") if p.is_file()}
    r = flytta("kopiera", appar)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "hemlig" not in r.stdout
    assert fore == {p: p.read_bytes() for k in ("oc", "od") for p in appar[k].rglob("*") if p.is_file()}
    assert (appar["nc"] / "pgdata/base/1/1259").read_bytes() == (appar["oc"] / "pgdata/base/1/1259").read_bytes()
    assert (appar["nc"] / "pgdata/pg_notify").is_dir()
    assert (appar["nc"] / "pgdata").stat().st_mode & 0o777 == 0o700
    assert (appar["nc"] / "house_config.yaml").is_file()
    assert (appar["nd"] / "battery-commands.sqlite3").stat().st_size == 1000
    s = json.loads((appar["nd"] / "energywizard.json").read_text())
    assert s == {"price_area": "SE3", "ha_token": "behåll", "sharp_verification": {"ok": 1}, "shadow_mode": True}
    assert (appar["nd"] / "energywizard.json").stat().st_mode & 0o777 == 0o600
    assert (appar["nd"] / "options.json").read_text() == "{}"
    assert not list(appar["nd"].glob("*telemetry_id*")) and not (appar["nd"] / ".flytt").exists() and not (appar["nc"] / ".flytt").exists()


def test_flytten_skriver_aldrig_over_och_kontrollen_andrar_inget(appar):
    assert flytta("kontroll", appar).returncode == 0
    assert [p.name for p in appar["nc"].iterdir()] == []
    assert flytta("kopiera", appar).returncode == 0
    r = flytta("kopiera", appar)
    assert r.returncode == 1 and "har redan data" in r.stdout


def test_flytten_kan_koras_om_efter_avbrott(appar):
    (appar["nc"] / ".flytt" / "pgdata").mkdir(parents=True)
    assert flytta("kopiera", appar).returncode == 0


# ---- husbild A (webdashboard/static/wd2/husbild_a.js) ----
def test_husbild_a_ar_inkopplad():
    wd2 = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    assert "EWHusA.render({" in wd2 and "EWHusA.bind(root, rerender)" in wd2
    assert html.index("wd2/husbild_a.js") < html.index("wd2/wd2.js")


def test_husbild_a_ritar_bilar_spabad_och_tal_saknade_varden():
    kod = r"""
const fs = require('fs'); global.window = {}; global.localStorage = { getItem: () => null, setItem() {} };
eval(fs.readFileSync('webdashboard/static/wd2/husbild_a.js', 'utf8'));
const A = window.EWHusA, assert = require('assert'); assert(A.on());
const E = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';'), N = (v, n) => Number(v).toFixed(n);
const n = (key, label, w, detail) => ({ key, label, w, detail, active: !!w, page: '' });
const rita = (o) => A.render({ d: { indoor_temp: 21 }, cars: [], animate: true, fw: (w) => w == null ? '–' : w + ' W', short: (t, k) => String(t || '').slice(0, k),
  pg: () => '', E, N, balance: '', paused: false, variants: [['e', 'E Energibalans'], ['f', 'F Raka']], mobile: false, ...o });
const h = (s) => +/viewBox="0 0 640 (\d+)"/.exec(s)[1];
const bil = [n('ev_t', 'Tesla', 7000, '50 %'), n('ev_n', 'Nissan', 0, 'ej ansluten')];
const full = rita({ cars: bil, spa: n('spabad', 'Spabad', 2000, '38 °C'), nat: n('nat', 'Elnät', 900, 'köper'), sol: n('sol', 'Sol', 0, ''), hus: n('hus', 'Hemmet', 9000, ''),
  bat: n('batteri', 'Batteri', -500, '62 %'), pump: n('varmepump', 'Värmepump', 900, 'värmer'), hw: n('varmvatten', 'Varmvatten', 0, '49 °C') });
for (const t of ['Tesla', 'Nissan', 'Spabad', 'Elnät', '62 %', '49 °C']) assert(full.includes(t), t);
assert(!/undefined|NaN|\[object/.test(full), 'trasiga värden');
assert.equal((full.match(/M541\.5 324\.6/g) || []).length, 1);            // bara Teslan är en Model 3
assert(h(full) > h(rita({ cars: bil.slice(0, 1) })));                      // bilden växer med raderna
assert(!/undefined|NaN/.test(rita({ d: {} })));                            // tomt hus
assert(!rita({ cars: [n('ev_x', '<img src=x>', 0, '<b>')] }).includes('<img'));
assert(rita({ mobile: true }).includes('data-husa-off'));
"""
    r = subprocess.run(["node", "-e", kod], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


# ---- elmätaren: ett oförändrat värde är inte en frusen mätare (2026-12-21) ----
@pytest.mark.parametrize("alder,okand", [
    ({"power": 5, "power_production": 5}, False),
    ({"power": 5, "power_production": 20000}, False),       # säljer 0 W hela natten
    ({"power": 20000, "power_production": 5}, False),       # köper 0 W hela dagen
    ({"power": 300, "power_production": 20000}, True),      # hela mätaren står still
])
def test_oforandrad_saljeffekt_ar_inte_en_frusen_matare(monkeypatch, alder, okand):
    from datetime import datetime, timedelta, timezone
    import homeassistant as ha
    pre = "sensor.tibber_pulse_irsta_prastgard_9_"
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(ha, "_states_cache", {pre + k: {"state": "0", "last_reported": (nu - timedelta(seconds=a)).isoformat()} for k, a in alder.items()})
    assert (ha._meter_stale_entity({"import_w": pre + "power", "export_w": pre + "power_production"}) is not None) is okand


def test_en_annan_matare_ursaktar_inte_en_frusen(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import homeassistant as ha
    nu = datetime.now(timezone.utc)
    monkeypatch.setattr(ha, "_states_cache", {
        "sensor.tibber_pulse_hemma_power": {"state": "1", "last_reported": (nu - timedelta(seconds=900)).isoformat()},
        "sensor.solis_s6_current_l1": {"state": "1", "last_reported": nu.isoformat()}})
    assert ha._meter_stale_entity({"power_w": "sensor.tibber_pulse_hemma_power", "current_l1": "sensor.solis_s6_current_l1"})[0] == "sensor.tibber_pulse_hemma_power"


def test_batteriinlarningen_aterstalls_vid_start():
    s = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")
    assert s.index("import ew_settings as _ew_settings") < s.index("_ew_settings.get(battery_learning.SETTING_MODEL)")


# ---- bygget (lokal.yml, lokal/Dockerfile*) ----
def _las(namn):
    import importlib.util
    spec = importlib.util.spec_from_file_location(namn, ROOT / "lokal" / f"{namn}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_varje_testfil_kors_pa_exakt_en_maskin():
    d = _las("dela_tester")
    delar = d.dela(4)
    alla = [f for h in delar for f in h]
    assert sorted(alla) == d.filer() and len(alla) == len(set(alla)) and all(delar)
    assert "tests/test_lokal.py" in alla
    antal = re.search(r"del: \[([^\]]+)\]", (ROOT / ".github/workflows/lokal.yml").read_text(encoding="utf-8"))[1].split(",")
    assert len(antal) == 4


def test_grunden_har_samma_paket_som_originalets_dockerfile():
    def rader(p):
        t = re.sub(r"^\s*#.*\n", "", (ROOT / p).read_text(encoding="utf-8"), flags=re.M)
        t = re.sub(r"\\\n\s*", " ", t).replace("/smartbox/requirements.txt", "REQ").replace("/tmp/requirements.txt", "REQ")
        return [re.sub(r"\s+", " ", r).strip() for r in t.splitlines()
                if r.startswith("FROM") or (r.startswith("RUN") and re.search(r"apt-get|pip install", r))]
    assert rader("lokal/Dockerfile.bas") == rader("ha-addon/smartbox/Dockerfile")
