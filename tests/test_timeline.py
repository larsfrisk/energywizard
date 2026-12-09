"""Dygnet timme för timme (smartbox/timeline.py) och just nu-flödet (smartbox/live_flow.py)."""
import os
import sys
from datetime import datetime, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from timeline import SWE, build
from live_flow import nodes

NOW = datetime(2026, 11, 2, 14, 20, tzinfo=SWE)
H0 = NOW.replace(minute=0)


def _past():
    out = {}
    for k in range(24, -1, -1):
        h = H0 - timedelta(hours=k)
        out[h] = {"price": 1.0, "solar_kw": 2.0 if 9 <= h.hour <= 15 else 0.0, "compressor": 0.5,
                  "spa": 1.0 if h.hour == 3 else 0.0, "ev": {"tesla": 11.0 if h.hour in (2, 3) else 0.0, "nissan": 0.0}}
    return out


def test_bakat_uppmatt_framat_planerat():
    fut_prices = {H0 + timedelta(hours=k): 0.5 for k in range(1, 10)}
    d = build(NOW, _past(), fut_prices, {}, {H0 + timedelta(hours=2): "CHEAP"}, {H0 + timedelta(hours=3): {"tesla": 11.0}},
              car_ids=["nissan", "tesla"])
    assert d["now"] == H0.isoformat()
    assert len(d["hours"]) == 24 + 1 + 9                       # 24 bakåt, nuvarande timme, 9 framåt
    i_now = d["hours"].index(H0.isoformat())
    assert d["future"][i_now] is False and d["future"][i_now + 1] is True
    lanes = {l["key"]: l for l in d["lanes"]}
    assert lanes["varmepump"]["text"][i_now] == "Kompressorn gick 30 min"
    assert lanes["varmepump"]["text"][i_now + 2].startswith("Planerat: billigt")
    assert lanes["spabad"]["values"][i_now + 1] is None        # ingen plan framåt för spabadet
    assert lanes["ev_tesla"]["text"][i_now + 3] == "Planerat: 11.0 kWh"
    assert lanes["ev_tesla"]["values"][i_now + 3] == 1.0       # normerat mot största laddningen


def test_batteri_soc_uppmatt_bakat_plan_framat():
    """#750: laddnivån heldragen bakåt, streckad plan framåt, och linjerna möts vid nuvarande timme."""
    past = _past()
    for h, v in past.items():
        v["battery_soc"] = 40.0 + (h - (H0 - timedelta(hours=24))).total_seconds() / 3600  # 40 -> 64 %
        v["battery_kw"] = 1.0
    fut = {H0 + timedelta(hours=k): 0.5 for k in range(1, 6)}
    plan = {H0: 60.0, **{H0 + timedelta(hours=k): 64.0 + 6 * k for k in range(1, 6)}}
    d = build(NOW, past, fut, {}, {}, {}, battery_soc_plan=plan)
    i_now = d["hours"].index(H0.isoformat())
    assert d["soc"]["measured"][i_now] == 64.0 and d["soc"]["measured"][i_now + 1] is None
    assert d["soc"]["plan"][i_now] == 64.0                                # förankrad i uppmätt, inte planens 60
    assert d["soc"]["plan"][i_now - 1] is None and d["soc"]["plan"][i_now + 3] == 82.0


def test_batteri_soc_ingen_kurva_utan_batteri():
    d = build(NOW, _past(), {H0 + timedelta(hours=1): 0.5}, {}, {}, {})
    assert d["soc"] is None


def test_batteri_soc_orimliga_varden_ritas_inte():
    past = {H0: {"battery_soc": 140.0}, H0 - timedelta(hours=1): {"battery_soc": -5.0},
            H0 - timedelta(hours=2): {"battery_soc": 55.0}}
    d = build(NOW, past, {H0 + timedelta(hours=k): 0.5 for k in (1, 2)}, {}, {}, {},
              battery_soc_plan={H0: 60.0, H0 + timedelta(hours=1): 101.0, H0 + timedelta(hours=2): 80.0})
    i_now = d["hours"].index(H0.isoformat())
    assert d["soc"]["measured"][i_now] is None and d["soc"]["measured"][i_now - 1] is None
    assert d["soc"]["measured"][i_now - 2] == 55.0
    assert d["soc"]["plan"][i_now] == 60.0        # mätning saknas vid nu: planens värde förankrar
    assert d["soc"]["plan"][i_now + 1] is None    # 101 % är givarfel, inte en plan


