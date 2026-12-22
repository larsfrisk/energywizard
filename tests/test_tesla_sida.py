"""Tesla-sidan: rätt bil hittas, enheter räknas om, saknade värden gissas aldrig och platsen visas bara för ägaren."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import tesla_view as t

ROOT = Path(__file__).resolve().parents[1]
P = "sensor.bil_tyre_pressure_"
CFG = {"evs": [{"id": "leaf", "name": "Nissan", "driver": "nissan"}, {"id": "tesla", "name": "Tesla", "driver": "tesla", "entities": {"soc": "sensor.bil_state_of_charge"}}]}


def _s(state, at="2026-12-22T21:53:40+00:00", **a):
    return {"state": state, "last_updated": at, "attributes": a}


def _hus():
    st = {"sensor.bil_battery_level": _s("63", unit_of_measurement="%"), "sensor.bil_battery_range": _s("157.06", unit_of_measurement="mi"),
          "sensor.bil_estimate_battery_range": _s("100", unit_of_measurement="mi"), "sensor.bil_charging": _s("charging"),
          "sensor.bil_time_to_full_charge": _s("2026-12-25T19:18:55+00:00"), "number.bil_charge_limit": _s("80"),
          "binary_sensor.bil_charge_cable": _s("on"), "lock.bil_lock": _s("locked"), "lock.bil_charge_cable_lock": _s("unlocked"),
          "climate.bil_climate": _s("off", temperature=21.5), "climate.bil_cabin_overheat_protection": _s("cool"),
          "sensor.bil_odometer": _s("144378.03", unit_of_measurement="km"), "zone.home": _s("0", latitude=59.0, longitude=18.0),
          "device_tracker.bil_location": _s("not_home", latitude=59.1, longitude=18.0),
          "update.bil_update": _s("off", installed_version="2026.44.25.2 abc", latest_version="2026.44.25.2")}
    for w, v in (("front_left", "38.0724"), ("front_right", "37.7098"), ("rear_left", "37.7098"), ("rear_right", "unavailable")):
        st[P + w] = _s(v, unit_of_measurement="psi")
    for d in ("front_driver", "front_passenger"):
        st[f"binary_sensor.bil_{d}_door"] = _s("off")
        st[f"binary_sensor.bil_{d}_window"] = _s("off")
    return st


def test_teslan_valjs_inte_nissan():
    assert t.tesla_car(CFG)["id"] == "tesla"
    assert t.tesla_car({"evs": CFG["evs"][:1]}) is None and t.tesla_car({}) is None
    assert "sensor.bil_state_of_charge" in t.template(CFG["evs"][1])


def test_ratt_enhet_nar_bilen_finns_i_tva_integrationer():
    rows = [["sensor.bil_state_of_charge", "tibber", "Lars Tesla", False], ["sensor.bil_odometer", "a", "Lars Tesla", True],
            ["sensor.annan_odometer", "b", "Annas Tesla", True], ["sensor.powerwall_charge", "c", "Powerwall", True]]
    assert t.pick_entities(rows) == ["sensor.bil_odometer"]
    # Inget namn passar: bara om det finns exakt en bil, annars inget alls hellre än fel bil.
    okand = [["sensor.x", "x", "Elbil", False]]
    assert t.pick_entities(okand + rows[1:2] + rows[3:]) == ["sensor.bil_odometer"]
    assert t.pick_entities(okand + rows[1:]) == []


def test_varden_enheter_och_saknade_varden():
    st = _hus()
    v = t.view(list(st), st)
    assert v["tyres"] == {"vf": 2.63, "hf": 2.6, "vb": 2.6, "hb": None, "at": "2026-12-22T21:53:40+00:00"}
    assert (v["soc"], v["range_km"], v["odometer_km"]) == (63.0, 253, 144378)            # mil/miles räknas om, kortaste namnet vinner
    assert v["charge"]["state"] == "charging" and v["charge"]["done_at"].startswith("2026-12-25T19:18")
    assert v["charge"]["cable_locked"] is False and v["locks"]["locked"] is True         # kabelns lås är inte bilens
    assert v["locks"]["doors"] is True and v["locks"]["boot"] is None and v["climate"]["defrost"] is None
    assert v["climate"]["on"] is False and v["climate"]["target"] == 21.5
    assert v["software"] == {"installed": "2026.44.25.2", "update": False, "latest": "2026.44.25.2"}
    assert v["place"] == {"lat": 59.1, "lon": 18.0, "home": False, "zone": None, "km": 11.1}
    st["binary_sensor.bil_front_driver_door"] = _s("unavailable")
    assert t.view(list(st), st)["locks"]["doors"] is None                                # en okänd dörr är inte en stängd dörr
    st["binary_sensor.bil_front_passenger_door"] = _s("on")
    assert t.view(list(st), st)["locks"]["doors"] is False
    st[P + "front_left"] = _s("38", unit_of_measurement="furlong")
    assert t.view(list(st), st)["tyres"]["vf"] is None
    tom = t.view([], {})
    assert tom["tyres"] is None and tom["place"] is None and tom["software"] is None and tom["soc"] is None


def test_varning_for_lagt_tryck():
    mal = t.tyre_target({"front": 2.9, "rear": 2.9})
    assert t.low_wheels({"vf": 2.62, "hf": 2.6, "vb": 2.5, "hb": None}, mal) == ["hf", "vb"]
    assert t.low_wheels({"vf": 1.0}, None) == [] and t.low_wheels(None, mal) == []
    assert t.tyre_target(None) is None and t.tyre_target({}) is None
    for fel in ({"front": 2.9}, {"front": 42, "rear": 42}, {"front": True, "rear": 2.9}, {"front": "2.9", "rear": 2.9}, "2.9", {"front": float("nan"), "rear": 2.9}):
        with pytest.raises(ValueError):
            t.tyre_target(fel)


def test_historiken_fyller_inte_i_dagar_som_saknas():
    ents = [P + "front_left", "sensor.bil_odometer"]
    req = t.statistics_request(ents, "2026-11-23T00:00:00+01:00")
    assert req["statistic_ids"] == ["sensor.bil_odometer", P + "front_left"] and req["units"] == {"pressure": "bar", "distance": "km"}
    h = t.shape_history(ents, {P + "front_left": [{"start": 1, "mean": 2.6543}, {"start": 3, "mean": None}],
                               "sensor.bil_odometer": [{"start": 1, "change": 65.94}, {"start": 3, "change": -2}]}, lambda ms: f"d{ms}")
    assert h["tyres"]["vf"] == [{"d": "d1", "v": 2.654}] and h["tyres"]["hb"] == []
    assert h["km"] == [{"d": "d1", "v": 65.9}, {"d": "d3", "v": 0.0}]
    assert t.shape_history(ents, None, str)["km"] == []


@pytest.fixture
def webb(tmp_path, monkeypatch):
    import importlib.util
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.chdir(ROOT / "webdashboard")
    spec = importlib.util.spec_from_file_location("webdash_tesla", ROOT / "webdashboard/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    st = _hus()

    class Svar:
        def __init__(self, data, text=""):
            self.data, self.text = data, text

        def raise_for_status(self):
            pass

        def json(self):
            return self.data
    rows = [["sensor.bil_state_of_charge", "a", "Bil", False], *([e, "b", "Bil", True] for e in st if not e.startswith("zone."))]
    monkeypatch.setattr(mod.requests, "post", lambda *a, **k: Svar(None, json.dumps(rows)))
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: Svar([{"entity_id": e, **s} for e, s in st.items()]))
    monkeypatch.setattr(mod.house_config, "load_house_config", lambda *a, **k: CFG)
    return mod


def test_platsen_visas_bara_for_agaren(webb, monkeypatch):
    for role in ("owner", "family", "guest"):
        monkeypatch.setattr(webb.AUTH, "session", lambda r, role=role: (role, "x"))
        d = webb.api_tesla(None)
        assert d["ok"] and d["tyres"]["vf"] == 2.63 and (d["place"] is not None) == (role == "owner"), role


def test_rekommenderat_tryck_sparas_bara_av_agaren(webb, monkeypatch):
    import asyncio

    class Req:
        def __init__(self, body):
            self.body = body

        async def json(self):
            return self.body

    def spara(body):
        r = asyncio.run(webb.api_tesla_tyres(Req(body)))
        return 200 if isinstance(r, dict) else r.status_code
    monkeypatch.setattr(webb.AUTH, "session", lambda r: ("family", "x"))
    assert spara({"target": {"front": 2.9, "rear": 2.9}}) == 403 and webb.api_tesla_tyres_get()["target"] is None
    monkeypatch.setattr(webb.AUTH, "session", lambda r: ("owner", "x"))
    assert spara({"target": {"front": 42, "rear": 42}}) == 400
    assert spara({"target": {"front": 2.9, "rear": 3.0}}) == 200
    d = webb.api_tesla(None)
    assert d["tyre_target"] == {"front": 2.9, "rear": 3.0} and d["tyre_low"] == ["hf", "vb"]
    assert spara({"target": None}) == 200 and webb.api_tesla(None)["tyre_low"] == []


def test_kartan_ligger_i_appen_och_bara_kartbilderna_hamtas_utifran():
    js = (ROOT / "webdashboard/static/wd2/tesla.js").read_text(encoding="utf-8")
    assert (ROOT / "webdashboard/static/vendor/leaflet/leaflet.js").stat().st_size > 100_000
    assert "BSD 2-Clause" in (ROOT / "webdashboard/static/vendor/leaflet/LICENSE").read_text(encoding="utf-8")
    # OpenStreetMaps regler: rätt adress, synlig källa och en Referer (sidan skickar annars ingen).
    assert '"https://tile.openstreetmap.org/{z}/{x}/{y}.png"' in js and "© OpenStreetMap contributors" in js
    assert 'referrerPolicy: "strict-origin-when-cross-origin"' in js


def _node(script):
    if shutil.which("node") is None:
        pytest.skip("Node.js required")
    head = r"""
