"""Vyerna som visar planen ska följa bortaläget: klockan, planen i text, dygnsgrafen och sensorn till Home Assistant."""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import away_plan
import away_return
import plan_brief
import plan_clock

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 23, 22, 32, tzinfo=TZ)
H0 = NOW.replace(minute=0)
MODES = {H0 + timedelta(hours=h): "CHEAP" if h < 10 else "EXPENSIVE" for h in range(25)}
PRICES = [(H0 + timedelta(minutes=15 * k), 0.5 if k < 40 else 2.0) for k in range(100)]


def st(until=None, heat_from=None):
    return {"until": until, "heat_from": heat_from, "lowered": True}


def clock(away):
    return plan_clock.build(NOW, PRICES, heat_modes=MODES, away=away)["slots"]


def test_klockan_utan_hemkomst_visar_borta_hela_dygnet():
    slots = clock(st())
    assert {s["heat"] for s in slots} == {"AWAY"}
    assert [s["price_mode"] for s in slots] == [s["heat"] for s in clock(None)]


def test_klockan_visar_uppvärmningen_och_sedan_elpriset():
    start, home = H0 + timedelta(hours=12), H0 + timedelta(hours=18, minutes=30)
    for s in clock(st(home, start)):
        t = datetime.fromisoformat(s["t"])
        assert s["heat"] == ("AWAY" if t < start else "CHEAP" if t < home else "EXPENSIVE"), t


def test_sensorn_till_home_assistant_behåller_prisläget():
    import ha_card_feed
    import widget_summary
    for rows in (ha_card_feed._slots, widget_summary._slots):
        assert rows({"slots": clock(st())}) == rows({"slots": clock(None)})
        assert {r[3] for r in rows({"slots": clock(st())})} == {"C", "E"}


def brief(away):
    strategy = lambda p, n: {"dynamic_limit": 1.0, "hysteresis": 0.1}
    return plan_brief.build_brief(NOW, PRICES, [], strategy, away=away)


def test_planen_i_text():
    b = brief(st())
    assert [i["mode"] for i in b["items"]] == ["AWAY"] and b["note"] == ""
    assert "frostskyddas" in b["headline"] and b["items"][0]["active"]
    start, home = H0 + timedelta(hours=12), H0 + timedelta(hours=18, minutes=30)
    b = brief(st(home, start))
    assert [(i["mode"], i["when"]) for i in b["items"]] == [
        ("AWAY", "till imorgon 10:00"), ("CHEAP", "imorgon 10:00–16:30"), ("EXPENSIVE", "imorgon 16:30–23:00")]
    assert b["note"] and "hemkomsten" in b["items"][1]["title"]
    assert [i["mode"] for i in brief(st(home, H0 - timedelta(hours=3)))["items"]] == ["CHEAP", "EXPENSIVE"]       # pågår redan
    assert [i["mode"] for i in brief(st(NOW + timedelta(days=9), NOW + timedelta(days=8)))["items"]] == ["AWAY"]
    assert brief(None)["items"] == plan_brief.heat_items(PRICES, NOW, lambda p, n: {"dynamic_limit": 1.0, "hysteresis": 0.1})


@pytest.fixture
def eng(monkeypatch):
    if not os.environ.get("POSTGRES_HOST"):
        pytest.skip("kräver databas")
    import shadow
    from sqlalchemy import create_engine, text
    monkeypatch.setattr(shadow, "active", lambda: False)
    url = "postgresql+psycopg://{}:{}@{}:{}/{}".format(
        os.environ.get("POSTGRES_USER", "postgres"), os.environ.get("POSTGRES_PASSWORD", "postgres"), os.environ["POSTGRES_HOST"],
        os.environ.get("POSTGRES_PORT", "5432"), os.environ.get("POSTGRES_DB", "postgres"))
    base = create_engine(url)
    with base.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS away_views_test CASCADE"))
        c.execute(text("CREATE SCHEMA away_views_test"))
    e = create_engine(url, connect_args={"options": "-csearch_path=away_views_test"})
    with e.begin() as c:
        c.execute(text("CREATE TABLE system_settings (id INTEGER PRIMARY KEY, cheap_hours_count INTEGER)"))
        c.execute(text("INSERT INTO system_settings VALUES (1, 8)"))
    yield e
    e.dispose()
    with base.begin() as c:
        c.execute(text("DROP SCHEMA away_views_test CASCADE"))