def test_batteri_soc_bara_uppmatt_eller_bara_plan():
    past = {H0: {"battery_soc": 50.0}}
    d = build(NOW, past, {H0 + timedelta(hours=1): 0.5}, {}, {}, {})
    i_now = d["hours"].index(H0.isoformat())
    assert d["soc"]["measured"][i_now] == 50.0 and not any(v is not None for v in d["soc"]["plan"])
    d = build(NOW, {}, {H0 + timedelta(hours=1): 0.5}, {}, {}, {},
              battery_soc_plan={H0: 50.0, H0 + timedelta(hours=1): 70.0})
    assert d["soc"]["plan"][i_now] == 50.0 and d["soc"]["plan"][i_now + 1] == 70.0
    assert not any(v is not None for v in d["soc"]["measured"])


def test_framat_bara_sa_langt_priserna_racker():
    d = build(NOW, _past(), {H0 + timedelta(hours=1): 0.5}, {}, {}, {})
    assert d["hours"][-1] == (H0 + timedelta(hours=1)).isoformat()


def test_framat_hela_leverantorens_priser():
    """Imorgondygnet publiceras runt lunch och ligger längre än 24 h fram. Hela serien ska med."""
    fut = {H0 + timedelta(hours=k): round(0.40 + k / 100, 2) for k in range(1, 37)}
    d = build(NOW, _past(), fut, {}, {}, {})
    assert d["hours"][-1] == (H0 + timedelta(hours=36)).isoformat()
    assert d["price"][-1] == 0.76
    assert d["future"][-1] is True
    assert sum(1 for f in d["future"] if f) == 36


def test_framat_tak_mot_felaktig_tidsstampel():
    fut = {H0 + timedelta(hours=k): 1.0 for k in range(1, 90)}
    d = build(NOW, _past(), fut, {}, {}, {})
    assert d["hours"][-1] == (H0 + timedelta(hours=72)).isoformat()


def test_tillsats_steg_1_och_2_i_varmepumpsbanan():
    """#587 del 1: tillsats 1/2 som markering och text i värmepumpsbanan. HGW visas inte."""
    past = _past()
    past[H0].update({"add_heat_1": 0.2, "add_heat_2": 0.0, "add_heat_pct": 45.0})          # steg 1 i 12 min
    past[H0 - timedelta(hours=1)].update({"add_heat_1": 0.5, "add_heat_2": 0.25, "add_heat_pct": 80.0})
    past[H0 - timedelta(hours=2)].update({"add_heat_1": 0.0, "add_heat_2": 0.0, "add_heat_pct": None})
    d = build(NOW, past, {H0 + timedelta(hours=1): 0.5}, {}, {}, {})
    i_now = d["hours"].index(H0.isoformat())
    lane = next(l for l in d["lanes"] if l["key"] == "varmepump")
    assert lane["marks"][i_now] == "1"
    assert lane["text"][i_now] == "Kompressorn gick 30 min · tillsats 1 i 12 min · tillsats 45 % i snitt"
    assert lane["marks"][i_now - 1] == "1+2"
    assert lane["text"][i_now - 1] == "Kompressorn gick 30 min · tillsats 1 i 30 min · tillsats 2 i 15 min · tillsats 80 % i snitt"
    assert lane["marks"][i_now - 2] is None and lane["text"][i_now - 2].endswith("ingen tillsats")
    assert lane["marks"][i_now + 1] is None        # ingen tillsats gissas framåt


