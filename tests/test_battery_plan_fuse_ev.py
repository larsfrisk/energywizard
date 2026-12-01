"""Batteriplanen räknar med huvudsäkringen och elbilens kvartar (steg 1 av gemensam säkringsfördelning)."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from battery_plan import optimize
from battery_control import decide


def _slots(prices, ev):
    return [{"t": f"t{i}", "buy": p * 1.25 + 0.6, "sell": p, "load_kw": 1.0, "solar_kw": 0.0, "ev_kw": ev[i]}
            for i, p in enumerate(prices)]


def _plan(grid_limit_kw):
    # 8 billiga kvartar med bil (10 kW), sedan 8 billiga utan bil, sedan 16 dyra kvartar
    prices = [0.20] * 16 + [2.50] * 16
    ev = [10.0] * 8 + [0.0] * 24
    return optimize(_slots(prices, ev), soc0_kwh=2.0, capacity_kwh=10.0, reserve_kwh=2.0, max_kwh=10.0,
                    charge_kw=3.0, discharge_kw=3.0, eff=0.9, grid_limit_kw=grid_limit_kw)


def test_utan_gräns_som_förut():
    r = _plan(None)
    assert any(x["battery_kw"] > 0 for x in r["rows"][:8])   # laddar även i bilens kvartar (ingen säkringsgräns känd)


def test_planen_laddar_inte_där_säkringen_är_full():
    r = _plan(11.0)                                  # 16 A x 230 V x 3, 1 kW hus + 10 kW bil = 11 kW: inget kvar
    assert all(x["battery_kw"] < 0.05 for x in r["rows"][:8])      # inte i bilens kvartar
    assert max(x["soc_kwh"] for x in r["rows"][8:16]) > 5.0        # utan bil: laddar i stället
    assert all(x["grid_kw"] <= 11.0 + 1e-6 for x in r["rows"])


def test_planen_laddar_med_det_som_blir_över():
    prices = [0.20] * 16 + [2.50] * 16
    ev = [6.0] * 16 + [0.0] * 16                     # bil 6 kW + hus 1 kW: 4 kW kvar på 11 kW
    r = optimize(_slots(prices, ev), 2.0, 10.0, 2.0, 10.0, 3.0, 3.0, eff=0.9, grid_limit_kw=11.0)
    assert any(0.5 < x["battery_kw"] <= 3.0 for x in r["rows"][:16])
    assert all(x["grid_kw"] <= 11.0 + 1e-6 for x in r["rows"][:16])


S = {"soc": 40.0, "price": 0.3, "avg_net_w": 800.0, "currency_symbol": "kr", "battery_w": 0.0, "meter_fresh": True,
     "fuse_state": "ok", "fuse_excess_a": 0, "peak_reached": False, "ev_charging_grid": True, "ev_solar_active": False,
     "prices_rest_of_day": [1.0] * 20}
CFG = {"control": "styr", "reserve_soc": 20, "max_soc": 95, "priority_soc": 80, "max_power_w": 10000,
       "min_change_minutes": 5, "normal_ceiling_explicit": False, "phases": 3, "allow_export": True}
ALL = {"auto", "charge", "discharge", "hold", "idle"}


def test_planerad_laddning_tillåts_med_bil_när_säkringen_har_plats():
    r = decide({**S, "planned_action": "charge", "fuse_charge_cap_w": 2500.0, "planned_power_w": 3200.0}, CFG, ALL)
    assert r["intent"] == "charge" and r["power_w"] <= 2500.0


def test_håll_med_bil_utan_plats_eller_utan_säkringsdata():
    assert decide({**S, "planned_action": "charge", "fuse_charge_cap_w": 100.0}, CFG, ALL)["rule"] == "ev_grid"
    assert decide({**S, "planned_action": "charge", "fuse_charge_cap_w": None}, CFG, ALL)["rule"] == "ev_grid"
    assert decide({**S, "planned_action": "discharge", "fuse_charge_cap_w": 5000.0}, CFG, ALL)["rule"] == "ev_grid"
