"""#782 gemensam effektbudget: spa/varmvatten reserveras före elbilen.

Acceptanskriterium: samtidig EV + spabad + varmvatten sprids över billiga kvartar
inom effektbudgeten i stället för att krocka i samma timme. Simuleringstestet kör
den riktiga calculate_ev_charge_plan (stubbad databas/prognos som i
test_ev_plan_heating.py) med och utan flexprognos och jämför timtopparna.
"""
import contextlib
import importlib
import os
import sys
import types
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

SMARTBOX = os.path.join(os.path.dirname(__file__), "..", "smartbox")
sys.path.insert(0, SMARTBOX)

import flex_load_forecast as flex  # noqa: E402
import planned_load  # noqa: E402
import timeline  # noqa: E402

SWE = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 11, 8, 18, 0, tzinfo=SWE)          # söndag kväll


# --- Prognosmodulen -----------------------------------------------------------

def test_merge_prioriterar_varmvatten_och_spa_fore_ev():
    t = datetime(2026, 11, 9, 1, 0)
    forecast = flex.merge(
        flex.quarter_entries("spa", [t, t + timedelta(minutes=15)], 3.0),
        flex.window_entries("hot_water", t, t + timedelta(hours=1), 4.0),
        flex.quarter_entries("ev", [t], 11.0),
    )
    assert forecast[0]["reserved_kw"] == 7.0
    assert forecast[0]["flex_kw"] == 18.0
    assert flex.reserved_by_quarter(forecast)[t] == 7.0
    assert flex.PRIORITY["hot_water"] < flex.PRIORITY["spa"] < flex.PRIORITY["ev"]


def test_window_entries_bevarar_energin_i_delkvartar():
    start = datetime(2026, 11, 9, 1, 7, 30)
    entries = flex.window_entries("hot_water", start, start + timedelta(minutes=45), 4.0)
    assert abs(sum(e["kw"] for e in entries) / 4.0 - 3.0) < 1e-9   # 4 kW i 45 min = 3 kWh


def test_apply_to_battery_slots_utan_dubbelrakning_av_varmvatten():
    t = datetime(2026, 11, 9, 1, 0, tzinfo=SWE)
    forecast = flex.merge(flex.quarter_entries("spa", [t.replace(tzinfo=None)], 3.0),
                          flex.quarter_entries("hot_water", [t.replace(tzinfo=None)], 4.0))
    slots = [{"t": t, "load_kw": 1.0, "ev_kw": 0.0}]
    assert flex.apply_to_battery_slots(slots, forecast)[0]["load_kw"] == 8.0
    # När hot_water_reservations redan lagt boosten ska bara spa läggas till.
    only_spa = flex.apply_to_battery_slots(slots, forecast, include_hot_water=False)
    assert only_spa[0]["load_kw"] == 4.0 and only_spa[0]["spa_kw"] == 3.0
    with pytest.raises(ValueError):
        flex.apply_to_battery_slots(only_spa, forecast)


def test_planned_load_tar_med_spa_och_varmvatten():
    rows = [("tesla", datetime(2026, 11, 9, 1, 0), 7.0)]
    flex_rows = [("spa", datetime(2026, 11, 9, 1, 0), 3.0),
                 ("hot_water", datetime(2026, 11, 9, 1, 0), 4.0)]
    kw, attrs = planned_load.build_forecast(rows, datetime(2026, 11, 9, 0, 50, tzinfo=SWE), flex_rows)
    assert attrs["slottar"][0]["kw"] == 14.0
    assert attrs["slottar"][0]["laster"] == {"ev": 7.0, "hot_water": 4.0, "spa": 3.0}
    assert attrs["totalt_kwh"] == 3.5


def test_timeline_visar_planerat_spa_och_varmvatten():
    hour = datetime(2026, 11, 9, 1, 0, tzinfo=SWE)
    result = timeline.build(
        datetime(2026, 11, 8, 18, 0, tzinfo=SWE), {}, {hour: 0.1}, {}, {}, {},
        flex_plan={hour: {"spa_share": 1.0, "spa_kwh": 3.0,
                          "hot_water_share": 0.5, "hot_water_kwh": 2.0}})
    lanes = {lane["key"]: lane for lane in result["lanes"]}
    i = result["hours"].index(hour.isoformat())
    assert lanes["spabad"]["values"][i] == 1.0
    assert "värmer 60 min" in lanes["spabad"]["text"][i]
    assert lanes["varmvatten"]["values"][i] == 0.5


def test_hot_water_planned_window_utan_reservations_optin():
    import hot_water_reservations as reservations
    house = {"heat_pump": {"hot_water_control": {
        "enabled": True, "comfort_policy": {"electrical_power_kw": 4.0}}}}
    cycle = {"phase": "planned", "start": 1000.0, "end": 4600.0, "deadline": 5000.0}
    runtime = types.SimpleNamespace(controller=types.SimpleNamespace(state=cycle))
    assert reservations.planned_window(runtime, house, 500.0) == {
        "start": 1000.0, "end": 4600.0, "power_kw": 4.0}
    # window() (batterireservationen) kräver fortfarande opt-in.
    assert reservations.window(runtime, house, 500.0) is None


# --- Simulering: krock före, spridning efter ----------------------------------

def _stubs():
    learning = types.ModuleType("learning")
    learning.get_base_load_profile = lambda *a, **k: {(d, h): 1.0 for d in range(7) for h in range(24)}
    learning.predict_base_load = lambda dt, profile: 1.0
    learning.predict_heating_rate = lambda *a, **k: 2.0

    @contextlib.contextmanager
    def get_db():
        yield object()
    logger = types.ModuleType("logger")
    logger.get_db = get_db
    logger.get_monthly_power_peaks = lambda: {}
    weather = types.ModuleType("weather")
    weather.get_smart_solar_w = lambda cloud, dt: 0.0
    settings = types.ModuleType("settings")
    settings.is_high_load_time = lambda ts: False
    return {"learning": learning, "logger": logger, "weather": weather, "settings": settings}


