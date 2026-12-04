"""Ledtid i Prio 5b: värmepumpen styr på gradminuter och kompressorn svarar först efter en halvtimme till flera timmar efter ett börvärdesbyte.
heat_lead_minutes sänker börvärdet före dyrt, heat_lead_up_minutes höjer det före billigt. Av när 0/saknas. Ledtiden följer grundlägets
hysteres och gäller bara när den nya prisperioden är minst en timme lång (korta blippar ger ingen ledtid)."""
import os
import sys
from datetime import datetime

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager, lead_change

NOW = datetime(2026, 12, 3, 5, 30)
CHEAP, MID, DEAR = 0.5, 1.0, 1.5          # gräns 1,0, hysteres 0,1


def q(*vals, start=15):
    """kvartspriser: [(minuter, pris)] med första kvarten start minuter fram"""
    return [(start + 15 * i, v) for i, v in enumerate(vals)]


def run(price, prices, low2=21.6, indoor=21.6, **kw):
    st = {"now": NOW, "car_ids": [], "indoor_temp": indoor, "indoor_low2": low2, "indoor_min": 19.0, "indoor_max": 23.5,
          "temp_cheap": 22.0, "temp_expensive": 21.0, "current_price": price, "dynamic_limit": 1.0, "hysteresis": 0.1,
          "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0, "heat_feedback": "på", "heat_feedback_min_sp": 15.0,
          "heat_feedback_max_sp": 25.0, "heat_lead_prices": prices, **kw}
    a = GlobalPriorityManager().evaluate(st)
    return a["pump_target_temp"], " ".join(a["log"])


# --- lead_change, ren funktion ---
def test_dyrt_snart_och_langt():
    assert lead_change(q(CHEAP, DEAR, DEAR, DEAR, DEAR), "CHEAP", 1.0, 0.1, 60, 0) == ("ned", 30.0)


def test_dyrt_for_langt_bort():
    assert lead_change(q(CHEAP, CHEAP, CHEAP, CHEAP, CHEAP, DEAR, DEAR, DEAR, DEAR), "CHEAP", 1.0, 0.1, 60, 0) is None


def test_blipp_i_grazonen_raknas_inte():
    # natten 3 dec: en kvart strax över gränsen, men inte över gräns + hysteres, ger aldrig läget dyrt
    assert lead_change(q(CHEAP, CHEAP, CHEAP, 1.05, CHEAP, CHEAP), "CHEAP", 1.0, 0.1, 60, 0) is None


def test_kort_dyr_blipp_raknas_inte():
    assert lead_change(q(CHEAP, DEAR, CHEAP, CHEAP, CHEAP, CHEAP), "CHEAP", 1.0, 0.1, 60, 0) is None


def test_riktigt_skifte_efter_blipp_hittas():
    # kort dyr kvart, en billig kvart, sedan dyrt på riktigt: ledtiden räknas mot det riktiga skiftet
    pr = q(DEAR, CHEAP, DEAR, DEAR, DEAR, DEAR, DEAR)
    assert lead_change(pr, "CHEAP", 1.0, 0.1, 60, 0) == ("ned", 45.0)
    assert lead_change(pr, "CHEAP", 1.0, 0.1, 30, 0) is None


def test_hoger_inte_for_blipp_fore_dyrt():
    # läget är dyrt, en billig kvart, sedan dyrt igen: ingen höjning i förväg
    assert lead_change(q(CHEAP, DEAR, DEAR, DEAR, DEAR), "EXPENSIVE", 1.0, 0.1, 0, 90) is None


def test_hoger_fore_riktigt_billigt():
    assert lead_change(q(DEAR, DEAR, CHEAP, CHEAP, CHEAP, CHEAP), "EXPENSIVE", 1.0, 0.1, 0, 90) == ("upp", 45.0)
    assert lead_change(q(DEAR, DEAR, CHEAP, CHEAP, CHEAP, CHEAP), "EXPENSIVE", 1.0, 0.1, 0, 30) is None


def test_period_som_slutar_vid_horisonten_raknas():
    assert lead_change(q(DEAR, DEAR), "CHEAP", 1.0, 0.1, 60, 0) == ("ned", 15.0)


def test_av_eller_saknade_priser():
    assert lead_change(q(DEAR, DEAR, DEAR, DEAR), "CHEAP", 1.0, 0.1, 0, 0) is None
    assert lead_change(None, "CHEAP", 1.0, 0.1, 60, 60) is None
    assert lead_change([], "CHEAP", 1.0, 0.1, 60, 60) is None


# --- hela gpm ---
DYRT_SNART = q(DEAR, DEAR, DEAR, DEAR, DEAR)
BILLIGT_SNART = q(CHEAP, CHEAP, CHEAP, CHEAP, CHEAP)


def test_av_som_standard():
    sp, log = run(0.5, DYRT_SNART)
    assert sp >= 22.0 and "Ledtid" not in log


def test_sanker_i_forvag_fore_dyrt():
    sp, log = run(0.5, DYRT_SNART, heat_lead_minutes=60)
    assert sp == 15.0 and "Ledtid: dyrt om 15 min" in log


def test_sanker_inte_for_tidigt():
    sp, log = run(0.5, q(*([CHEAP] * 8 + [DEAR] * 4)), heat_lead_minutes=60)
    assert sp >= 22.0 and "Ledtid" not in log


def test_blipp_ger_ingen_sankning():
    sp, log = run(0.5, q(CHEAP, CHEAP, CHEAP, 1.05, CHEAP, CHEAP), heat_lead_minutes=60)
    assert sp >= 22.0 and "Ledtid" not in log


def test_golvvakten_galler_fore_dyrt():
    sp, log = run(0.5, DYRT_SNART, low2=21.2, indoor=21.6, heat_lead_minutes=60)
    assert sp >= 21.0 and "Ledtid" not in log


def test_hoger_i_forvag_fore_billigt():
    sp, log = run(2.0, BILLIGT_SNART, heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert sp > 21.0 and "Ledtid: billigt om 15 min" in log


def test_hoger_inte_for_tidigt():
    _, log = run(2.0, q(*([DEAR] * 8 + [CHEAP] * 4)), heat_lead_up_minutes=90, indoor=21.8, low2=21.8)
    assert "Ledtid" not in log


def test_varmt_hus_hojs_inte_i_forvag():
    _, log = run(2.0, BILLIGT_SNART, heat_lead_up_minutes=90, indoor=23.2, low2=23.0)
    assert "Ledtid" not in log


def test_okand_prishorisont_ger_ingen_ledtid():
    _, log = run(0.5, None, heat_lead_minutes=60, heat_lead_up_minutes=60)
    assert "Ledtid" not in log
