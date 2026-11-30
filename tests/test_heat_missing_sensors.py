"""Saknade rumsgivare (2026-11-30): två döda givare kom tillbaka och visade rum på 19,7 och 20,1 °C som motorn aldrig sett. Den hade
låtit huset glida mot 15 °C på de varma givarnas 22 °C, och återhämtningen gav över två timmars elpatron. Saknas en vald givare
begränsas glidet till heat_missing_min_sp (standard 18 °C)."""
import os
import sys
from datetime import datetime

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager

NOW = datetime(2026, 11, 30, 15, 0)


def run(**kw):
    st = {"now": NOW, "car_ids": [], "indoor_temp": 22.5, "indoor_low2": 22.5, "indoor_min": 19.0, "indoor_max": 23.5,
          "temp_cheap": 22.0, "temp_expensive": 21.0, "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1,
          "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0, "heat_feedback": "på", "heat_feedback_min_sp": 15.0, "heat_feedback_max_sp": 25.0, **kw}
    a = GlobalPriorityManager().evaluate(st)
    return a["pump_target_temp"], [l for l in a["log"] if "Prio 5b" in l]


def test_alla_givare_svarar_glidet_gar_ner_till_minimivardet():
    assert run(indoor_sensors_missing=0)[0] == 15.0
    assert run(indoor_sensors_missing=None)[0] == 15.0
    assert run()[0] == 15.0


def test_saknad_givare_begransar_glidet_till_18():
    sp, log = run(indoor_sensors_missing=1)
    assert sp == 18.0
    assert "1 rumsgivare svarar inte: glidet begränsas till 18 °C" in log[0]
    assert run(indoor_sensors_missing=3)[0] == 18.0


def test_inställningen_styr_gränsen():
    assert run(indoor_sensors_missing=2, heat_missing_min_sp=19.0)[0] == 19.0
    assert run(indoor_sensors_missing=2, heat_missing_min_sp=16.0)[0] == 16.0


def test_gränsen_sänker_aldrig_ett_högre_minimivärde():
    assert run(indoor_sensors_missing=1, heat_feedback_min_sp=20.0)[0] == 20.0


def test_gränsen_ändrar_inget_när_huset_inte_glider():
    # nära golvet: golv+1 oavsett saknade givare
    a, _ = run(indoor_low2=21.2, indoor_temp=21.5, indoor_sensors_missing=2)
    b, _ = run(indoor_low2=21.2, indoor_temp=21.5, indoor_sensors_missing=0)
    assert a == b == 22.0


def test_main_räknar_saknade_givare_och_skickar_dem():
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"), encoding="utf-8").read()
    assert "indoor_sensors_missing = sum(1 for t in sensor_values" in src
    assert "'indoor_sensors_missing': indoor_sensors_missing" in src
