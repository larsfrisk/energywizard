"""Valet att låta den lokala MPC:n styra batteriet: av från början, dagens plan som reserv och säkerhetsreglerna överst."""
import ast
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import battery_control
import ew_settings
import lokal_mpc as mpc
import lokal_mpc_battery as bat

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 22, 14, 2, tzinfo=TZ)
Q0 = NOW.replace(minute=0)
CFG = {"control": "styr", "plan": True, "capacity_kwh": 34.0, "discharge_floor_soc": 10.0, "normal_max_soc": 95.0, "reserve_soc": 10.0,
       "max_soc": 100.0, "max_power_w": 5000.0, "allow_export": True, "min_change_minutes": 5}
BAT = {"soc_kwh": 17.0, "cap_kwh": 34.0, "min_kwh": 3.4, "max_kwh": 32.3, "charge_kw": 4.0, "discharge_kw": 5.0, "eff_c": 0.93,
       "eff_d": 0.93, "wear": 0.3, "allow_export": True}
ALL = frozenset({"auto", "hold", "idle", "charge", "discharge"})
DAY = {"action_now": "hold", "power_now_w": None, "saving_kr": 12.0, "live_charge_note": "gammal", "input_quality": {}}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    st = {bat.SETTING: True}
    monkeypatch.setattr(ew_settings, "load", lambda: dict(st))
    monkeypatch.setattr(bat, "_plan", None)
    monkeypatch.setattr(bat, "_published", None)
    monkeypatch.setattr(bat, "_steered", set())
    return st


def plan(action="charge", kw=3.0, made=NOW, cfg=CFG):
    rows = [{"t": Q0 + timedelta(minutes=15 * i), "action": action, "battery_kw": kw, "grid_kw": 4.0, "soc_pct": 50.0, "spot": 1.0,
             "known": i < 4} for i in range(8)]
    bat.keep({"made_at": made, "limits": bat.limits(cfg), "rows": rows})


def decide(chosen, **state):
    p = bat.replace(DAY, chosen)
    s = {"soc": 50.0, "price": 1.0, "avg_net_w": 1500.0, "battery_w": 0.0, "meter_fresh": True, "planned_action": p["action_now"],
         "planned_power_w": p["power_now_w"], "plan_saving_kr": p["saving_kr"], **state}
    return battery_control.decide(s, CFG, ALL)


def test_av_från_början_och_bara_true_slår_på(settings):
    plan()
    for value in (None, False, "true", 1):
        settings[bat.SETTING] = value
        assert bat.choose(NOW, CFG, 50.0) == (None, "off")
    settings.clear()
    assert bat.choose(NOW, CFG, 50.0) == (None, "off")
    assert bat.replace(DAY, None) is DAY and bat.replace(None, None) is None


def test_planen_ger_åtgärd_och_effekt_till_batteribeslutet():
    plan("charge", 3.0)
    chosen, why = bat.choose(NOW, CFG, 50.0)
    assert why == "mpc" and chosen == {"action_now": "charge", "power_now_w": 3000.0}
    d = decide(chosen)
    assert (d["intent"], d["power_w"], d["rule"]) == ("charge", 3000.0, "plan") and "sparar" not in d["reason"]
    plan("hold", 0.0)
    assert bat.choose(NOW, CFG, 50.0)[0] == {"action_now": "hold", "power_now_w": None}


def test_utan_färsk_plan_gäller_dagens_batteriplan():
    assert bat.choose(NOW, CFG, 50.0) == (None, "no_plan")
    plan(made=NOW)
    assert bat.choose(NOW + bat.MAX_AGE, CFG, 50.0)[1] == "mpc"            # nästa kvart, innan den nya planen kommit
    assert bat.choose(NOW + bat.MAX_AGE + timedelta(seconds=1), CFG, 50.0) == (None, "no_plan")
    assert bat.choose(NOW - timedelta(minutes=1), CFG, 50.0) == (None, "no_plan")      # klockan har ställts tillbaka


def test_dagens_batteriplan_gäller_vid_nya_gränser_balansering_och_annan_styrning(settings):
    plan()
    assert bat.choose(NOW, {**CFG, "discharge_floor_soc": 20.0}, 50.0) == (None, "limits")
    assert bat.choose(NOW, CFG, 50.0, balancing=True) == (None, "balance")
    assert bat.choose(NOW, {**CFG, "control": "samarbete"}, 50.0) == (None, "not_control")
    assert bat.choose(NOW, {**CFG, "plan": False}, 50.0) == (None, "not_control")
    assert bat.choose(NOW, CFG, None) == (None, "no_soc")
    settings["battery_allow_export"] = False
    assert bat.choose(NOW, CFG, 50.0) == (None, "limits")


