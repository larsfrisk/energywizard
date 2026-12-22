"""Nattligt batteriprov (battery_power_test.py): ordning, säkringsutrymme, uthållig effekt, giltighet och planens användning. Ingen sömn, ingen drivrutin."""
from datetime import datetime, timedelta

import battery_learning
import battery_power_test as bpt
import fuse_guard


class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s


def _io(clock, power_seq, caps=None, soc=60, apply_ok=True):
    """power_seq: effekt per läsning (W, + = laddar); caps: sekvens av säkringsutrymme (sista upprepas)."""
    log, n, seen = [], {"r": 0, "c": 0}, []

    def read():
        v = power_seq[min(n["r"], len(power_seq) - 1)]; n["r"] += 1
        return {"power_w": v, "soc_pct": soc}

    def cap(intent, w, assumed=None):
        seen.append(assumed)
        seq = caps if caps is not None else [20000]
        if seq == [None]:
            return None
        v = seq[min(n["c"], len(seq) - 1)]; n["c"] += 1
        return v

    def apply(intent, p):
        log.append((intent, p)); return apply_ok
    io = {"read": read, "cap": cap, "apply": apply}
    io["seen"] = seen
    return io, log


def _phase(intent, power_seq, max_w=10000, caps=None, soc=60, reserve=10):
    c = Clock(); io, log = _io(c, power_seq, caps, soc)
    row = bpt.run_phase(intent, max_w, reserve, io, c.sleep, c)
    return row, log


def test_laddning_mats_som_median_efter_uppvarmning():
    row, log = _phase("charge", [0] * 2 + [9000] * 200)
    assert log[0] == ("charge", 10000) and row["ok"] is True
    assert row["w"] == 9000 and row["peak_w"] == 9000 and row["limited"] is False


def test_urladdning_raknas_positiv():
    row, _ = _phase("discharge", [-8000] * 200)
    assert row["ok"] is True and row["w"] == 8000


def test_saker_begransar_bestallningen_och_markeras():
    row, log = _phase("charge", [6000] * 200, caps=[6000])
    assert log[0] == ("charge", 6000) and row["limited"] is True and "mer" in row["note"]


def test_sankt_utrymme_skickar_ny_lagre_bestallning():
    row, log = _phase("charge", [5000] * 200, caps=[9000, 9000, 4000])
    assert ("charge", 4000) in log and log[0][1] == 9000


def test_utan_matdata_hoppas_over():
    row, log = _phase("charge", [0], caps=[None])
    assert row["ok"] is None and log == [] and "säkringen" in row["note"]


def test_enstaka_lag_avlasning_stoppar_inte_men_fyra_i_rad_gor():
    row, log = _phase("charge", [6000] * 200, caps=[9000, 9000, 300, 9000, 9000])
    assert row["ok"] is True and "Stoppades" not in row["note"]
    row, log = _phase("charge", [6000] * 200, caps=[9000, 300])
    assert "Stoppades: säkringen har bara 0.3 kW ledigt" in row["note"] and row["secs"] < 60


def test_for_litet_utrymme_hoppas_over():
    row, log = _phase("charge", [0], caps=[400])
    assert row["ok"] is None and log == []


def test_fullt_batteri_hoppar_over_laddning_och_nara_reserv_urladdning():
    assert _phase("charge", [0], soc=97)[0]["ok"] is None
    assert _phase("discharge", [0], soc=12, reserve=10)[0]["ok"] is None


def test_ingen_effekt_ger_fel():
    row, _ = _phase("charge", [50] * 200)
    assert row["ok"] is False and "bara" in row["note"]


def test_kommando_som_inte_gar_att_skicka():
    c = Clock(); io, _ = _io(c, [0], apply_ok=False)
    row = bpt.run_phase("charge", 10000, 10, io, c.sleep, c)
    assert row["ok"] is False


def test_ordning_urladdning_forst_vid_hog_laddniva():
    assert bpt.order_of(70) == ("discharge", "charge") and bpt.order_of(30) == ("charge", "discharge")


