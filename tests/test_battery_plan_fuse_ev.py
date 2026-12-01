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


def _limit_fn(fuse_a, margin_a, phases):
    """Hämtar _plan_grid_limit_kw ur main.py utan att starta motorn (funktionen läser bara _fuse_cfg och battery_cfg)."""
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"), encoding="utf-8").read()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_plan_grid_limit_kw")
    ns = {"_fuse_cfg": {"fuse_a": fuse_a, "margin_a": margin_a}, "battery_cfg": {"phases": phases} if phases is not None else {}}
    exec(compile(ast.Module([fn], []), "main.py", "exec"), ns)
    return ns["_plan_grid_limit_kw"]()


def test_säkringens_tak_följer_fasantalet():
    assert abs(_limit_fn(16, 0, 3) - 11.04) < 1e-9            # 16 A x 230 V x 3
    assert abs(_limit_fn(16, 0, 1) - 3.68) < 1e-9              # enfas: bara en tredjedel
    assert abs(_limit_fn(25, 1.5, 3) - 16.215) < 1e-9          # marginalen dras av först
    assert abs(_limit_fn(16, 0, None) - 11.04) < 1e-9          # inget fasantal: trefas som förut


def test_okänd_säkring_eller_konstig_fasning_ger_ingen_gräns():
    assert _limit_fn(None, 0, 3) is None and _limit_fn("x", 0, 3) is None and _limit_fn(0, 0, 3) is None
    assert _limit_fn(16, 20, 3) is None                        # marginalen större än säkringen
    assert _limit_fn(16, 0, 5) is None


def test_planens_ögonblicksbild_kan_spelas_upp_med_och_utan_säkringstak():
    """grid_limit_kw måste vara en tillåten parameter i plan_snapshot (annars avvisas planen vid uppspelning), och utan tak ska den inte
    ändra äldre fångsters identitet."""
    import plan_snapshot as S
    prices = [0.20] * 16 + [2.50] * 16
    ev = [10.0] * 8 + [0.0] * 24
    base = dict(soc0_kwh=2.0, capacity_kwh=10.0, reserve_kwh=2.0, max_kwh=10.0, charge_kw=3.0, discharge_kw=3.0, eff=0.9)
    now = __import__("datetime").datetime(2026, 12, 1, 0, 0, tzinfo=__import__("datetime").timezone.utc)
    slots = [{**s, "t": (now + __import__("datetime").timedelta(minutes=15 * i)).isoformat()} for i, s in enumerate(_slots(prices, ev))]
    with_cap = {**base, "grid_limit_kw": 11.0}
    snap = S.build(slots, with_cap, optimize(slots, **with_cap), now)
    assert snap["inputs"]["params"]["grid_limit_kw"] == 11.0 and S.replay(snap)["matches"]
    no_cap = S.normalize_inputs(slots, {**base, "grid_limit_kw": None})
    assert "grid_limit_kw" not in no_cap["params"]                          # samma identitet som före alternativet
    assert S.normalize_inputs(slots, base)["params"] == no_cap["params"]
