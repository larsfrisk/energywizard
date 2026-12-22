"""Bortaläget i planerna: lägre förbrukning, svalare hus och uppvärmning till hemkomsten. Styr inget."""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import away_plan as away
import lokal_mpc as mpc

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 26, 14, 2, tzinfo=TZ)
Q0 = NOW.replace(minute=0)
N = 144
TIMES = [Q0 + timedelta(minutes=15 * i) for i in range(N)]
MODEL = {"ok": True, "g": [0.010, 0.012, 0.008], "b": 0.008, "k": 0.0, "s": 0.02, "d": 0.03, "curve": list(mpc.MEASURED_CURVE)}
HABIT = {"base_kw": 0.4, "kw_per_degree": 0.05, "usual_c": 21.0}
CFG = {"temp_cheap": 21.0}


def st(cfg=CFG, on=True, recovering=False, overrides=None, shadow=False, indoor=21.0):
    return away.status(NOW, cfg, on, recovering, overrides, shadow, indoor, 0.0)


def home(hours, start=None):
    until = NOW + timedelta(hours=hours)
    ov = {away.START_AT: f"{int(until.timestamp())}|{(NOW + timedelta(hours=start)).isoformat()}"} if start is not None else {}
    return {**CFG, "away_return_date": until}, ov


def pump(s, tout=0.0, model=MODEL):
    return away.pump_kw(s, TIMES, [tout] * N, [0.0] * N, [3.0] * 24, HABIT, model, 3.0)


def test_läget_följer_motorns_start_och_hemkomst():
    assert st(on=False) is None
    s = st()
    assert s["until"] is None and s["heat_from"] is None and s["lowered"]
    cfg, ov = home(30, 10)
    assert st(cfg, overrides=ov)["heat_from"] == NOW + timedelta(hours=10)
    assert st(cfg, overrides={away.START_AT: "1|" + NOW.isoformat()})["heat_from"] == NOW + timedelta(hours=6)     # start för en annan hemkomst
    cfg, ov = home(30, -5)
    assert st(cfg, overrides=ov, recovering=True)["heat_from"] == NOW - timedelta(hours=5)
    assert st({**CFG, "away_return_date": NOW - timedelta(hours=1)})["until"] is None
    assert not st(shadow=True)["lowered"] and not st(overrides={"pump_smart_mode": "manual"})["lowered"]


def test_pumpen_vilar_medan_huset_svalnar_och_håller_sedan_15_grader():
    assert max(pump(st())[:48]) == 0.0
    cold = pump(st(indoor=15.0), tout=-5.0)
    q = mpc.heat_kw(cold[-1], -5.0, MODEL["curve"])
    assert sum(MODEL["g"]) * q == pytest.approx(MODEL["b"] * 20 - MODEL["d"], rel=0.15)
    assert max(pump(st(indoor=15.0), tout=-5.0, model=None)) == pytest.approx(0.05 * 20)


def test_uppvärmningen_ligger_på_rätt_timmar():
    cfg, ov = home(30, 10)
    p = pump(st(cfg, overrides=ov, indoor=15.0), tout=5.0)
    assert max(p[:39]) < 1.0 and p[44] == pytest.approx(away.HEATUP_SHARE * 3.0)


def test_pumpen_som_inte_sänks_drar_som_vanligt():
    assert pump(st(shadow=True)) == pytest.approx([0.05 * 21] * N)


def test_eleffekten_är_cop_kurvan_baklänges():
    for p in (0.0, 0.5, 1.4, 2.7):
        assert away.electric_kw(mpc.heat_kw(p, -4.0), -4.0, mpc.MEASURED_CURVE, 3.0) == pytest.approx(p)
    assert away.electric_kw(99.0, 0.0, mpc.MEASURED_CURVE, 3.0) == pytest.approx(3.0)