def test_schema_en_gang_per_dygn_inom_fonstret():
    s = {bpt.SETTING_ENABLED: True}
    d = datetime(2026, 12, 4, 23, 0)
    assert bpt.due(s, d) and bpt.due(s, d + timedelta(minutes=20)) and not bpt.due(s, d + timedelta(minutes=30))
    assert not bpt.due(s, d - timedelta(minutes=1))
    s[bpt.SETTING_LAST_DAY] = "2026-12-04"
    assert not bpt.due(s, d)
    assert not bpt.due({}, d)                                       # av som standard (opt-in)
    assert not bpt.due({bpt.SETTING_ENABLED: False}, d)


def test_nattligt_prov_hoppas_over_nar_effekten_redan_nar_taket():
    d = datetime(2026, 12, 4, 23, 5)
    mx = {"charge": 10000.0, "discharge": 10000.0}
    full = {"charge": {"w": 9900, "at": "2026-12-03T23:10:00"}, "discharge": {"w": 10000, "at": "2026-12-03T23:10:00"}}
    on = {bpt.SETTING_ENABLED: True}
    assert not bpt.due({**on, bpt.SETTING_RESULT: full}, d, mx)
    assert bpt.due({**on, bpt.SETTING_RESULT: full}, d, {"charge": 12000.0, "discharge": 10000.0})     # taket höjt: prova igen
    half = dict(full, charge={"w": 6000, "at": "2026-12-03T23:10:00"})
    assert bpt.due({**on, bpt.SETTING_RESULT: half}, d, mx)
    old = {k: dict(v, at="2026-11-20T23:10:00") for k, v in full.items()}                      # för gammalt: prova igen
    assert bpt.due({**on, bpt.SETTING_RESULT: old}, d, mx)
    assert bpt.max_w_by({"max_power_w": 5000, "max_discharge_w": 7000}) == {"charge": 5000.0, "discharge": 7000.0}
    assert bpt.max_w_by({}) == {"charge": 10000.0, "discharge": 10000.0}


def test_giltighet_sextio_dygn_men_nytt_prov_efter_sju():
    r = {"charge": {"w": 8000, "at": "2026-12-04T23:10:00"}, "discharge": {"w": 8000, "at": "2026-12-04T23:10:00"}}
    assert bpt.measured_w(r, "charge", datetime(2027, 2, 2, 23, 0)) == 8000
    assert bpt.measured_w(r, "charge", datetime(2027, 2, 3, 0, 0)) is None
    assert bpt.measured_w({"charge": r["charge"]}, "discharge", datetime(2026, 12, 5)) is None
    mx, on = {"charge": 8000.0, "discharge": 8000.0}, {bpt.SETTING_ENABLED: True, bpt.SETTING_RESULT: r}
    assert not bpt.due(on, datetime(2026, 12, 11, 23, 5), mx)
    assert bpt.due(on, datetime(2026, 12, 12, 23, 5), mx)


def test_prov_som_sakringen_stoppade_ar_bara_en_nedre_grans():
    """Fullt utrymme nästan hela steget, sedan tar säkringen slut: värdet får inte sänka ett högre från tidigare."""
    row, _ = _phase("charge", [6000] * 200, caps=[10000] * 50 + [300])
    assert "Stoppades: säkringen" in row["note"] and row["ok"] is True and row["limited"] is True
    now = datetime(2026, 12, 20, 23, 10)
    old = {"charge": {"w": 9000, "at": "2026-12-01T23:10:00"}}
    assert bpt.merge(old, "charge", {"w": row["w"], "limited": row["limited"]}, now)["charge"]["w"] == 9000


