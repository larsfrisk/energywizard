"""Ledtid i Prio 5b (#689): värmepumpen styr på gradminuter och kompressorn svarar först efter en halvtimme till flera
timmar. heat_lead_minutes sänker börvärdet före dyr el, heat_lead_up_minutes höjer det före billig el. Av när värdet
saknas eller är 0. Golvvakten, rampen, kapacitetstaket och tillsatsvakten gäller som vanligt."""
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager


@pytest.fixture(autouse=True)
def _ingen_kompressorlas_fran_databasen(monkeypatch):
    """Återställning av kompressorlåset läser sensor_log. Besluten här beror inte på den."""
    monkeypatch.setattr(GlobalPriorityManager, "_restore_compressor_lock", lambda self: None)

T0 = datetime(2026, 12, 3, 5, 30)


def run(price, hz, gpm=None, minutes=0, low2=21.6, indoor=21.6, **kw):
    st = {"now": T0 + timedelta(minutes=minutes), "car_ids": [], "indoor_temp": indoor, "indoor_low2": low2,
          "indoor_min": 19.0, "indoor_max": 23.5, "temp_cheap": 22.0, "temp_expensive": 21.0, "current_price": price,
          "dynamic_limit": 1.0, "hysteresis": 0.1, "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0,
          "heat_feedback": "på", "heat_feedback_min_sp": 15.0, "heat_feedback_max_sp": 25.0, "heat_horizon": hz, **kw}
    a = (gpm or GlobalPriorityManager()).evaluate(st)
    return a["pump_target_temp"], a["pump_mode"], " ".join(a["log"])


def test_av_som_standard_och_noll_gor_inget():
    sp, mode, log = run(0.5, (0.0, 0.5))
    assert mode == "CHEAP" and sp == 25.0 and "Ledtid" not in log
    sp, _, log = run(0.5, (0.0, 0.5), heat_lead_minutes=0, heat_lead_up_minutes=0)
    assert sp == 25.0 and "Ledtid" not in log


def test_sanker_fore_dyr_el_men_inte_for_tidigt():
    sp, mode, log = run(0.5, (0.0, 0.5), heat_lead_minutes=60)
    assert mode == "CHEAP" and sp == 15.0 and "Ledtid: dyrt om 30 min" in log
    sp, _, log = run(0.5, (0.0, 2.0), heat_lead_minutes=60)
    assert sp == 25.0 and "Ledtid" not in log


def test_sanker_inte_nar_huset_saknar_marginal_till_golvet():
    sp, _, log = run(0.5, (0.0, 0.5), low2=21.2, indoor=21.6, heat_lead_minutes=60)
    assert sp == 22.0 and "Ledtid" not in log and "Nära golvet" in log
    sp, _, log = run(0.5, (0.0, 0.5), low2=21.6, indoor=21.4, heat_lead_minutes=60)
    assert sp == 25.0 and "Ledtid" not in log


def test_hojer_fore_billig_el_men_inte_for_tidigt_eller_nar_huset_redan_ar_varmt():
    sp, mode, log = run(2.0, (0.75, 0.0), heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert mode == "EXPENSIVE" and sp == 25.0 and "Ledtid: billigt om 45 min" in log
    sp, _, log = run(2.0, (2.0, 0.0), heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert sp == 15.0 and "Ledtid" not in log
    sp, _, log = run(2.0, (0.5, 0.0), heat_lead_up_minutes=90, indoor=23.2, low2=23.0)
    assert sp == 15.0 and "Ledtid" not in log


def test_okand_horisont_och_for_langt_varde_ger_ingen_ovantad_ledtid():
    _, _, log = run(0.5, (None, None), heat_lead_minutes=60, heat_lead_up_minutes=60)
    assert "Ledtid" not in log
    _, _, log = run(0.5, (0.0, 5.0), heat_lead_minutes=10000)
    assert "Ledtid" not in log


def test_tidig_hojning_rampar_och_tillsatsvakten_gar_fore():
    g = GlobalPriorityManager()
    sp, _, _ = run(2.0, (2.0, 0.0), gpm=g, heat_ramp_minutes=15, indoor=21.8, low2=21.8)
    assert sp == 15.0
    sp, _, log = run(2.0, (0.5, 0.0), gpm=g, minutes=15, heat_lead_up_minutes=60, heat_ramp_minutes=15,
                     indoor=21.8, low2=21.8)
    assert sp == 16.0 and "Ledtid: billigt om 30 min" in log and "Rampen" in log
    sp, _, log = run(2.0, (0.5, 0.0), heat_lead_up_minutes=60, heat_cap_sp=22.0, indoor=21.8, low2=21.8)
    assert sp == 22.0 and "Kapacitetstak" in log
    sp, _, log = run(2.0, (0.5, 0.0), heat_lead_up_minutes=60, degree_minutes=-900, indoor=21.8, low2=21.8)
    assert sp == 21.0 and "Tillsatsvakt" in log


def test_sankningen_gar_direkt_aven_nar_rampen_ar_pa():
    g = GlobalPriorityManager()
    assert run(0.5, (0.0, 3.0), gpm=g, heat_ramp_minutes=15)[0] == 25.0
    sp, _, log = run(0.5, (0.0, 0.5), gpm=g, minutes=5, heat_lead_minutes=60, heat_ramp_minutes=15)
    assert sp == 15.0 and "Ledtid" in log and "Rampen" not in log
