"""#801 batterislitage öre/kWh genomströmning + #781 effekttariff i DP-/EV-planen.

Simuleringstesterna är acceptanskriterierna i issues:
- #801: färre olönsamma cykler med slitage påslaget; exakt befintligt beteende när av.
- #781: batteriet sparar laddning för en förväntad kvällstopp utan ökad månadskostnad;
  nattviktade timmar (22-06) får högre tillgänglig kW i EV-planen när nattvikt < 1.0;
  exakt befintligt beteende när capacity_tariff är av.
"""
import contextlib
import importlib
import os
import sys
import types
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from battery_plan import optimize, simulate
import capacity_tariff as ct


def _slots(prices, load=1.0):
    return [{"t": f"t{i}", "buy": p * 1.25 + 0.6, "sell": p, "load_kw": load}
            for i, p in enumerate(prices)]


def _throughput_kwh(result):
    return sum(abs(r["battery_kw"]) * 0.25 for r in result["rows"])


# --------------------------------------------------------------------- #801

def test_801_slitage_tar_bort_olonsamma_cykler():
    # Liten prisskillnad upprepad: utan slitage cyklar planen, med 15 öre/kWh
    # genomströmning (30 öre per hel cykel) lönar det sig inte längre.
    prices = ([0.20] * 8 + [0.55] * 8) * 2
    utan = optimize(_slots(prices), 2, 10, 2, 10, 3, 3, eff=0.95)
    med = optimize(_slots(prices), 2, 10, 2, 10, 3, 3, eff=0.95, wear_ore_per_kwh=15)
    assert _throughput_kwh(utan) > 5
    assert _throughput_kwh(med) < _throughput_kwh(utan)
    assert _throughput_kwh(med) == 0


def test_801_stor_prisskillnad_cyklar_fortfarande_med_slitage():
    prices = [0.20] * 16 + [2.50] * 16
    med = optimize(_slots(prices), 2, 10, 2, 10, 3, 3, eff=0.9, wear_ore_per_kwh=30)
    assert _throughput_kwh(med) > 10
    assert med["wear_cost_sek"] > 0


def test_801_genomstromning_raknas_bada_riktningarna():
    # 1 kWh lagras och 1 kWh tas ut (eff=1): 20 öre/kWh genomströmning = 40 öre totalt.
    slots = [{"t": "t0", "buy": 0.0, "sell": 0.0, "load_kw": 0.0},
             {"t": "t1", "buy": 0.0, "sell": 0.0, "load_kw": 4.0}]
    cost, rows = simulate(slots, 5, ["charge", "discharge"], 10, 2, 10, 4, 4, 1.0,
                          wear_ore_per_kwh=20)
    assert rows[0]["soc_kwh"] == 6 and rows[1]["soc_kwh"] == 5
    assert cost == pytest.approx(0.40)


def test_801_av_ger_exakt_befintligt_beteende():
    prices = [0.20] * 16 + [2.50] * 16
    plain = optimize(_slots(prices), 2, 10, 2, 10, 3, 3, eff=0.9, cycle_cost=0.30)
    off = optimize(_slots(prices), 2, 10, 2, 10, 3, 3, eff=0.9, cycle_cost=0.30,
                   wear_ore_per_kwh=0)
    assert off == plain


def test_801_ogiltigt_slitage_avvisas():
    for value in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            optimize(_slots([1.0]), 5, 10, 2, 10, 1, 1, wear_ore_per_kwh=value)


# --------------------------------------------------------------------- #781

def _peak_slots(with_limit):
    """Eftermiddag med dyrt pris (urladdningsläge), sedan kvällstopp 8 kW last,
    sedan billigare timmar. Effekttariff-gränsen är 5 kW."""
    spec = [(2.0, 1.0)] * 16 + [(1.0, 8.0)] * 4 + [(0.5, 1.0)] * 8
    out = []
    for i, (buy, load) in enumerate(spec):
        slot = {"t": f"t{i}", "buy": buy, "sell": buy - 0.6, "load_kw": load}
        if with_limit:
            slot["peak_limit_kw"] = 5.0
        out.append(slot)
    return out