@pytest.mark.parametrize("action,state,intent,rule", [
    ("charge", {"meter_fresh": False}, "auto", "stale"),
    ("charge", {"fuse_state": "overload", "fuse_excess_a": 3.0, "battery_w": 3000.0}, "charge", "fuse"),
    ("charge", {"fuse_charge_cap_w": 200.0}, "hold", "fuse_cap"),
    ("charge", {"peak_reached": True, "avg_net_w": 3000.0}, "discharge", "peak"),
    ("charge", {"soc": 95.0}, None, "soc_limit"),
    ("discharge", {"soc": 10.0}, "hold", "reserve"),
    ("discharge", {"ev_charging_grid": True}, "hold", "ev_grid"),
    ("discharge", {"price": -0.1}, "charge", "negative"),
])
def test_säkerhetsreglerna_går_före_mpc(action, state, intent, rule):
    plan(action, -3.0 if action == "discharge" else 3.0)
    d = decide(bat.choose(NOW, CFG, 50.0)[0], **state)
    assert d["rule"] == rule and d["intent"] == (intent or d["intent"]) and not (rule == "soc_limit" and d["intent"] == "charge")


def solve(n=96, *, prices=None, load=1.0, ev=None, cfg=CFG, battery=BAT, **kw):
    times = [Q0 + timedelta(minutes=15 * i) for i in range(n)]
    prices = prices or [(t, 4.0 if i < 16 else 1.0, 3.5 if i < 16 else 0.5, True, 1.0) for i, t in enumerate(times)]
    return bat.make(NOW, times, prices, [load] * n, [0.0] * n, ev or [0.0] * n, battery, cfg, **kw)["rows"]


def test_batteriet_töms_aldrig_i_bilen():
    rows = solve(ev=[11.0 if i < 8 else 0.0 for i in range(96)])
    assert all(r["battery_kw"] >= 0 and r["action"] != "discharge" for r in rows[:8])
    assert any(r["battery_kw"] < -0.5 for r in rows[8:16])


def test_utan_exportlov_beställs_aldrig_urladdning():
    assert any(r["action"] == "discharge" for r in solve())
    assert all(r["action"] != "discharge" for r in solve(battery={**BAT, "allow_export": False}))


def test_effekttariffens_gräns_dämpar_laddningen():
    cheap_first = [(Q0, 1.0 if i < 24 else 4.0, 0.5, True, 1.0) for i in range(96)]
    free, capped = solve(prices=cheap_first), solve(prices=cheap_first, peak=[2.0] * 96)
    assert max(r["grid_kw"] for r in free) > 4.5 and max(r["grid_kw"] for r in capped) <= 2.01
    peak = {"capacity_peak_limit_today_weighted_kw": 3.0, "capacity_peak_limit_weighted_kw": 5.0, "capacity_peak_night_weight": 0.0}
    assert bat.peak_limits(peak, [Q0, Q0.replace(hour=23), Q0 + timedelta(days=1)]) == [3.0, None, 5.0]
    assert bat.peak_limits({}, [Q0]) is None


def test_låsta_kvartar_gäller_bara_urladdning():
    n = 32
    p = mpc.solve([1.0] * 16 + [4.0] * 16, [0.5] * n, [1.0] * n, [0.0] * n, battery={**BAT, "no_discharge": [True] * n})
    assert min(r["battery_kw"] for r in p) >= 0 and all(r["soc_kwh"] >= 16.99 for r in p)


def test_styrda_kvartar_märks():
    bat.mark(NOW)
    assert bat.steered(Q0) and not bat.steered(Q0 - bat.Q)
    bat.mark(NOW + timedelta(hours=5))
    assert not bat.steered(Q0)