def _read_sql(sql, conn, params=None):
    hours = pd.date_range("2026-11-08 18:00", periods=40, freq="h")
    # Billigast kl 01, sedan 02, 03, ... - alla laster vill till samma timme.
    cheap = {1: 0.10, 2: 0.20, 3: 0.30, 4: 0.40, 5: 0.50, 6: 0.60}
    prices = pd.DataFrame({"t": hours,
                           "sek_per_kwh": [cheap.get(h.hour, 1.4) if h.day == 9 else 1.4 for h in hours]})
    weather = pd.DataFrame({"t": hours, "cloud_cover": 90.0, "temp": 5.0})
    if "FROM elpriser" in sql:
        return prices.rename(columns={"sek_per_kwh": "price"}).copy() if "as price" in sql else prices.copy()
    if "FROM weather_forecast" in sql:
        return weather.copy()
    raise AssertionError(sql)


@pytest.fixture
def decisions(monkeypatch):
    for name, mod in _stubs().items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.syspath_prepend(SMARTBOX)
    sys.modules.pop("decisions", None)
    module = importlib.import_module("decisions")
    monkeypatch.setattr(pd, "read_sql", _read_sql)
    yield module
    sys.modules.pop("decisions", None)


def _ev_plan(decisions, flex_reserved_kw):
    car_data = {
        "car_ids": ["id4"], "id4_soc": 50, "id4_plugged_in": True, "id4_phases": None,
        "car_specs": {"id4": {"name": "ID.4", "max_a": 16, "phases": "auto",
                              "battery_kwh": 77, "max_charge_kw": 11.0}},
        "flex_reserved_kw": flex_reserved_kw,
    }
    schedule = {"id4": {0: {"enabled": True, "target_time": "07:00",
                            "target_soc": 80, "panic_mode": False}}}
    cfg = {"fuse_size_a": 25, "power_limit_kw_bas": 8.0, "power_limit_kw_hog": 8.0,
           "peak_shaving_enabled": True}
    return decisions.calculate_ev_charge_plan(NOW, schedule, car_data, cfg)


def _hour_totals(df, flex_reserved_kw):
    """Timmedelvärde (kW) baslast 1 kW + reserverad flex + planerad EV, per klocktimme."""
    totals = {}
    for _, row in df.iterrows():
        hour = row["t_slot"].strftime("%Y-%m-%d %H:00")
        totals[hour] = totals.get(hour, 1.0) + float(row["id4_kw"]) / 4.0
    for t, kw in flex_reserved_kw.items():
        hour = t.strftime("%Y-%m-%d %H:00")
        totals[hour] = totals.get(hour, 1.0) + kw / 4.0
    return totals


def test_simulering_ev_spa_varmvatten_sprids_inom_budgeten(decisions):
    # Spabad 3 kW + varmvattenboost 4 kW hela den billigaste timmen kl 01-02.
    cheapest = [datetime(2026, 11, 9, 1, 0) + timedelta(minutes=15 * i) for i in range(4)]
    forecast = flex.merge(flex.quarter_entries("spa", cheapest, 3.0),
                          flex.quarter_entries("hot_water", cheapest, 4.0))
    reserved = flex.reserved_by_quarter(forecast)
    needed_kwh = 0.30 * 77 * 1.12

    # Före (#782 av): elbilen ser inte spa/varmvatten och fyller samma billiga timme.
    before = _ev_plan(decisions, {})
    before_totals = _hour_totals(before, reserved)
    assert before_totals["2026-11-09 01:00"] > 14.0        # 1 bas + 7 flex + ~7 EV = krock

    # Efter: spa/varmvatten reserveras, elbilen sprids över följande billiga timmar.
    after = _ev_plan(decisions, reserved)
    after_totals = _hour_totals(after, reserved)
    ev_kwh = float(after["id4_kw"].sum() / 4.0)
    ev_cheapest_hour = float(after[after["t_slot"].dt.hour == 1]["id4_kw"].sum() / 4.0)
    print(f"krock före: topp {max(before_totals.values()):.1f} kW kl 01; "
          f"efter: topp {max(after_totals.values()):.1f} kW, EV {ev_kwh:.1f} kWh, "
          f"EV kl 01: {ev_cheapest_hour:.1f} kWh")
    assert ev_cheapest_hour == 0.0                          # ingen EV i den reserverade timmen
    assert max(after_totals.values()) <= 8.0 + 1e-6         # hela dygnet inom effektbudgeten
    assert ev_kwh >= needed_kwh - 0.5                       # målet nås ändå, bara utspritt
    used_hours = after[after["id4_kw"] > 0]["t_slot"].dt.floor("h").nunique()
    assert used_hours >= 4                                  # spridd, inte hoptryckt


def test_spa_schedule_plan_publicerar_varmekvartar(decisions):
    heat_now, _solar, quarters = decisions.spa_schedule_plan(
        NOW, NOW + timedelta(hours=3), 30.0, 38.0, 2.0, 0.0, 0.0, 0.02, 40.0, 5.0)
    assert heat_now is True
    assert quarters and all(isinstance(t, datetime) and t.tzinfo is None for t in quarters)
    # Bakåtkompatibla wrappern ger fortfarande en 2-tuple.
    assert decisions.check_spa_schedule_plan(
        NOW, NOW + timedelta(hours=3), 30.0, 38.0, 2.0, 0.0, 0.0, 0.02, 40.0, 5.0)[0] is True