def _month_cost(result, slots):
    """Energikostnad + trappstegsavgift: topp över 5 kW kostar 200 kr mer i månaden."""
    energy = sum((r["grid_kw"] * 0.25) * (s["buy"] if r["grid_kw"] > 0 else s["sell"])
                 for r, s in zip(result["rows"], slots))
    peak = max(r["grid_kw"] for r in result["rows"])
    return energy + (300.0 if peak > 5.01 else 100.0)


def test_781_batteriet_sparar_till_kvallstoppen_utan_dyrare_manad():
    utan = optimize(_peak_slots(False), 7, 10, 2, 10, 3, 3, eff=0.95, cycle_cost=0.30)
    med = optimize(_peak_slots(True), 7, 10, 2, 10, 3, 3, eff=0.95, cycle_cost=0.30)
    # Utan tariff tömmer arbitrage batteriet före toppen och kvällen importerar 8 kW.
    assert max(r["grid_kw"] for r in utan["rows"][16:20]) > 7
    # Med tariff sparas reserv-SoC och kvällstoppen kapas till gränsen.
    assert med["rows"][15]["soc_kwh"] > utan["rows"][15]["soc_kwh"] + 2
    assert max(r["grid_kw"] for r in med["rows"][16:20]) <= 5.01
    assert med["peak_penalty_sek"] == pytest.approx(0.0, abs=0.01)
    # Månadskostnaden (energi + trappsteg) ökar inte - den sjunker kraftigt.
    assert _month_cost(med, _peak_slots(True)) < _month_cost(utan, _peak_slots(False))


def test_781_av_ger_exakt_befintligt_beteende():
    plain = optimize(_peak_slots(False), 7, 10, 2, 10, 3, 3, eff=0.95, cycle_cost=0.30)
    # Straffparametern ensam (inga gränser i kvartarna) ändrar ingenting.
    off = optimize(_peak_slots(False), 7, 10, 2, 10, 3, 3, eff=0.95, cycle_cost=0.30,
                   peak_penalty_sek_per_kwh=5.0)
    assert off == plain
    assert "peak_penalty_sek" not in plain
    assert all("peak_limit_kw" not in r for r in plain["rows"])


def test_781_ogiltig_grans_avvisas():
    slots = _peak_slots(True)
    slots[0]["peak_limit_kw"] = -1
    with pytest.raises(ValueError):
        optimize(slots, 7, 10, 2, 10, 3, 3)


def test_781_nattvikt_ger_hogre_grans_pa_natten():
    assert ct.slot_limit_kw(6.0, 12, 0.5) == 6.0      # dag: hela effekten räknas
    assert ct.slot_limit_kw(6.0, 23, 0.5) == 12.0     # natt 22-06: hälften räknas
    assert ct.slot_limit_kw(6.0, 3, 0.5) == 12.0
    assert ct.slot_limit_kw(6.0, 23, 1.0) == 6.0      # ingen viktning
    assert ct.slot_limit_kw(6.0, 23, 0.0) == float("inf")
    assert ct.slot_limit_kw(None, 23, 0.5) == float("inf")


def test_781_plan_granser_idag_och_kommande_dygn():
    # Viktade toppar 8/7/6 på olika dygn, idag är dygn 9 utan egen topp:
    # idag ersätter en ny topp den lägsta (6) -> gräns 10*3-(8+7)=15.
    peaks = [(1, 8.0), (2, 7.0), (3, 6.0)]
    today_lim, future_lim = ct.plan_weighted_limits(peaks, today=9, top_n=3)
    assert today_lim == pytest.approx(15.0)
    assert future_lim == pytest.approx(15.0)
    # Idag har redan en topp på 9: dagens gräns räknar mot att den ersätts,
    # kommande dygn mot de två högsta som står kvar (9 och 8) -> 30-17=13.
    peaks = [(1, 8.0), (2, 7.0), (9, 9.0)]
    today_lim, future_lim = ct.plan_weighted_limits(peaks, today=9, top_n=3)
    assert today_lim == pytest.approx(15.0)
    assert future_lim == pytest.approx(13.0)


