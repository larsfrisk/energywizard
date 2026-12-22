"""Andra batteriet på samma elmätare, som bara läses (lokal utgåva)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import extra_battery as x
import husbild

NOW = 1_800_000_000.0


def st(v, age=60, unit="W"):
    t = datetime.fromtimestamp(NOW - age, timezone.utc).isoformat()
    return {"state": str(v), "last_updated": t, "attributes": {"unit_of_measurement": unit}}


def cloud(power=106, pv=20, age=60, **more):
    return {"sensor.irsta_saj_battery_power": st(power, age), "sensor.irsta_saj_battery_power_absolute": st(abs(power), age),
            "sensor.irsta_saj_pv_power": st(pv, age), "sensor.irsta_saj_plant_irsta_saj_state_of_charge": st(72, age, "%"),
            "sensor.byd_power": st(420, 5), "sensor.vasteras_battery_power": st(-60, 5), **more}


def test_saj_hittas_och_tecknet_vänds():
    assert x.read(cloud(), None, NOW) == {"label": "SAJ", "w": -106.0, "pv_w": 20.0, "soc": 72.0}
    assert x.read(cloud(-1418), None, NOW)["w"] == 1418.0


def test_huset_blir_rätt_åt_båda_hållen():
    assert x.add_to_house(100.0, x.read(cloud(250), None, NOW)) == 370.0          # SAJ matar huset
    assert x.add_to_house(4000.0, x.read(cloud(-3000, 0), None, NOW)) == 1000.0   # SAJ laddar från nätet
    assert x.add_to_house(400.0, x.read(cloud(-3000, 0), None, NOW)) == 400.0     # gammalt laddvärde ger aldrig negativt hus
    assert x.add_to_house(None, x.read(cloud(), None, NOW)) is None and x.add_to_house(500.0, None) == 500.0


def test_gamla_värden_används_inte_men_ett_vilande_batteri_gör_det():
    assert x.read(cloud(age=x.MAX_AGE_S + 60), None, NOW) is None
    s = cloud(0, 0, age=5 * 3600)
    s["sensor.irsta_saj_load_power"] = st(9, 300)
    assert x.read(s, None, NOW)["w"] == 0.0


def test_färskaste_källan_vinner():
    s = cloud(age=600, **{"sensor.saj_battery_power": st(300, 10), "sensor.saj_battery_energy_percent": st(70, 10, "%")})
    r = x.read(s, None, NOW)
    assert r["w"] == -300.0 and r["soc"] == 70.0


def test_inget_räknas_två_gånger_och_det_går_att_stänga_av():
    assert x.read(cloud(), None, NOW, solar_entities={"sensor.irsta_saj_pv_power"})["pv_w"] == 0.0
    assert x.read(cloud(), None, NOW, own_battery={"sensor.irsta_saj_battery_power"}) is None
    assert x.read(cloud(), False, NOW) is None and x.read({"sensor.byd_power": st(1)}, None, NOW) is None
    assert x.entities({"entities": {"a": "sensor.a, sensor.b", "c": ["sensor.c"], "d": True}}) == {"sensor.a", "sensor.b", "sensor.c"}


def test_husbilden_får_batteriet():
    v = husbild.build({}, [], None, extra=x.read(cloud(), None, NOW))
    assert v["battery2"] == {"label": "SAJ", "w": -106, "soc": 72} and "battery2" not in husbild.build({}, [], None)


def test_modulen_kan_inte_styra():
    src = (ROOT / "smartbox" / "extra_battery.py").read_text(encoding="utf-8")
    assert not any(w in src for w in ("import homeassistant", "call_service", "requests", "drivers"))
