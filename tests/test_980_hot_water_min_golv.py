"""#980: komfortgränsens lägsta varmvatten (hot_water_min) är golv i motorns
varmvattenplanering, inte bara sparat/visat i verifieringen.

Målvärdet i gpm är stopp och start = mål - 5 (water_setpoints.plan), så golvet
för målet är hot_water_min + 5. Dyrt läge (normal - 10), ML-startvärdet och
failsafen hålls över golvet; peak shaving stryper inte varmvatten under
golvet. Bortaläget (användarens uttryckliga val) stänger ändå varmvattnet.
Utan satt gräns är planeringen exakt som förut.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.join(ROOT, "smartbox"))

from test_heat_feedback import NOW


def _eval(**extra):
    from gpm import GlobalPriorityManager
    base = {"now": NOW, "car_ids": [], "indoor_temp": 21.0, "indoor_min": 19.0,
            "indoor_max": 22.0, "temp_cheap": 22.0, "temp_expensive": 20.0,
            "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1,
            "outdoor_avg_5d": 2.0, "heat_stop_outdoor": 17.0, "water_temp": 50.0,
            "water_target_normal": 50.0, "hw_profile": {}}
    return GlobalPriorityManager().evaluate({**base, **extra})


def test_utan_grans_som_forut():
    assert _eval()["water_target_temp"] == 40.0          # dyrt: normal 50 - 10
    assert _eval(hw_ml="på")["water_target_temp"] == 35.0  # ML-start 30


def test_dyrt_lage_halls_over_golvet():
    a = _eval(hot_water_min=45.0)
    assert a["water_target_temp"] == 50.0                # start 45 = golvet, inte 35
    assert _eval(hot_water_min=40.0)["water_target_temp"] == 45.0


def test_ml_start_höjs_till_golvet():
    a = _eval(hw_ml="på", hot_water_min=45.0)
    assert a["water_target_temp"] == 50.0
    assert any("komfortgolvet" in l for l in a["log"])


def test_failsafe_vid_golvet_inte_38():
    a = _eval(hot_water_min=45.0, water_temp=44.0)       # över gamla 38, under golvet
    assert a["water_target_temp"] == 50.0 and a["pump_run_water"] is True
    assert any("VV-FAILSAFE" in l and "komfortgolvet" in l for l in a["log"])
    # Utan gräns: 44 °C är ingen failsafe.
    assert not any("VV-FAILSAFE" in l for l in _eval(water_temp=44.0)["log"])


def test_bortalage_stanger_anda_varmvattnet():
    a = _eval(hot_water_min=45.0, water_temp=40.0, away_mode_active=True)
    assert a["water_target_temp"] == 10.0 and a["pump_run_water"] is False


def test_peak_stryper_inte_under_golvet():
    peak = {"peak_shaving_enabled": True, "consumed_kwh_this_hour": 9.0,
            "current_target_limit": 5.0, "predicted_base_load_kw": 0.0,
            "avg_net_w": 3000.0, "grid_net_w": 3000.0}
    under = _eval(hot_water_min=45.0, water_temp=44.0, **peak)
    assert under["water_target_temp"] == 50.0            # failsafens mål står kvar
    assert any("Varmvattnet undantas" in l for l in under["log"])
    over = _eval(hot_water_min=45.0, water_temp=50.0, **peak)
    assert over["water_target_temp"] == 10.0             # över golvet stryps som förut


def test_main_skickar_gransen_till_motorn():
    src = open(os.path.join(ROOT, "smartbox", "main.py"), encoding="utf-8").read()
    assert "'hot_water_min': (_ew_settings.get(\"comfort_limits\") or {}).get(\"hot_water_min\")" in src
