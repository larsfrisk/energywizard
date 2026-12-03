"""Ledtid i Prio 5b (2026-12-03, Lars): NIBE styr på gradminuter och kompressorn svarar 30 min-2 h 40 min efter ett börvärdesbyte.
heat_lead_minutes sänker börvärdet före dyrt, heat_lead_up_minutes höjer det före billigt. Av när 0/saknas."""
import os
import sys
from datetime import datetime

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager

NOW = datetime(2026, 12, 3, 5, 30)


def run(price, hz, low2=21.6, indoor=21.6, **kw):
    st = {"now": NOW, "car_ids": [], "indoor_temp": indoor, "indoor_low2": low2, "indoor_min": 19.0, "indoor_max": 23.5,
          "temp_cheap": 22.0, "temp_expensive": 21.0, "current_price": price, "dynamic_limit": 1.0, "hysteresis": 0.1,
          "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0, "heat_feedback": "på", "heat_feedback_min_sp": 15.0,
          "heat_feedback_max_sp": 25.0, "heat_horizon": hz, **kw}
    a = GlobalPriorityManager().evaluate(st)
    return a["pump_target_temp"], " ".join(a["log"])


def test_av_som_standard():
    sp, _ = run(0.5, (0.0, 0.5))                       # billigt, dyrt om 30 min, ingen ledtid
    assert sp == 25.0 or sp >= 22.0


def test_sanker_i_forvag_fore_dyrt():
    sp, log = run(0.5, (0.0, 0.5), heat_lead_minutes=60)
    assert sp == 15.0 and "Ledtid: dyrt om 30 min" in log


def test_sanker_inte_for_tidigt():
    sp, log = run(0.5, (0.0, 2.0), heat_lead_minutes=60)   # dyrt först om 2 h
    assert sp >= 22.0 and "Ledtid" not in log


def test_golvvakten_galler_fore_dyrt():
    sp, log = run(0.5, (0.0, 0.5), low2=21.2, indoor=21.6, heat_lead_minutes=60)   # kallaste rummen nära golvet 21
    assert sp >= 21.0 and "Ledtid" not in log


def test_hoger_i_forvag_fore_billigt():
    sp, log = run(2.0, (0.75, 0.0), heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert sp > 21.0 and "Ledtid: billigt om 45 min" in log


def test_hoger_inte_for_tidigt():
    sp, log = run(2.0, (2.0, 0.0), heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert "Ledtid" not in log


def test_varmt_hus_hojs_inte_i_forvag():
    sp, log = run(2.0, (0.5, 0.0), heat_lead_up_minutes=90, indoor=23.2, low2=23.0)
    assert "Ledtid" not in log


def test_okand_horisont_ger_ingen_ledtid():
    _, log = run(0.5, (None, None), heat_lead_minutes=60, heat_lead_up_minutes=60)
    assert "Ledtid" not in log
