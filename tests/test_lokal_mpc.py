"""Den gemensamma planeraren (lokal utgåva): matematiken, skuggräkningen och en hel omgång mot databasen."""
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
import lokal_mpc_battery
import lokal_mpc_run as run

TZ = ZoneInfo("Europe/Stockholm")
MODEL = {"g": [0.0087, 0.0216, 0.019], "b": 0.0081, "s": 0.0, "d": 0.042, "ok": True, "curve": list(mpc.MEASURED_CURVE)}
BAT = {"soc_kwh": 10.0, "min_kwh": 3.0, "max_kwh": 30.0, "charge_kw": 4.0, "discharge_kw": 5.0, "eff_c": 0.93, "eff_d": 0.93,
       "wear": 0.3, "allow_export": True}


def flat(n, v):
    return [v] * n


def heat(n, **kw):
    return {"model": MODEL, "t0": 21.0, "tout": flat(n, 0.0), "history": flat(24, 2.9), "max_kw": 2.4, "tmin": 20.0, "tmax": 22.0,
            "target": 21.0, **kw}


def test_husmodellen_hittar_husets_tröghet():
    rnd, t, v, rows = random.Random(1), 21.0, [0.0] * 6, []
    for h in range(900):
        p = rnd.choice([0, 0, 0.6, 1.2, 2.0])
        out = 3 * math.sin(h / 40) - 1
        rows.append((h, t, out, p, 0.0))
        v = [mpc.heat_kw(p, out)] + v[:6]
        t = mpc.step_temp(MODEL, t, out, [v[0], v[3], v[6]] if len(v) > 6 else [v[0], 0, 0], dt=1.0)
    m = mpc.fit_house(rows)
    assert m["ok"] and m["r2"] > 0.9
    assert m["b"] == pytest.approx(MODEL["b"], rel=0.25) and sum(m["g"]) == pytest.approx(sum(MODEL["g"]), rel=0.15)


def test_husmodellen_säger_nej_utan_samband():
    rnd = random.Random(2)
    rows = [(h, 21 + rnd.random(), rnd.random(), rnd.random(), 0) for h in range(900)]
    assert mpc.fit_house(rows)["ok"] is False
    assert mpc.fit_house(rows[:100])["ok"] is False


def _windy_house(k, hours=900):
    rnd, t, v, rows = random.Random(5), 21.0, [0.0] * 7, []
    true = {**MODEL, "k": k}
    for h in range(hours):
        p, out = rnd.choice([0, 0.6, 1.2, 1.2, 2.0]), 3 * math.sin(h / 40) - 3
        wind = max(0.0, 4 + 4 * math.sin(h / 17) + rnd.uniform(-1, 1))
        rows.append((h, t + rnd.uniform(-0.05, 0.05), out, p, 0.0, wind))
        v = [mpc.heat_kw(p, out)] + v[:6]
        t = mpc.step_temp(true, t, out, [v[0], v[3], v[6]], dt=1.0, wind=wind)
    return rows


def test_vinden_räknas_bara_med_när_den_hjälper():
    m = mpc.fit_house(_windy_house(0.0012))
    assert m["wind"] and m["k"] == pytest.approx(0.0012, rel=0.35)
    calm = mpc.fit_house(_windy_house(0.0))
    assert not calm["wind"] and calm["k"] == 0.0 and calm["wind_seen"]
    assert mpc.fit_house([r[:5] for r in _windy_house(0.0012)])["wind_seen"] is False      # utan vinddata: som förut


def test_blåst_ger_mer_värme_i_planen():
    n = 144
    windy = {**MODEL, "k": 0.0012}
    plan = lambda w: sum(r["heat_kw"] for r in mpc.solve(flat(n, 2.0), flat(n, 1.0), flat(n, 0.5), flat(n, 0.0), heat=heat(n, model=windy, wind=flat(n, w))))
    assert plan(8.0) > plan(0.0) * 1.2