def test_tillsats_okand_utan_register_och_utan_kompressor():
    """Pumpar utan add_heat-register (None) får ingen tillsatstext - okänt är inte 'ingen tillsats'.
    Tillsats utan kompressordata visas ändå."""
    past = {H0: {"compressor": None, "add_heat_1": 1.0, "add_heat_2": None, "add_heat_pct": None},
            H0 - timedelta(hours=1): {"compressor": 0.5}}
    d = build(NOW, past, {}, {}, {}, {})
    i_now = d["hours"].index(H0.isoformat())
    lane = next(l for l in d["lanes"] if l["key"] == "varmepump")
    assert lane["marks"][i_now] == "1" and lane["text"][i_now] == "tillsats 1 i 60 min"
    assert lane["marks"][i_now - 1] is None and lane["text"][i_now - 1] == "Kompressorn gick 30 min"


def test_flode_bara_det_huset_har():
    row = {"pv_power_w": 4200, "net_power": -1500, "house_consumption_w": 2700, "compressor_running": 1,
           "compressor_power_kw": 1.8, "indoor_temp": 21.4, "water_temp": 48, "water_mode": 0}
    n = {x["key"]: x for x in nodes(row)["nodes"]}
    assert set(n) == {"sol", "nat", "hus", "varmepump", "varmvatten"}     # inget spabad, ingen bil, inget batteri
    assert n["nat"]["detail"] == "Säljer 1.5 kW" and n["nat"]["active"]
    assert n["varmepump"]["active"] and n["varmepump"]["w"] == 1800
    assert not n["varmvatten"]["active"]


def test_flode_bilar_spa_batteri_och_varfor():
    row = {"pv_power_w": 0, "net_power": 9000, "ev_carport_power_kw": 11.0, "tesla_soc": 54, "ev_power_kw": 0, "nissan_soc": 80,
           "spa_temp": 37.5, "spa_power_w": 3000, "spa_heater_running": 1, "battery_power_w": -800, "battery_soc": 60}
    d = nodes(row, [{"key": "elbil", "text": "Laddar enligt schema."}, {"key": "spabad", "text": "Minuspris – värmer."}],
              cars=[("nissan", "Nissan", "ev_power_kw"), ("tesla", "Tesla", "ev_carport_power_kw")])    # installationens bilar
    n = {x["key"]: x for x in d["nodes"]}
    assert n["ev_tesla"]["active"] and n["ev_tesla"]["detail"] == "Laddar 11.0 kW · 54 %"
    assert not n["ev_nissan"]["active"]
    assert n["spabad"]["active"] and n["batteri"]["detail"] == "Laddar ur · 60 %"
    assert d["why"]["spabad"] == "Minuspris – värmer." and d["why"]["ev_tesla"] == "Laddar enligt schema."


def test_hgw_i_varmepumpsbanan():
    """#587: HGW (hetgasvarmvatten) som markering och text när drivrutinen rapporterar den.
    Utan hgw_running (None, registret ej kartlagt) gissas ingen HGW."""
    past = _past()
    past[H0].update({"add_heat_1": 0.0, "add_heat_2": 0.0, "hgw_running": 0.5})
    past[H0 - timedelta(hours=1)].update({"add_heat_1": 0.25, "add_heat_2": 0.0, "hgw_running": 0.5})
    past[H0 - timedelta(hours=2)].update({"add_heat_1": 0.0, "add_heat_2": 0.0, "hgw_running": None})
    d = build(NOW, past, {H0 + timedelta(hours=1): 0.5}, {}, {}, {})
    i_now = d["hours"].index(H0.isoformat())
    lane = next(l for l in d["lanes"] if l["key"] == "varmepump")
    assert lane["marks"][i_now] == "HGW"
    assert lane["text"][i_now] == "Kompressorn gick 30 min · HGW i 30 min"
    assert lane["marks"][i_now - 1] == "1+HGW"
    assert "HGW i 30 min" in lane["text"][i_now - 1]
    assert lane["marks"][i_now - 2] is None and lane["text"][i_now - 2].endswith("ingen tillsats")
    assert lane["marks"][i_now + 1] is None        # ingen HGW gissas framåt