def test_grundlasten_uppskattas_först_och_mäts_sedan():
    a = NOW - timedelta(days=20)
    hours = [(a + timedelta(hours=h), 21.0, 0.0, 1.0, 1.3 if h % 24 < 8 else 3.0) for h in range(480)]
    assert away.learn(hours, [])["base_kw"] == pytest.approx(0.3)
    left = NOW - timedelta(hours=40)
    hours = [(t, i, o, 0.0, 0.2) if t >= left else (t, i, o, k, v) for t, i, o, k, v in hours]
    h = away.learn(hours, [(left, None)])
    assert h["measured"] and h["base_kw"] == pytest.approx(0.2) and h["kw_per_degree"] == pytest.approx(1 / 21)
    assert not away.learn(hours, [(NOW - timedelta(hours=10), None)])["measured"]
    assert away.learn([], [])["base_kw"] is None


def test_efter_hemkomsten_gäller_vanlig_förbrukning():
    cfg, ov = home(10, 2)
    s = st(cfg, overrides=ov)
    load = away.until_home(s, TIMES, [0.4] * N, [2.0] * N)
    k = next(i for i, t in enumerate(TIMES) if t >= s["until"])
    assert set(load[:k]) == {0.4} and set(load[k:]) == {2.0}
    assert set(away.until_home(st(), TIMES, [0.4] * N, [2.0] * N)) == {0.4}


def _solve(s, t0, keep_end=False):
    h = {"model": MODEL, "t0": t0, "tout": [0.0] * N, "history": [0.0] * 24, "max_kw": 3.0, "tmax": 22.5, "tmin": 20.0, "target": 21.0, "keep_end": keep_end}
    if s:
        h.update(away.comfort(s, TIMES, 20.0, 21.0))
    return mpc.solve([2.0] * N, [1.0] * N, [0.4] * N, [0.0] * N, heat=h)


@pytest.mark.parametrize("keep_end", [False, True])
def test_skuggplanen_låter_huset_svalna_och_värmer_till_hemkomsten(keep_end):
    el = lambda rows: sum(r["heat_kw"] for r in rows) / 4
    empty = _solve(st(), 21.0, keep_end)
    assert el(empty) < 0.3 * el(_solve(None, 21.0))
    assert min(r["temp_c"] for r in empty) >= 14.9
    cfg, ov = home(30, 6)
    back = _solve(st(cfg, overrides=ov), 17.0, keep_end)
    k = next(i for i, t in enumerate(TIMES) if t >= cfg["away_return_date"])
    assert min(r["temp_c"] for r in back[k:]) >= 19.8
    cfg, ov = home(100, 70)
    assert el(_solve(st(cfg, overrides=ov), 21.0, keep_end)) == pytest.approx(el(empty), abs=0.5)      # hemkomst bortom planen


@pytest.fixture
def eng():
    if not os.environ.get("POSTGRES_HOST"):
        pytest.skip("kräver databas")
    from sqlalchemy import create_engine, text
    url = "postgresql+psycopg://{}:{}@{}:{}/{}".format(
        os.environ.get("POSTGRES_USER", "postgres"), os.environ.get("POSTGRES_PASSWORD", "postgres"), os.environ["POSTGRES_HOST"],
        os.environ.get("POSTGRES_PORT", "5432"), os.environ.get("POSTGRES_DB", "postgres"))
    base = create_engine(url)
    with base.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS away_plan_test CASCADE"))
        c.execute(text("CREATE SCHEMA away_plan_test"))
    yield create_engine(url, connect_args={"options": "-csearch_path=away_plan_test"})
    with base.begin() as c:
        c.execute(text("DROP SCHEMA away_plan_test CASCADE"))


def _track(eng, monkeypatch, *steps):
    for at, on in steps:
        monkeypatch.setattr(away, "_tracked", None)      # som efter en omstart
        away.track(eng, at, on)
        away.track(eng, at + timedelta(minutes=1), on)
    with eng.connect() as c:
        return away.periods(c)