def test_läget_ur_databasen(eng, monkeypatch):
    import shadow
    from sqlalchemy import text
    home = NOW + timedelta(hours=30)

    def read():
        with eng.connect() as c:
            return away_plan.load(c, NOW)

    def put(device, mode):
        with eng.begin() as c:
            c.execute(text("INSERT INTO overrides VALUES (:d, :m) ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode"), {"d": device, "m": mode})
    assert read() is None                                      # äldre databas utan kolumnerna
    with eng.begin() as c:
        c.execute(text("ALTER TABLE system_settings ADD away_mode_enabled BOOLEAN DEFAULT FALSE, ADD away_return_date TIMESTAMPTZ"))
    assert read() is None
    with eng.begin() as c:
        c.execute(text("UPDATE system_settings SET away_mode_enabled = TRUE"))
    assert read()["until"] is None
    with eng.begin() as c:
        c.execute(text("UPDATE system_settings SET away_return_date = :t"), {"t": home})
        c.execute(text("CREATE TABLE overrides (device TEXT PRIMARY KEY, mode TEXT)"))
    put(away_return.START_AT, f"{away_return.key(home)}|{(NOW + timedelta(hours=9)).isoformat()}")
    assert read()["until"] == home and read()["heat_from"] == NOW + timedelta(hours=9)
    put(away_return.STARTED, away_return.key(home))
    assert read()["heat_from"] == NOW                          # uppvärmningen har börjat
    monkeypatch.setattr(shadow, "active", lambda: True)
    assert read() is None                                      # skuggläge: Borta sänker inte pumpen
    monkeypatch.setattr(shadow, "active", lambda: False)
    put("pump_smart_mode", "manual")
    assert read() is None


def test_klockan_planen_och_dygnsgrafen_mot_databasen(eng, monkeypatch):
    import house_config
    import plan_service
    import timeline
    from sqlalchemy import text
    monkeypatch.setattr(house_config, "load_house_config", lambda _: {"heat_pump": {"enabled": True, "driver": "nibe_local"}})
    monkeypatch.setattr(timeline, "_support_rate", lambda c, m: 0.0)
    now = datetime.now(TZ)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with eng.begin() as c:
        c.execute(text("ALTER TABLE system_settings ADD away_mode_enabled BOOLEAN DEFAULT TRUE, ADD away_return_date TIMESTAMPTZ"))
        c.execute(text("CREATE TABLE elpriser (time_start TIMESTAMPTZ, sek_per_kwh NUMERIC)"))
        c.execute(text("INSERT INTO elpriser VALUES (:t, :p)"), [{"t": day + timedelta(minutes=15 * k), "p": 0.3 + k % 24 / 10} for k in range(192)])
        cols = ("price pv_power_w compressor_running ev_power_kw ev_carport_power_kw battery_power_w battery_soc add_heat_1 add_heat_2 "
                "add_heat_pct hgw_running").split()
        c.execute(text("CREATE TABLE sensor_log (timestamp TIMESTAMPTZ, active_mode TEXT, spa_heater_running BOOLEAN, "
                       + ", ".join(f"{x} NUMERIC" for x in cols) + ")"))
        c.execute(text("INSERT INTO sensor_log (timestamp, active_mode) VALUES (now(), 'EXPENSIVE')"))
    with eng.connect() as c:
        slots = plan_clock.load(c, now)["slots"]
    with eng.connect() as c:
        items = plan_service.compute(c, now)["items"]
    with eng.connect() as c:
        graph = timeline.load(c, now, cars=[], has_spa=False)
    assert slots and {s["heat"] for s in slots} == {"AWAY"} and {"CHEAP", "EXPENSIVE"} <= {s["price_mode"] for s in slots}
    assert [i["mode"] for i in items if i["kind"] == "heat"] == ["AWAY"]
    lane = next(x for x in graph["lanes"] if x["key"] == "varmepump")
    ahead = {t for t, f in zip(lane["text"], graph["future"]) if f}
    assert ahead <= {"Borta: huset frostskyddas till 15 °C", "Ingen plan"} and len(ahead - {"Ingen plan"}) == 1