# ------------------------------------------------------- #781 EV-planen

def _ev_plan(monkeypatch, cfg):
    """Riktig calculate_ev_charge_plan mot stubbad DB/prognos (mönster från
    test_ev_plan_heating.py). Söndag 18:00, bilen ska ha 80 % till måndag 07:00."""
    learning = types.ModuleType("learning")
    learning.get_base_load_profile = lambda *a, **k: {(d, h): 2.0 for d in range(7) for h in range(24)}
    learning.predict_base_load = lambda dt, profile: 2.0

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
    for name, mod in {"learning": learning, "logger": logger,
                      "weather": weather, "settings": settings}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.syspath_prepend(os.path.join(os.path.dirname(__file__), "..", "smartbox"))
    sys.modules.pop("decisions", None)
    decisions = importlib.import_module("decisions")

    hours = pd.date_range("2026-11-08 18:00", periods=40, freq="h")
    prices = pd.DataFrame({"t": hours, "sek_per_kwh": [0.5] * len(hours)})
    forecast = pd.DataFrame({"t": hours, "cloud_cover": 90.0, "temp": 5.0})

    def read_sql(sql, conn, params=None):
        return prices.copy() if "FROM elpriser" in sql else forecast.copy()
    monkeypatch.setattr(pd, "read_sql", read_sql)

    car_data = {"car_ids": ["id4"], "id4_soc": 50, "id4_plugged_in": True, "id4_phases": None,
                "car_specs": {"id4": {"max_a": 16, "phases": "auto", "battery_kwh": 77,
                                      "max_charge_kw": 11.0}}}
    schedule = {"id4": {0: {"enabled": True, "target_time": "07:00", "target_soc": 80,
                            "panic_mode": False}}}
    now = datetime(2026, 11, 8, 18, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    try:
        return decisions.calculate_ev_charge_plan(now, schedule, car_data, cfg)
    finally:
        sys.modules.pop("decisions", None)


_BASE_CFG = {"fuse_size_a": 25, "power_limit_kw_bas": 8.0, "power_limit_kw_hog": 8.0,
             "peak_shaving_enabled": True}


def test_781_ev_planen_nattvikt_ger_hogre_tillganglig_kw(monkeypatch):
    cfg = dict(_BASE_CFG, capacity_tariff_limit_kw=6.0, capacity_tariff_night_weight=0.5)
    df = _ev_plan(monkeypatch, cfg)
    day = df[df["t_slot"].dt.hour == 20]["slot_power_limit"]
    night = df[df["t_slot"].dt.hour == 23]["slot_power_limit"]
    assert not day.empty and not night.empty
    assert (day == 6.0).all()          # dag: viktade gränsen som den är
    assert (night == 12.0).all()       # natt 22-06 med vikt 0,5: dubbelt så hög kW
    # Och bilen får faktiskt mer effekt på natten än baslasten annars lämnat.
    assert df[df["t_slot"].dt.hour >= 22]["id4_kw"].max() > 6.0 - 2.0


def test_781_ev_planen_utan_tariff_ar_som_forut(monkeypatch):
    df = _ev_plan(monkeypatch, dict(_BASE_CFG))
    assert (df["slot_power_limit"] == 8.0).all()
    # Ogiltig gräns ignoreras också (befintligt beteende).
    df = _ev_plan(monkeypatch, dict(_BASE_CFG, capacity_tariff_limit_kw="x",
                                    capacity_tariff_night_weight=0.5))
    assert (df["slot_power_limit"] == 8.0).all()