const fs = require('fs'), assert = require('assert/strict');
global.window = {}; global.document = { addEventListener() {}, getElementById: () => null, querySelector: () => null };
global.fmt = (v, n, u) => v == null ? '–' : v.toFixed(n).replace('.', ',') + u; global.esc = String; global.houseTz = () => 'Europe/Stockholm';
eval(fs.readFileSync('webdashboard/static/wd2/tesla.js', 'utf8'));
const T = window.EWTesla, text = (h) => h.replace(/<[^>]+>/g, '');
const bil = (charge, locks) => ({ name: 'Tesla', soc: 63, range_km: 253, charge: { state: null, cable: null, limit: 80, done_at: null, ...charge }, locks: { locked: true, doors: true, windows: true, boot: true, frunk: true, ...locks } });
"""
    r = subprocess.run(["node", "-e", head + script], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_svaret_sager_bara_det_bilen_rapporterar():
    _node(r"""
const a = (c, l) => text(T.answer(bil(c, l)));
assert.match(a({ state: 'charging', cable: true, done_at: '2020-01-03T19:18:00Z' }), /^Tesla laddar, klar till 80 % 3 jan\.? 20:18Bilen är låst\./);
assert.match(a({ state: 'charging', cable: true }), /^Tesla laddarBilen/);
assert.match(a({ state: 'stopped', cable: true }), /är inkopplad men laddar inte/);
assert.match(a({ state: 'complete', cable: true }), /är färdigladdad/);
assert.match(a({ state: 'disconnected', cable: false }), /är inte inkopplad/);
assert.match(a({}), /^TeslaBilen är låst/);                                  // okänt laddläge: ingen gissning
assert.match(a({}, { locked: false, windows: false }), /Bilen är olåst\. En ruta är öppen\./);
assert.doesNotMatch(a({}, { locked: null, doors: null }), /låst|dörr/);
""")


def test_tider_plats_och_dagar():
    _node(r"""
