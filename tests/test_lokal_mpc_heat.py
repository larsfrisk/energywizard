"""Lokal MPC via framledningen (lokal utgåva): planen med hög COP som mål, omräkningen till börvärde, lärandet och en omgång mot databasen."""
import math
import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import lokal_mpc as mpc
import lokal_mpc_heat as h

TZ = ZoneInfo("Europe/Stockholm")
CURVE = [5.08, 2.84, 2.56]
MODEL = {"g": [0.0087, 0.0216, 0.019], "b": 0.0081, "s": 0.0, "d": 0.042, "ok": True, "curve": CURVE}
EM = dict(h.EMITTER)
BUY = [2.2 if 6 <= (i // 4) % 24 < 22 else 1.2 for i in range(144)]
SELL = [b - 0.8 for b in BUY]


def heat(tout=0.0, **kw):
    return {"model": MODEL, "t0": 21.0, "tout": [tout] * 144, "history": [3.0] * 24, "max_kw": 2.4, "tmin": 20.0, "tmax": 22.2, "target": 21.0, **kw}


def _cop(rows, tout):
    return sum(mpc.heat_kw(r["heat_kw"], tout, CURVE) for r in rows) / sum(r["heat_kw"] for r in rows)


def test_planen_ger_högre_cop_än_den_billigaste_med_samma_innetemperatur():
    cheap = mpc.solve(BUY, SELL, [0.8] * 144, [0.0] * 144, heat=heat(-3.0, keep_end=True))
    rows, _ = h.make(BUY, SELL, [0.8] * 144, [0.0] * 144, heat(-3.0), True, EM, 0)
    assert _cop(rows, -3.0) > _cop(cheap, -3.0) + 0.2
    assert sum(r["heat_kw"] for r in rows) < sum(r["heat_kw"] for r in cheap)
    mean = lambda p: sum(r["temp_c"] for r in p) / len(p)
    assert mean(rows) == pytest.approx(mean(cheap), abs=0.1) and min(r["temp_c"] for r in rows) >= 19.95


def test_pumpen_är_av_eller_går_med_sin_lägsta_effekt_och_startar_sällan():
    rows, _ = h.make(BUY, SELL, [0.8] * 144, [0.0] * 144, heat(6.0), False, EM, 2)
    kw = [r["heat_kw"] for r in rows]
    assert all(v < 0.01 or v >= h.MIN_KW - 0.01 for v in kw)
    assert sum(1 for a, b in zip([0.0] + kw, kw) if a < 0.01 < b) <= 2


def test_effekt_blir_framledning_och_börvärde_som_uppmätt():
    """Uppmätt i huset dec 2026: 0,9 kW gav omkring 32 °C fram och 1,8 kW 40 °C. Utan värme ska pumpen vila."""
    q = mpc.heat_kw(0.9, 2.5, CURVE)
    fwd = h.supply_c(q, 27.2, EM)
    assert fwd == pytest.approx(32.2, abs=0.4)
    assert h.setpoint_c(fwd, 20.8, 2.5, EM) == pytest.approx(19.8, abs=0.2)
    assert h.supply_c(9.0, 34.0, EM) == h.MAX_SUPPLY_C
    assert h.supply_c(0.0, 27.0, EM) is None
    assert 17.0 <= h.setpoint_c(None, 20.8, 2.5, EM) <= 18.0
    assert h.setpoint_c(None, 14.0, 10.0, EM) == h.SETPOINT_C[0]


def test_en_start_begärs_i_tid():
    """Från vila tar gradminuterna 40-50 minuter, så börvärdet höjs tre kvartar innan planen vill ha värmen."""
    plan = [0.0] * 3 + [0.9] * 141

    def fake(*a, **kw):
        return [{"heat_kw": v, "temp_c": 21.0} for v in plan]
    real, mpc.solve = mpc.solve, fake
    try:
        assert h.make(BUY, SELL, None, None, heat(), False, EM, 0)[1]["kw"] == 0.9
        assert h.make(BUY, SELL, None, None, heat(), True, EM, 0)[1]["kw"] == 0.0
    finally:
        mpc.solve = real


def _logged(n=96 * 14, flow=1.1, gain=6.0, base=39.0, cold=0.8, calc=False, dm=True):
    """Ett hus där börvärdet styr pumpen enligt en känd kurva."""
    rnd, out, qs, sp = random.Random(5), {}, [0.0] * 25, 19.0
    for k in range(n):
        if k % 8 == 0:
            sp = rnd.choice([17.5, 18.5, 19.0, 19.5, 20.0])
        tout, room = 3 * math.sin(k / 160), 20.8 + 0.3 * math.sin(k / 70)
        want = base + gain * (sp - room) - cold * tout
        lag = 1.2 + 0.4 * qs[-12] + 0.3 * qs[-24]
        ret0 = room + lag
        q = max(0.0, (want - ret0) / (0.7 + 1 / flow))
        lo, hi = 0.0, 3.0
        for _ in range(30):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if mpc.heat_kw(m, tout, CURVE) < q else (lo, m)
        kw = lo if lo >= 0.2 else 0.0
        q = mpc.heat_kw(kw, tout, CURVE)
        qs.append(q)
        ret = ret0 + 0.7 * q
        fwd = ret + q / flow
        slope = fwd - want
        out[k] = {"t": k, "room": room, "tout": tout, "fwd": fwd, "ret": ret, "kw": kw, "hot": 0.0, "steady": 1.0 if kw else 0.0, "sp": sp,
                  "calc": want if calc else None, "dm_slope": slope if dm else None, "dm_span": abs(slope * 14) or 0.1 if dm else None, "fwd_span": 0.1}
    return out


@pytest.mark.parametrize("kind", [{"calc": True}, {"dm": True}])
def test_kretsen_lärs_ur_loggen(kind):
    by = _logged(**kind)
    assert h.fit_flow(by, CURVE)["flow"] == pytest.approx(1.1, abs=0.02)
    ret = h.fit_return(by, CURVE)["ret"]
    assert ret[1] == pytest.approx(0.7, abs=0.1) and sum(ret[1:]) == pytest.approx(1.4, abs=0.2)
    got = h.fit_setpoint(by)
    assert got["gain"] == pytest.approx(6.0, abs=0.4) and got["base"] == pytest.approx(39.0, abs=1.0) and got["set_error_c"] < 0.5


def test_varmvatten_och_för_lite_data_lär_ingenting():
    by = _logged(60)
    assert h.fit_flow({k: r for k, r in by.items() if k < 20}, CURVE) is None and h.fit_return({}, CURVE) is None and h.fit_setpoint(by) is None
    for r in by.values():
        r["hot"] = 1.0
    assert h.fit_flow(by, CURVE) is None and all(h.wanted_supply(by, k) is None for k in by)


def test_vikten_väljer_mellan_pris_och_cop():
    kr, el, cop = {}, {}, {}
    for alt, w in h.PRICE_WEIGHT.items():
        rows, _ = h.make(BUY, SELL, [0.8] * 144, [0.0] * 144, heat(-8.0), True, EM, 0, w)
        kr[alt] = sum(r["heat_kw"] * b for r, b in zip(rows, BUY)) / 4
        el[alt], cop[alt] = sum(r["heat_kw"] for r in rows) / 4, _cop(rows, -8.0)
    assert kr["kostnad"] <= kr["mellan"] + 0.2 and kr["mellan"] < kr["cop"]
    assert cop["cop"] >= cop["mellan"] - 0.01 and cop["mellan"] >= cop["kostnad"] - 0.01


def test_samma_värme_kvar_i_huset_i_kostnaden():
    """Ett alternativ som lämnar huset kallare får betala för värmen som fattas, även den som är på väg ut ur golvet."""
    assert h.on_the_way([0.0] * 23 + [4.0], MODEL) == pytest.approx(4.0 / 4 * (0.0216 + 0.019) / 0.0493)
    assert h.on_the_way([4.0] + [0.0] * 23, MODEL) == pytest.approx(4.0 / 4 * 0.019 / 0.0493)
    row = {"el_a": 1.0, "el_s": 0.5, "q_a": 5.0, "q_s": 2.5, "buy": 2.0, "room": 21.0, "dt_shadow": 0.0, "fwd_a": None, "fwd_check": None, "followed": True}
    s = h.summarize([{**row, "stored": -0.625 * (i + 1), "start_stored": 0.0} for i in range(4)], CURVE)
    assert s["cost_a"] == 2.0 and s["cost_s"] == 1.0 and s["even_s"] == pytest.approx(1.0 + 2.0 * 2.5 / 2.84, abs=0.01)


def _real(**kw):
    return {"kw": 1.8, "tout": 0.0, "room": 21.0, "hot": 0.0, "steady": 1.0, "fwd": 39.0, "ret": 31.5, "sp": 21.0, **kw}


def test_kallare_hus_räknas_inte_som_sparad_el():
    """Skuggan som bara stänger av sparar ingenting: huset blir kallare, och den värmen ska tillbaka."""
    rows, prev = [], None
    off = {"heat_kw": 0.0, "fwd_c": None, "setpoint_c": 17.0}
    for i in range(96):
        lag = [(0.0, mpc.heat_kw(1.8, 0.0, CURVE)) if i >= q else (5.0, 5.0) for q in h.LAGS_Q[1:]]
        prev = h.settle(prev, off, _real(), MODEL, EM, 1.5, lag)
        rows.append(prev)
    s = h.summarize(rows)
    assert s["el_a"] == pytest.approx(43.2) and s["el_s"] == 0 and s["cop_s"] is None and s["temp_s"] < s["temp_a"] - 1
    assert s["saved"] < 0.45 * s["el_a"]
    assert s["fwd_n"] == 96 and s["fwd_error_c"] < 1.0


def test_utan_plan_gör_skuggan_som_pumpen_och_varmvatten_stoppar_båda():
    r = h.settle(None, None, _real(), MODEL, EM, 1.5, [(3.0, 3.0), (3.0, 3.0)])
    assert r["dt_shadow"] == 0 and r["el_s"] == r["el_a"] and not r["followed"]
    r = h.settle(None, {"heat_kw": 0.9, "fwd_c": 32.0, "setpoint_c": 19.8}, _real(kw=0.0, hot=1.0, steady=1.0), MODEL, EM, 1.5, [(3.0, 3.0), (3.0, 3.0)])
    assert r["el_s"] == 0 and r["fwd_check"] is None


def test_förslaget_når_aldrig_pumpen():
    """Vakten: modulen får bara läsa och skriva i sina egna tabeller, och ingen annan än skuggkörningen känner till den."""
    src = (ROOT / "smartbox/lokal_mpc_heat.py").read_text(encoding="utf-8")
    for word in ("homeassistant", "drivers", "set_room_temp", "pump_target", "overrides", "ew_settings", "requests", "INSERT INTO battery", "INSERT INTO ev_plan", "heat_pump"):
        assert word not in src, word
    for app in ("smartbox", "webdashboard", "ewapp"):
        for f in (ROOT / app).rglob("*.py"):
            if f.name not in ("lokal_mpc_heat.py", "lokal_mpc_run.py"):
                body = f.read_text(encoding="utf-8")
                assert "lokal_mpc_heat" not in body and "lokal_mpc_varme" not in body, f


@pytest.mark.skipif(not os.environ.get("POSTGRES_HOST"), reason="kräver databas")
def test_omgångar_mot_databasen(monkeypatch, capsys):
    from sqlalchemy import create_engine, text
    url = "postgresql+psycopg://{}:{}@{}:{}/{}".format(
        os.environ.get("POSTGRES_USER", "postgres"), os.environ.get("POSTGRES_PASSWORD", "postgres"), os.environ["POSTGRES_HOST"],
        os.environ.get("POSTGRES_PORT", "5432"), os.environ.get("POSTGRES_DB", "postgres"))
    base = create_engine(url)
    with base.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS lokal_mpc_heat_test CASCADE"))
        c.execute(text("CREATE SCHEMA lokal_mpc_heat_test"))
    eng = create_engine(url, connect_args={"options": "-csearch_path=lokal_mpc_heat_test"})
    monkeypatch.setitem(h._learned, "at", None)
    q0 = datetime(2026, 12, 22, 23, 45, tzinfo=TZ)
    try:
        with eng.begin() as c:
            c.execute(text("CREATE TABLE lokal_mpc_plan (id INTEGER PRIMARY KEY, made_at TIMESTAMPTZ, plan TEXT)"))
            c.execute(text("CREATE TABLE sensor_log (timestamp TIMESTAMPTZ PRIMARY KEY, indoor_temp NUMERIC, outdoor_temp NUMERIC, forward_temp NUMERIC, "
                           "return_temp NUMERIC, compressor_power_w NUMERIC, compressor_running SMALLINT, room_temp_setpoint NUMERIC, target_room_temp NUMERIC, "
                           "calc_forward_temp NUMERIC, degree_minutes NUMERIC, pump_duty TEXT, hotwater_valve SMALLINT, compressor_power_kw NUMERIC)"))
            n, rows, dm = 96 * 14, [], 0.0
            for k, r in _logged(n + 8).items():
                for m in (1, 5, 9, 13):
                    dm += r["dm_slope"] * 4
                    rows.append({"t": q0 + h.Q * (k - n) + timedelta(minutes=m), "i": r["room"], "o": r["tout"], "f": r["fwd"], "r": r["ret"],
                                 "p": r["kw"] * 1000, "on": int(r["steady"]), "sp": r["sp"], "dm": dm})
            c.execute(text("INSERT INTO sensor_log VALUES (:t, :i, :o, :f, :r, :p, :on, NULL, :sp, NULL, :dm, NULL, 0, NULL)"), rows)
        with eng.connect() as c:
            assert h.payload(c, q0, TZ) is None        # webben före motorns första omgång
        for i in range(4):
            t = q0 + h.Q * i
            curve = [(t + h.Q * j, b, s) for j, (b, s) in enumerate(zip(BUY, SELL))]
            plans = h.run(eng, t + timedelta(minutes=2), TZ, curve, [0.8] * 144, [0.0] * 144, heat(), (3 + i) % 4)
        plan = plans["mellan"]
        assert set(plans) == {"mellan", "kostnad", "cop"}
        assert plan["emitter"]["flow"] == pytest.approx(1.1, abs=0.03) and plan["emitter"]["gain"] == pytest.approx(6.0, abs=0.6)
        assert h.SETPOINT_C[0] <= plan["now"]["setpoint_c"] <= h.SETPOINT_C[1]
        with eng.connect() as c:
            d = h.payload(c, t, TZ)
            assert [r[0] for r in c.execute(text("SELECT followed FROM lokal_mpc_varme ORDER BY t"))] == [False, True, True, True]
            assert d["total"]["quarters"] == 4 and [x["day"] for x in d["days"]] == ["2026-12-23", "2026-12-22"] and not d["old"]
            assert h.payload(c, t + timedelta(hours=2), TZ)["old"]
            a = d["alternatives"]
            assert a["quarters"] == 4 and a["ew"]["el"] == d["total"]["el_a"] and a["mellan"]["el"] == d["total"]["el_s"]
            c.execute(text("DELETE FROM lokal_mpc_varme_cop WHERE t = (SELECT min(t) FROM lokal_mpc_varme_cop)"))
            assert h.compare_alternatives(c, t)["quarters"] == 3      # bara kvartar som alla har
            c.rollback()
        said = capsys.readouterr().out
        assert said.count("styr inget") == 4 and "framledning, 2026-12-22 (pumpen / förslaget): COP" in said and "hög COP" in said
        again = h.run(eng, t + timedelta(minutes=3), TZ, curve, [0.8] * 144, [0.0] * 144, heat(), 2)      # omstart i samma kvart
        assert again["mellan"]["now"] == plan["now"]
    finally:
        with base.begin() as c:
            c.execute(text("DROP SCHEMA lokal_mpc_heat_test CASCADE"))