def test_texten_visar_samma_effekt_som_planen():
    now = datetime.now()
    pt = {"charge": {"w": 9000, "at": now.isoformat()}, "discharge": {"w": 8000, "at": now.isoformat()}}
    model = {"use": {"charge_kw": 4.1}, "learned": {"charge_kw": 4.1}}
    cfg = {"max_power_w": 10000}
    txt = battery_learning.describe(model, pt, cfg)
    assert "laddar med 8.1 kW enligt batteriprovet" in txt and "laddar ur med 7.2 kW enligt batteriprovet" in txt and "4.1" not in txt
    assert battery_learning.planning_kw(battery_learning.apply(cfg, model, pt), "charge") == 8.1
    assert "laddar med 4.1 kW" in battery_learning.describe(model, None, cfg)
    capped = battery_learning.describe(model, pt, {"max_charge_w": 5000})        # configens tak bestämmer, inte provet
    assert "8.1" not in capped
    old = {"charge": {"w": 9000, "at": (now - timedelta(days=61)).isoformat()}}
    assert "laddar med 4.1 kW" in battery_learning.describe(model, old, cfg)


def test_begransat_varde_ersatter_inte_hogre():
    now = datetime(2026, 12, 4, 23, 10)
    old = {"charge": {"w": 9000, "at": "2026-12-03T23:10:00"}}
    assert bpt.merge(old, "charge", {"w": 6000, "limited": True}, now)["charge"]["w"] == 9000
    assert bpt.merge(old, "charge", {"w": 6000, "limited": False}, now)["charge"]["w"] == 6000
    assert bpt.merge(old, "charge", {"w": 9500, "limited": True}, now)["charge"]["w"] == 9500
    expired = {"charge": {"w": 9000, "at": "2026-10-01T23:10:00"}}
    assert bpt.merge(expired, "charge", {"w": 6000, "limited": True}, now)["charge"]["w"] == 6000   # utgånget toppvärde fastnar inte


def test_planen_anvander_uppmatt_effekt_men_aldrig_over_config_taket():
    pt = {"charge": {"w": 7000, "at": datetime.now().isoformat()}, "discharge": {"w": 8000, "at": datetime.now().isoformat()}}
    out = battery_learning.apply({"max_power_w": 10000}, None, pt)
    assert battery_learning.planning_kw(out, "charge") == 6.3 and battery_learning.planning_kw(out, "discharge") == 7.2   # 90 % av mätvärdet
    out = battery_learning.apply({"max_power_w": 10000, "max_charge_w": 5000}, None, pt)
    assert battery_learning.planning_kw(out, "charge") == 5.0
    old = {"charge": {"w": 7000, "at": (datetime.now() - timedelta(days=61)).isoformat()}}
    assert battery_learning.planning_kw(battery_learning.apply({"max_power_w": 10000}, None, old), "charge") == 10.0


def test_urladdningstak_mot_exportgransen():
    m = fuse_guard.FuseThermalModel()
    m.update([-5.0, -5.0, -5.0], ts=1000.0)                     # exporterar 5 A per fas (3,5 kW)
    cap = m.battery_discharge_cap_w(16, -3450, 3, 0.0, ts=1001.0)
    assert round(cap) == round(3450 + (16 - 5) * 230 * 3)       # nuvarande urladdning + resterande 11 A per fas
    m.update([-5.0, -14.0, -5.0], ts=1010.0)
    assert m.battery_discharge_cap_w(16, 0, 3, 0.0, ts=1011.0) == 2 * 230 * 3
    assert fuse_guard.FuseThermalModel().battery_discharge_cap_w(16, 0) is None