def test_perioderna_överlever_omstart(eng, monkeypatch):
    with eng.connect() as c:
        assert away.periods(c) == [] and away.home_sql([]) == ""
    h = lambda n: NOW + timedelta(hours=n)
    found = _track(eng, monkeypatch, (h(0), False), (h(1), True), (h(2), True), (h(5), False), (h(6), False), (h(9), True))
    assert found == [(h(1), h(5)), (h(9), None)]
    assert away.overlaps(found, h(4), h(6)) and not away.overlaps(found, h(5), h(9)) and away.overlaps(found, h(20), h(21))
    assert away.days_away(found, h(12), 30) == pytest.approx(7 / 24)


def _house(eng, days, left):
    """Huset drar 2 kW till left, sedan 0,3 kW. Pumpen står för 1 kW av de 2."""
    from sqlalchemy import text
    now = datetime.now(TZ).replace(minute=2, second=0, microsecond=0)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE sensor_log (timestamp TIMESTAMPTZ PRIMARY KEY, indoor_temp NUMERIC, outdoor_temp NUMERIC, pump_duty TEXT, "
                       "compressor_power_w NUMERIC, compressor_power_kw NUMERIC, compressor_running SMALLINT, pv_power_w NUMERIC, net_power NUMERIC, "
                       "battery_power_w NUMERIC, battery_soc NUMERIC, ev_power_kw NUMERIC, ev_carport_power_kw NUMERIC, hotwater_valve SMALLINT, "
                       "extra_battery_w NUMERIC, extra_pv_w NUMERIC, wind_speed NUMERIC, electric_used_kwh_1h NUMERIC, heat_produced_kwh_1h NUMERIC, "
                       "house_consumption_w NUMERIC, solar_forecast_w NUMERIC, price NUMERIC)"))
        c.execute(text("CREATE TABLE elpriser (time_start TIMESTAMPTZ, sek_per_kwh NUMERIC)"))
        c.execute(text("CREATE TABLE weather_forecast (timestamp TIMESTAMPTZ, temp NUMERIC, wind_speed NUMERIC)"))
        c.execute(text("INSERT INTO weather_forecast VALUES (:t, 0, 3)"), [{"t": now + timedelta(hours=h)} for h in range(-3, 48)])
        c.execute(text("INSERT INTO elpriser VALUES (:t, :p)"), [{"t": now.replace(minute=0) + timedelta(hours=h), "p": 1.0 + h % 5 / 10} for h in range(-170, 30)])
        rows, t = [], now - timedelta(days=days)
        while t < now:
            gone = t >= now - left
            rows.append({"t": t, "p": 0 if gone else 1000, "r": int(not gone), "n": 300 if gone else 2000})
            t += timedelta(minutes=3)
        c.execute(text("INSERT INTO sensor_log (timestamp, indoor_temp, outdoor_temp, compressor_power_w, compressor_running, pv_power_w, net_power, "
                       "battery_power_w, battery_soc, ev_power_kw, ev_carport_power_kw, hotwater_valve, wind_speed) "
                       "VALUES (:t, 21, 0, :p, :r, 0, :n, 0, 50, 0, 0, 0, 3)"), rows)
    return now