const now = new Date('2026-12-22T22:00:00Z');
assert.equal(T.when('2026-12-22T21:53:00Z', now), '22:53');
assert.equal(T.when('2026-12-25T19:18:00Z', now), 'fredag 20:18');
assert.equal(T.when('skräp', now), '');
assert.equal(text(T.where({ home: true, km: 0 })), 'Hemma');
assert.equal(text(T.where({ home: false, zone: null, km: 12.3 })), 'Borta, 12 km hemifrån');
assert.match(text(T.where(null)), /saknas/);
const days = T.kmDays({ today: '2026-12-22', km: [{ d: '2026-12-22', v: 66 }, { d: '2026-11-23', v: 5 }, { d: '2026-11-22', v: 9 }] });
assert.equal(days.length, 30); assert.equal(days[0].d, '2026-11-23'); assert.equal(days[29].v, 66); assert.equal(days[1].v, null);
const d = { owner: true, tyres: { vf: 2.62, hf: 2.6, vb: 2.6, hb: 2.6, at: null }, tyre_low: [], tyre_target: null };
assert.match(T.tyres(d, null), /data-setlink="bil"/); assert.doesNotMatch(T.tyres(d, null), /⚠️/);
assert.match(text(T.tyres({ ...d, tyre_low: ['vb'], tyre_target: { front: 2.9, rear: 2.9 } }, null)), /Vänster bak⚠️ 2,60[\s\S]*Lågt däcktryck[\s\S]*2,90 bar/);
""")