def test_start_kor_bada_stegen_sparar_resultat_och_aterstaller(monkeypatch):
    import contextlib, json, sys, threading, types
    import system_test
    monkeypatch.setitem(sys.modules, "homeassistant", types.SimpleNamespace(update_states=lambda: None))
    c = Clock()
    state = {"w": 0.0}
    sent = []

    class Drv:
        def supported_intents(self): return {"auto", "hold", "charge", "discharge"}
        def read_state(self): return {"power_w": state["w"], "soc_pct": 60}

    def apply(intent, p):
        sent.append((intent, p))
        state["w"] = {"charge": 7000.0, "discharge": -8000.0}.get(intent, 0.0)
        return True

    class Settings(dict):
        def update(self, **kw): dict.update(self, kw)
    s, ov = Settings(), {}

    class Sh:
        @staticmethod
        @contextlib.contextmanager
        def bypass(): yield
    resumed = []
    ctx = {"driver": Drv(), "cfg": {"control": "styr", "reserve_soc": 10, "max_power_w": 10000}, "apply": apply, "cap": lambda i, w, a=None: 15000,
           "pause_ev": lambda wait: True, "resume_ev": lambda: resumed.append(1)}
    ok, why = bpt.start(ctx, s, lambda k, v: ov.__setitem__(k, v), Sh, sleep=c.sleep, clock=c)
    assert ok, why
    for t in threading.enumerate():
        if t.name == "ew-battery-power-test":
            t.join(5)
    body = json.loads(ov[bpt.OVERRIDE_STATUS])
    assert body["state"] == "done"
    assert [x[0] for x in sent] == ["discharge", "charge", "auto"]
    assert s[bpt.SETTING_RESULT]["charge"]["w"] == 7000 and s[bpt.SETTING_RESULT]["discharge"]["w"] == 8000
    assert s[system_test.SETTING_RESTORE] is False and resumed == [1] and not system_test.active()
    assert s[bpt.SETTING_LAST_DAY] == datetime.now().date().isoformat()


def test_nyss_bestalld_effekt_raknas_som_levererad_och_hojs_inte_under_uppvarmning():
    c = Clock(); io, log = _io(c, [0] * 3 + [6000] * 200, caps=[9000, 12000])
    row = bpt.run_phase("charge", 10000, 10, io, c.sleep, c)
    assumed = [a for a in io["seen"] if a]
    assert io["seen"][0] is None and assumed[0] == 9000 and None in io["seen"][1:]      # först inget, sedan beställd effekt, sedan inget
    assert log[0] == ("charge", 9000) and log[1] == ("charge", 10000)                   # höjningen väntar tills uppvärmningen är över
    assert io["seen"].index(None, 1) > 5
    assert row["ok"] is True


def test_webb_api_ar_agarsyddat_och_av_som_standard(monkeypatch):
    import asyncio, importlib, os, sys
    from pathlib import Path
    from unittest.mock import MagicMock
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "webdashboard")); sys.path.insert(0, str(root / "smartbox"))
    for k, v in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"), ("POSTGRES_DB", "d")):
        os.environ.setdefault(k, v)
    sys.modules.pop("app", None)
    cwd = os.getcwd(); os.chdir(root / "webdashboard")
    try:
        mod = importlib.import_module("app")
    finally:
        os.chdir(cwd)
    store = {}
    monkeypatch.setattr(mod.ew_settings, "update", lambda **values: store.update(values))
    monkeypatch.setattr(mod.ew_settings, "load", lambda: dict(store))
    req = MagicMock()

    async def body(v):
        return v
    monkeypatch.setattr(mod.AUTH, "session", lambda request: ("guest", "guest"))
    req.json = lambda: body({"enabled": True})
    assert asyncio.run(mod.api_battery_power_test_settings(req)).status_code == 403
    req.json = lambda: body({"confirm": True})
    assert asyncio.run(mod.api_battery_power_test_start(req)).status_code == 403
    assert store == {}
    monkeypatch.setattr(mod.AUTH, "session", lambda request: ("owner", "owner"))
    req.json = lambda: body({})                                   # utan uttrycklig bekräftelse startar inget
    assert asyncio.run(mod.api_battery_power_test_start(req)).status_code == 400
    req.json = lambda: body({"enabled": "ja", "time": "25:99"})
    assert asyncio.run(mod.api_battery_power_test_settings(req)).status_code == 400
    req.json = lambda: body({"enabled": True, "time": "23:00"})
    assert asyncio.run(mod.api_battery_power_test_settings(req)) == {"ok": True}
    assert store == {bpt.SETTING_ENABLED: True, bpt.SETTING_TIME: "23:00"}
    assert bpt.enabled({}) is False                               # befintliga installationer: ingen beteendeändring