def test_main_byter_bara_åtgärden_före_säkerhetsreglerna():
    """Vakten i motorn: MPC:n går in i batteribeslutet en enda gång, före decide(), och når inget annat."""
    src = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    calls = [n.func.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "lokal_mpc_battery"]
    assert sorted(calls) == ["choose", "mark", "publish", "replace"]
    swap, decision = src.index("lokal_mpc_battery.replace("), src.index("_bdec = battery_control.decide(")
    assert src.index("lokal_mpc_battery.choose(") < swap < decision < src.index("battery_commands.apply(_battery_commands", decision)


@pytest.mark.skipif(not os.environ.get("POSTGRES_HOST"), reason="kräver databas")
def test_planen_visas_i_tidslinjen_och_bilens_plan_läses():
    from sqlalchemy import create_engine, text
    url = "postgresql+psycopg://{}:{}@{}:{}/{}".format(
        os.environ.get("POSTGRES_USER", "postgres"), os.environ.get("POSTGRES_PASSWORD", "postgres"), os.environ["POSTGRES_HOST"],
        os.environ.get("POSTGRES_PORT", "5432"), os.environ.get("POSTGRES_DB", "postgres"))
    base = create_engine(url)
    with base.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS mpc_bat_test CASCADE"))
        c.execute(text("CREATE SCHEMA mpc_bat_test"))
    eng = create_engine(url, connect_args={"options": "-csearch_path=mpc_bat_test"})
    try:
        with eng.begin() as c:
            c.execute(text("CREATE TABLE battery_plan_slots (t_slot TIMESTAMPTZ PRIMARY KEY, action TEXT, soc_pct NUMERIC, battery_kw NUMERIC, "
                           "spot NUMERIC, saving_kr NUMERIC, grid_kw NUMERIC, balance BOOLEAN NOT NULL DEFAULT false)"))
            c.execute(text("INSERT INTO battery_plan_slots (t_slot, action) VALUES (:t, 'hold')"), {"t": Q0})
            c.execute(text("CREATE TABLE ev_plan_slots (car_id TEXT, t_slot TIMESTAMP, kw DOUBLE PRECISION)"))
            c.execute(text("INSERT INTO ev_plan_slots VALUES ('a', :t, 4), ('b', :t, 7)"), {"t": Q0.replace(tzinfo=None)})
            c.execute(text("CREATE TABLE overrides (device TEXT PRIMARY KEY, mode TEXT)"))
            c.execute(text("INSERT INTO overrides VALUES (:d, '\"mpc\"')"), {"d": bat.STATUS_OVERRIDE})
        plan("charge", 3.0)
        assert bat.publish(eng, NOW) is True and bat.publish(eng, NOW) is False
        assert bat.publish(eng, NOW + timedelta(minutes=1)) is True      # dagens batteriplan har skrivit över tabellen
        with eng.connect() as c:
            assert [r[0] for r in c.execute(text("SELECT action FROM battery_plan_slots"))] == ["charge"] * 4     # bara kända priser
            assert bat.ev_kw(c, [Q0, Q0 + bat.Q]) == [11.0, 0.0]
            assert bat.status(c) == {"enabled": True, "why": "mpc"}
    finally:
        with base.begin() as c:
            c.execute(text("DROP SCHEMA mpc_bat_test CASCADE"))


def test_bara_ägaren_kan_slå_på_valet_i_webben(tmp_path, monkeypatch):
    testclient = pytest.importorskip("fastapi.testclient")
    import importlib.util
    monkeypatch.undo()                                 # de riktiga inställningarna, i en egen fil
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.chdir(ROOT / "webdashboard")
    spec = importlib.util.spec_from_file_location("webdash_mpc", ROOT / "webdashboard/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    who = {"s": ("viewer", "gäst")}
    monkeypatch.setattr(mod.AUTH, "session", lambda request: who["s"])
    monkeypatch.setattr(mod.AUTH, "guard", lambda *a, **k: None, raising=False)
    c = testclient.TestClient(mod.app)
    assert c.post("/api/lokal-mpc", json={"battery": True}).status_code == 403 and not bat.wanted()
    who["s"] = ("owner", "lars")
    for bad in ({}, {"battery": "true"}, {"battery": 1}, {"annat": True}):
        assert c.post("/api/lokal-mpc", json=bad).status_code == 400 and not bat.wanted()
    assert c.post("/api/lokal-mpc", json={"battery": True}).json() == {"ok": True, "enabled": True, "battery": True}
    assert bat.wanted()
    assert c.post("/api/lokal-mpc", json={"enabled": False}).json() == {"ok": True, "enabled": False, "battery": True}