def test_värmen_flyttas_till_billiga_timmar_utan_att_huset_blir_kallt():
    n = 144
    buy = [1.5 if (i // 4) % 24 < 8 else 3.5 for i in range(n)]
    p = mpc.solve(buy, flat(n, 1.0), flat(n, 0.5), flat(n, 0.0), heat=heat(n))
    cheap = sum(r["heat_kw"] for r, b in zip(p, buy) if b < 2) / sum(r["heat_kw"] for r in p)
    assert cheap > 0.55                                        # en tredjedel av tiden är billig
    assert min(r["temp_c"] for r in p) >= 19.95 and max(r["temp_c"] for r in p) <= 22.05
    assert sum(r["temp_c"] for r in p) / n >= 20.95


def test_pumpen_ger_mindre_värme_per_kwh_när_den_går_hårt_och_när_det_är_kallt():
    cop = lambda p, t=0.0: mpc.heat_kw(p, t) / p
    assert cop(0.5) > cop(1.3) > cop(2.0) > cop(3.0)
    assert cop(0.5) == pytest.approx(4.9) and cop(3.0) == pytest.approx(3.3, abs=0.1)      # uppmätt 3,3 vid 2,8 kW
    assert cop(1.0, -15) < cop(1.0, 5)


def test_värmen_körs_lugnt_när_prisskillnaden_är_mindre_än_cop_förlusten():
    n = 144
    buy = [2.4 if (i // 4) % 24 < 6 else 3.0 for i in range(n)]
    p = mpc.solve(buy, flat(n, 1.0), flat(n, 0.5), flat(n, 0.0), heat=heat(n))
    assert max(r["heat_kw"] for r in p) < 1.81                 # tredje steget ger under hälften så mycket värme per krona
    assert all(3.0 < r["cop"] < 5.5 for r in p if r["cop"])


def test_cop_kurvan_lärs_ur_energiloggen_och_faller_annars_tillbaka():
    rnd = random.Random(4)
    true = (5.2, 3.2, 2.5)
    rows = []
    for _ in range(200):
        e, t = rnd.uniform(0.4, 3.2), rnd.uniform(-10, 8)
        rows.append((e, mpc.heat_kw(e, t, true) * rnd.uniform(0.95, 1.05), t))
    c = mpc.fit_curve(rows)
    assert c["curve"] == pytest.approx(true, rel=0.12) and c["error_pct"] < 6
    assert mpc.fit_curve(rows[:40]) is None
    assert mpc.fit_curve([r for r in rows if r[0] < 1.5]) is None      # utan hård drift syns inte kurvans slut


def test_en_kommande_köldknäpp_ger_mer_värme_i_förväg():
    n = 144
    cold = [0.0] * 60 + [-20.0] * 84
    mild = mpc.solve(flat(n, 2.0), flat(n, 1.0), flat(n, 0.5), flat(n, 0.0), heat=heat(n))
    ready = mpc.solve(flat(n, 2.0), flat(n, 1.0), flat(n, 0.5), flat(n, 0.0), heat=heat(n, tout=cold))
    before = lambda p: sum(r["heat_kw"] for r in p[:60])
    assert before(ready) > before(mild) + 2


def test_batteriet_laddas_billigt_och_används_dyrt_inom_gränserna():
    n = 96
    buy = [1.0 if i < 24 else 4.0 for i in range(n)]
    p = mpc.solve(buy, flat(n, 0.5), flat(n, 1.5), flat(n, 0.0), battery=dict(BAT))
    assert sum(r["battery_kw"] for r in p[:24]) > 5 and min(r["battery_kw"] for r in p[30:]) < -1
    assert all(2.99 <= r["soc_kwh"] <= 30.01 for r in p)
    for r in p:
        assert r["grid_kw"] == pytest.approx(1.5 + r["battery_kw"], abs=0.01)


def test_utan_exportlov_säljer_batteriet_aldrig():
    n = 96
    buy = flat(n, 4.0)
    p = mpc.solve(buy, flat(n, 3.9), flat(n, 0.5), flat(n, 0.0), battery={**BAT, "soc_kwh": 30.0, "allow_export": False})
    assert min(r["grid_kw"] for r in p) > -0.01


def test_säljpris_över_köppris_ger_ändå_en_plan():
    p = mpc.solve(flat(48, 1.0), flat(48, 3.0), flat(48, 0.5), flat(48, 0.0), battery=dict(BAT))
    assert all(abs(r["grid_kw"]) < 10 for r in p)


def test_bilen_blir_klar_i_tid_på_billigaste_kvartarna_och_säkringen_håller():
    n = 96
    buy = [3.0 if i < 20 or i >= 60 else 1.5 for i in range(n)]
    car = {"id": "tesla", "kwh": 30.0, "deadline": 60, "min_kw": 4.14, "max_kw": 11.0}
    p = mpc.solve(buy, flat(n, 1.0), flat(n, 1.0), flat(n, 0.0), evs=[car], battery=dict(BAT), grid_limit_kw=10.0)
    kw = [r["ev_kw"]["tesla"] for r in p]
    assert sum(kw) * 0.25 == pytest.approx(30.0, abs=0.1) and sum(kw[:20]) + sum(kw[60:]) == pytest.approx(0, abs=0.01)
    assert all(k < 0.01 or k >= 4.13 for k in kw)
    assert max(r["grid_kw"] for r in p) <= 10.01


def _real(**kw):
    return {"net": 1.0, "bat": 0.0, "heat": 0.5, "ev": 0.0, "tin": 21.0, "tout": 0.0, "soc": 50.0, **kw}


def _bat():
    return {**BAT, "cap_kwh": 34.0}


def test_skuggan_utan_plan_kostar_som_huset():
    r = run.settle([], None, _real(), _bat(), MODEL, 3.0, 1.0, 2.5)
    assert r["cost_a"] == r["cost_s"] and r["value_diff"] == 0 and r["soc_s"] == r["soc_a"] == 17.0


def test_skuggan_får_betala_för_kallare_hus_och_oladdad_bil():
    prev = [run.settle([], None, _real(), _bat(), MODEL, 3.0, 1.0, 2.5)]
    plan = {"heat_kw": 0.0, "ev_kw": {}, "battery_kw": 0.0, "intent": "hold"}
    r = run.settle(prev, plan, _real(heat=1.0, ev=4.0, net=6.0), _bat(), MODEL, 3.0, 1.0, 2.5)
    assert r["net_s"] == pytest.approx(1.0) and r["ev_debt"] == pytest.approx(1.0) and r["dt_shadow"] < 0
    rows = [{**prev[0], "start_diff": 0.0}, r]
    s = run.summarize(rows)
    assert s["cost_a"] - s["cost_s"] == pytest.approx(5 * 0.25 * 3.0)
    assert s["saving"] < s["cost_a"] - s["cost_s"] - 2.4       # laddningen som saknas dras av


def test_skuggans_batteri_följer_verklig_last_inte_prognosen():
    prev = [run.settle([], None, _real(), _bat(), MODEL, 3.0, 1.0, 2.5)]
    plan = {"heat_kw": 0.5, "ev_kw": {}, "battery_kw": -0.6, "intent": "auto"}
    r = run.settle(prev, plan, _real(net=2.0), _bat(), MODEL, 3.0, 1.0, 2.5)
    assert r["bat_s"] == pytest.approx(-2.0) and r["net_s"] == pytest.approx(0.0)
    assert r["soc_s"] == pytest.approx(17.0 - 0.5 / 0.93)


def test_ett_avbrott_ger_ingen_påhittad_besparing(monkeypatch):
    """Skuggan drar på batteriet i stället för nätet. Kostnaden är lägre men batteriet är tommare, så besparingen är noll.
    Efter ett avbrott börjar den om från husets verkliga läge: det urladdade får inte bli gratis."""
    bat = {**_bat(), "eff_c": 1.0, "eff_d": 1.0, "wear": 0.0}
    plan = {"heat_kw": 0.0, "ev_kw": {}, "battery_kw": -2.0, "intent": "auto"}
    start = datetime(2026, 12, 22, 6, 0, tzinfo=TZ)

    def period(gap):
        rows, done, t = [], [], start
        for i in range(12):
            if gap and i == 8:
                done, t = [], t + timedelta(hours=2)
            r = {"t": t, **run.settle(done, plan if done else None, _real(net=2.0, heat=0.0), bat, None, 2.0, 1.0, 2.0)}
            done.append(r)
            rows.append(r)
            t += timedelta(minutes=15)
        monkeypatch.setattr(run, "_history", lambda *a: [dict(r) for r in rows])
        return run.compare(None, start + timedelta(hours=8), TZ)[1]
    whole, broken = period(False), period(True)
    assert whole["cost_a"] - whole["cost_s"] > 5 and whole["saving"] == pytest.approx(0.0, abs=0.01)
    assert broken["restarts"] == 1 and broken["saving"] == pytest.approx(0.0, abs=0.01)


def test_planeraren_når_bara_batteriet_och_bara_via_bron():
    """Vakten: planeraren skickar inga kommandon. Sedan 2026.12.13 får den lämna en batteriplan till lokal_mpc_battery.py, som är av
    från början och bara räcker en åtgärd till main.py. Vad som händer med den prövas i test_lokal_mpc_battery.py."""
    for f in ("lokal_mpc.py", "lokal_mpc_run.py", "lokal_mpc_battery.py"):
        src = (ROOT / "smartbox" / f).read_text(encoding="utf-8")
        words = ["import homeassistant", "drivers", "battery_commands", "set_override", "INSERT INTO ev_plan", "INSERT INTO overrides", "requests"]
        if f != "lokal_mpc_battery.py":
            words.append("INSERT INTO battery_plan")       # bron får visa planen i tidslinjen, planeraren inte
        for word in words:
            assert word not in src, (f, word)


@pytest.mark.skipif(not os.environ.get("POSTGRES_HOST"), reason="kräver databas")
def test_en_hel_omgång_mot_databasen(monkeypatch, capsys):
    import ew_settings
    import timeline
    import weather
    from sqlalchemy import create_engine, text
    url = "postgresql+psycopg://{}:{}@{}:{}/{}".format(
        os.environ.get("POSTGRES_USER", "postgres"), os.environ.get("POSTGRES_PASSWORD", "postgres"), os.environ["POSTGRES_HOST"],
        os.environ.get("POSTGRES_PORT", "5432"), os.environ.get("POSTGRES_DB", "postgres"))
    base = create_engine(url)
    with base.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS lokal_mpc_test CASCADE"))
        c.execute(text("CREATE SCHEMA lokal_mpc_test"))
    eng = create_engine(url, connect_args={"options": "-csearch_path=lokal_mpc_test"})
    now = datetime(2026, 12, 22, 14, 2, tzinfo=TZ)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE sensor_log (timestamp TIMESTAMPTZ PRIMARY KEY, indoor_temp NUMERIC, outdoor_temp NUMERIC, pump_duty TEXT, "
                       "compressor_power_w NUMERIC, compressor_power_kw NUMERIC, compressor_running SMALLINT, pv_power_w NUMERIC, net_power NUMERIC, "
                       "battery_power_w NUMERIC, battery_soc NUMERIC, ev_power_kw NUMERIC, ev_carport_power_kw NUMERIC, "
                       "hotwater_valve SMALLINT, electric_used_kwh_1h NUMERIC, heat_produced_kwh_1h NUMERIC, extra_battery_w NUMERIC, extra_pv_w NUMERIC, wind_speed NUMERIC)"))
        c.execute(text("CREATE TABLE elpriser (time_start TIMESTAMPTZ, sek_per_kwh NUMERIC)"))
        c.execute(text("CREATE TABLE weather_forecast (timestamp TIMESTAMPTZ, temp NUMERIC, wind_speed NUMERIC)"))
        rnd, t, v, rows = random.Random(3), 21.0, [0.0] * 25, []
        a = now - timedelta(days=30)
        for q in range(30 * 96):
            if q % 8 == 0:
                p = rnd.choice([0, 0, 0.6, 1.2, 2.2])
            out = 3 * math.sin(q / 160) - 1
            v = [mpc.heat_kw(p, out)] + v[:24]
            t = mpc.step_temp(MODEL, t, out, [v[0], v[12], v[24]])
            for m in (1, 4, 7, 9, 11, 13):
                rows.append({"t": run.quarter(a) + timedelta(minutes=15 * q + m), "i": t, "o": out, "p": p * 1000, "n": 800 + p * 1000, "r": int(p > 0),
                             "u": p, "q": mpc.heat_kw(p, out)})
        c.execute(text("INSERT INTO sensor_log VALUES (:t, :i, :o, NULL, :p, NULL, :r, 0, :n, 0, 50, 0, 0, 0, :u, :q)"), rows)
        c.execute(text("INSERT INTO elpriser VALUES (:t, :p)"), [{"t": now.replace(hour=0, minute=0) + timedelta(hours=h - 24),
                                                                  "p": 1.0 + (0.8 if 6 <= h % 24 < 22 else 0)} for h in range(72)])
        c.execute(text("INSERT INTO weather_forecast VALUES (:t, :o, 4)"), [{"t": now.replace(minute=0) + timedelta(hours=h), "o": -3.0} for h in range(-3, 48)])
    monkeypatch.setattr(timeline, "_support_rate", lambda c, m: 0.2)
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    monkeypatch.setitem(run._learned, "at", None)
    ctx = {"battery_cfg": {"capacity_kwh": 34.7, "efficiency": 0.86, "charge_kw": 4.1, "discharge_kw": 5.0, "cycle_cost": 0.3,
                           "discharge_floor_soc": 10, "normal_max_soc": 95, "allow_export": True},
           "soc_pct": 50.0, "indoor_c": 21.0, "outdoor_c": 0.0, "indoor_min": 19.0, "indoor_max": 22.5, "has_solar": False,
           "evs": [{"id": "tesla", "kwh": 12.0, "deadline": now + timedelta(hours=16), "min_kw": 4.1, "max_kw": 11.0}], "grid_limit_kw": 13.0}
    try:
        plan = run.run(eng, now, ctx)
        real = lokal_mpc_battery._plan
        assert real["made_at"] == now and len(real["rows"]) == run.HORIZON
        assert abs(real["rows"][0]["soc_pct"] - 50.0) < 4      # från husets verkliga nivå
        with eng.connect() as c:
            assert lokal_mpc_battery.ev_kw(c, [now]) == [0.0]  # inga bilar har planerats: tabellen finns inte
        assert plan["model"]["curve_n"] and plan["model"]["curve"] == pytest.approx(mpc.MEASURED_CURVE, rel=0.1)
        assert plan["has_heat"] and plan["has_battery"] and len(plan["rows"]) == run.HORIZON
        assert plan["rows"][0]["known"] and not plan["rows"][-1]["known"]
        assert sum(r["ev_kw"]["tesla"] for r in plan["rows"][:64]) / 4 == pytest.approx(12.0, abs=0.1)
        later = now + timedelta(minutes=15)
        with eng.begin() as c:
            c.execute(text("INSERT INTO sensor_log VALUES (:t, 21, 0, NULL, 1000, NULL, 1, 0, 1800, 0, 50, 0, 0, 0, 1, 4.6)"),
                      [{"t": run.quarter(now) + timedelta(minutes=m)} for m in range(3, 15)])
        lokal_mpc_battery.mark(now)
        run.run(eng, later, {**ctx, "soc_pct": 80.0})
        assert lokal_mpc_battery._plan["rows"][0]["soc_pct"] > 76      # skuggans batteri är kvar runt 50 %
        with eng.connect() as c:
            d = run.payload(c, later)
            assert [r[0] for r in c.execute(text("SELECT followed FROM lokal_mpc_kvart ORDER BY t"))] == [False, True]
        assert d["plan"]["rows"][0]["t"].startswith("2026-12-22T14:15") and d["days"][0]["quarters"] == 2
        assert d["total"]["heat_s"] >= 0
        assert d["battery"] == {"enabled": False, "why": None, "steered": 1}
        assert d["plan"]["rows"][0]["soc_pct"] < 60
        with eng.connect() as c:
            n, bias, error = run.model_check(c, run._learned["model"], now - timedelta(days=2), now)
            assert n > 20 and abs(bias) < 0.3 and error < 0.4       # huset i testet följer modellen
            capsys.readouterr()
            run.log_days(c, now + timedelta(days=1), TZ, run._learned["model"])
        said = capsys.readouterr().out
        assert "Lokal MPC, 2026-12-22: EW" in said and "totalt 1 dygn" in said
    finally:
        run._learned["at"] = None
        lokal_mpc_battery._plan = None
        lokal_mpc_battery._steered.clear()
        with base.begin() as c:
            c.execute(text("DROP SCHEMA lokal_mpc_test CASCADE"))
