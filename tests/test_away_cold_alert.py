"""Notisen "Kallt inomhus!" ska följa bortaläget: huset får svalna till 15 °C utan larm."""
import re
import sys
from pathlib import Path

SMARTBOX = Path(__file__).resolve().parents[1] / "smartbox"
sys.path.insert(0, str(SMARTBOX))
import away_plan


def test_hemma_larmar_under_18():
    assert away_plan.cold_alert_floor(False) == 18.0


def test_borta_larmar_forst_en_grad_under_bortalagets_borvarde():
    floor = away_plan.cold_alert_floor(True)
    assert floor == away_plan.AWAY_C - 1.0 == 14.0
    assert not 16.2 < floor          # Lars hus 2026-12-25: notis vid 17,7 °C och lägst 16,2 °C fast Borta var på
    assert 13.9 < floor              # ett riktigt värmebortfall larmar fortfarande


def test_bortalagets_borvarde_ar_samma_i_styrningen():
    from gpm import GlobalPriorityManager
    from datetime import datetime
    a = GlobalPriorityManager().evaluate({
        "now": datetime(2026, 12, 25, 9, 0), "car_ids": [], "indoor_temp": 17.7, "indoor_min": 19.0, "indoor_max": 22.5,
        "temp_cheap": 22.0, "temp_expensive": 20.0, "current_price": 0.2, "dynamic_limit": 1.0, "hysteresis": 0.1,
        "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0, "away_mode_active": True})
    assert a["pump_target_temp"] == away_plan.AWAY_C


def test_motorn_anvander_gransen_bade_for_larm_och_aterstallning():
    src = (SMARTBOX / "main.py").read_text(encoding="utf-8")
    block = src[src.index("SÄKERHETSLARM: Kallt inomhus"):src.index("Badtillfällen (spa_bath_learn.py)")]
    assert "away_plan.cold_alert_floor(away_mode_enabled)" in block
    assert len(re.findall(r"_cold_floor\b", block)) == 4
    assert "INDOOR_COLD_ALERT_C" not in src