def test_batteriplanen_och_inlärningen_mot_databasen(eng, monkeypatch):
    import battery_learning
    import battery_plan
    import ew_settings
    import lokal_mpc_run
    import plan_snapshot
    from sqlalchemy import text
    left = timedelta(days=12)
    now = _house(eng, 40, left)
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    monkeypatch.setattr(plan_snapshot, "capture", lambda *a, **k: "id")
    monkeypatch.setattr(away, "_habits", {"at": None})
    monkeypatch.setattr(lokal_mpc_run, "_learned", {"at": None})
    cfg = {"capacity_kwh": 34.0, "charge_kw": 4.0, "discharge_kw": 5.0, "efficiency": 0.86}
    mixed = battery_learning.learn_from_db(eng, cfg)["use"]["load_profile"]
    assert min(mixed.values()) < 1.9                     # utan minnet av bortatiden smittar den
    _track(eng, monkeypatch, (now - left, True))
    profile = battery_learning.learn_from_db(eng, cfg)["use"]["load_profile"]
    assert len(profile) == 168 and set(round(v, 2) for v in profile.values()) == {2.0}
    seen, real = {}, battery_plan.optimize
    monkeypatch.setattr(battery_plan, "optimize", lambda slots, **k: (seen.update(slots=slots), real(slots, **k))[1])
    settings = {**cfg, "discharge_floor_soc": 10, "normal_max_soc": 95, "reserve_soc": 10, "max_soc": 95, "load_profile": profile, "has_solar": False}
    make = lambda **k: battery_plan.plan_from_db(eng, now, 50.0, {**settings, **k}, {}, {"auto", "hold", "charge", "discharge"})
    make()
    use = seen["slots"][0]["load_kw"] / 2.0              # planeringsstilens påslag
    s = away.status(now, {**CFG, "away_return_date": now + timedelta(hours=12)}, True, False, {}, False, 15.0, 0.0)
    plan = make(away={**s, "heat_from": now + timedelta(hours=6)})
    load = [x["load_kw"] / use for x in seen["slots"]]
    assert load[0] == pytest.approx(0.3 + 15 / 21, abs=0.02) and load[30] > 1.5 and load[-1] == pytest.approx(2.0)
    assert plan["input_quality"]["load"]["source"] == "away"
    with eng.connect() as c:                             # plan mot utfall jämför den vanliga prognosen
        assert {round(float(r[0]), 2) for r in c.execute(text("SELECT load_kw FROM battery_plan_forecast"))} == {2.0}


def test_mpc_mot_databasen(eng, monkeypatch, capsys):
    import ew_settings
    import lokal_mpc_battery
    import lokal_mpc_run as run
    import timeline
    from sqlalchemy import text
    now = _house(eng, 20, timedelta(days=3))
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    monkeypatch.setattr(timeline, "_support_rate", lambda c, m: 0.0)
    monkeypatch.setattr(away, "_habits", {"at": None})
    monkeypatch.setattr(run, "_learned", {"at": None})
    monkeypatch.setattr(mpc, "fit_house", lambda *a: dict(MODEL, n=1, wind=False, error_c=0.4, window_h=8, r2=0.5))
    monkeypatch.setattr(lokal_mpc_battery, "_plan", None)
    _track(eng, monkeypatch, (now - timedelta(days=3), True))
    ctx = {"battery_cfg": {"capacity_kwh": 34.7, "efficiency": 0.86, "charge_kw": 4.1, "discharge_kw": 5.0, "cycle_cost": 0.3,
                           "discharge_floor_soc": 10, "normal_max_soc": 95, "allow_export": True},
           "soc_pct": 50.0, "indoor_c": 18.0, "outdoor_c": 0.0, "indoor_min": 19.0, "indoor_max": 22.5, "has_solar": False, "evs": []}
    s = away.status(now, CFG, True, False, {}, False, 18.0, 0.0)
    normal = run.run(eng, now, ctx)
    empty = run.run(eng, now, {**ctx, "away": s})
    el = lambda p: sum(r["heat_kw"] for r in p["rows"]) / 4
    assert el(empty) < 0.3 * el(normal) and empty["away"] and not normal["away"]
    load = lambda p: p["rows"][0]["grid_kw"] - p["rows"][0]["heat_kw"] - p["rows"][0]["battery_kw"]
    assert load(empty) == pytest.approx(0.3, abs=0.02) and load(normal) == pytest.approx(1.0, abs=0.02)
    assert run._learned["usual_temp"] == pytest.approx(21.0) and set(run._learned["load"].values()) == {1.0}
    with eng.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT away FROM lokal_mpc_kvart"))] == [True]
        run.log_days(c, now + timedelta(days=1), TZ, None)
    assert "1 med Borta på" in capsys.readouterr().out


def test_modulen_styr_inget():
    src = (ROOT / "smartbox" / "away_plan.py").read_text(encoding="utf-8")
    for word in ("import homeassistant", "drivers", "battery_commands", "set_override", "requests", "UPDATE system_settings"):
        assert word not in src, word
