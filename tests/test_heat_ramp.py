"""Rampen uppåt i Prio 5b (2026-11-30): efter ett djupt glid hoppade börvärdet direkt till golvet+1 och gradminuterna rasade, elpatronen
gick in. Nu höjs börvärdet högst heat_ramp_step per heat_ramp_minutes, nedåt direkt, under golvet 2 °C per steg och
under komfortgränsen (indoor_min + 0,5) ingen ramp."""
import os
import sys
from datetime import datetime, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager

T0 = datetime(2026, 11, 30, 15, 0)


def step(gpm, minutes, low2, **kw):
    st = {"now": T0 + timedelta(minutes=minutes), "car_ids": [], "indoor_temp": max(low2, 21.5), "indoor_low2": low2, "indoor_min": 19.0, "indoor_max": 23.5,
          "temp_cheap": 22.0, "temp_expensive": 21.0, "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1,
          "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0, "heat_feedback": "på", "heat_feedback_min_sp": 15.0, "heat_feedback_max_sp": 25.0,
          "heat_ramp_minutes": 15, "heat_ramp_step": 1.0, **kw}
    return gpm.evaluate(st)["pump_target_temp"]


def coasted():
    g = GlobalPriorityManager()
    assert step(g, 0, 22.5) == 15.0          # varmt hus, dyr el: glid till minimivärdet
    return g


def test_hoppet_15_till_22_blir_en_ramp():
    g = coasted()
    assert step(g, 5, 21.2) == 15.0          # nära golvet: vill till 22, men rampen håller kvar
    assert step(g, 10, 21.2) == 15.0
    assert step(g, 15, 21.2) == 16.0         # +1 efter 15 min
    assert step(g, 20, 21.2) == 16.0
    assert step(g, 30, 21.2) == 17.0
    assert step(g, 45, 21.2) == 18.0


def test_ramp_stannar_vid_malet():
    g = coasted()
    seen = [step(g, m, 21.2) for m in range(15, 15 * 12, 15)]
    assert seen[0] == 16.0 and max(seen) == 22.0 and seen[-1] == 22.0 and all(b - a <= 1.0 for a, b in zip(seen, seen[1:]))


def test_under_golvet_rampar_snabbare():
    # 30 nov: givare kom tillbaka med ~19,9 °C (golvet 21, minimum 19): förut 15 -> 22 direkt och elpatronen gick in
    g = coasted()
    assert step(g, 5, 20.0) == 15.0
    assert step(g, 15, 20.0) == 17.0          # +2 per 15 min under golvet
    assert step(g, 30, 20.0) == 19.0
    assert step(g, 45, 20.0) == 21.0
    assert step(g, 60, 20.0) == 22.0


def test_under_golvet_egen_steglangd():
    g = coasted()
    assert step(g, 15, 20.0, heat_ramp_step_cold=3.0) == 18.0


def test_kallt_inne_gar_komforten_fore_rampen():
    g = coasted()
    assert step(g, 5, 19.4) == 22.0           # under komfortgränsen (indoor_min 19 + 0,5): direkt som förut


def test_komfortgrans_over_golvet_galler_golvet_som_forut():
    g = coasted()
    assert step(g, 5, 20.8, indoor_min=20.6) == 22.0   # indoor_min + 0,5 = 21,1 över golvet 21: ingen ramp under golvet


def test_loggen_forklarar_rampen_under_golvet():
    g = coasted()
    st = {"now": T0 + timedelta(minutes=15), "car_ids": [], "indoor_temp": 21.5, "indoor_low2": 20.0, "indoor_min": 19.0, "indoor_max": 23.5, "temp_cheap": 22.0,
          "temp_expensive": 21.0, "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1, "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0,
          "heat_feedback": "på", "heat_feedback_min_sp": 15.0, "heat_feedback_max_sp": 25.0, "heat_ramp_minutes": 15}
    log = [l for l in g.evaluate(st)["log"] if "Prio 5b" in l]
    assert log and "höjs högst 2 °C per 15 min (nu 17.0 °C på väg mot 22.0 °C, under golvet men över komfortgränsen 19.5 °C)" in log[0]


def test_nedat_direkt_och_efter_sankning_borjar_om_fran_nya_nivan():
    g = coasted()
    assert step(g, 15, 21.2) == 16.0
    assert step(g, 20, 22.5) == 15.0          # huset varmt igen: ner direkt
    assert step(g, 25, 21.2) == 15.0          # och rampen börjar om (kom nyss ner)
    assert step(g, 35, 21.2) == 16.0


def test_utan_inställning_som_förut():
    g = GlobalPriorityManager()
    assert step(g, 0, 22.5, heat_ramp_minutes=None) == 15.0
    assert step(g, 5, 21.2, heat_ramp_minutes=None) == 22.0
    g = GlobalPriorityManager()
    assert step(g, 0, 22.5, heat_ramp_minutes=0) == 15.0 and step(g, 5, 21.2, heat_ramp_minutes=0) == 22.0


def test_ny_motor_utgar_fran_pumpens_nuvarande_borvarde():
    g = GlobalPriorityManager()                # omstart mitt i glidet: pumpen står på 15
    assert step(g, 0, 21.2, pump_setpoint=15.0) == 16.0
    assert step(g, 5, 21.2, pump_setpoint=16.0) == 16.0


def test_tillstandet_foljer_med_till_planeringens_process():
    g = coasted()
    step(g, 15, 21.2)
    snap = g.export_state()
    assert snap["fb_ramp_sp"] == 16.0
    h = GlobalPriorityManager()
    h.import_state(snap)
    assert step(h, 20, 21.2) == step(g, 20, 21.2) == 16.0 and step(h, 30, 21.2) == step(g, 30, 21.2) == 17.0


def test_loggen_forklarar_rampen():
    g = coasted()
    st = {"now": T0 + timedelta(minutes=5), "car_ids": [], "indoor_temp": 21.5, "indoor_low2": 21.2, "indoor_min": 19.0, "indoor_max": 23.5, "temp_cheap": 22.0,
          "temp_expensive": 21.0, "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1, "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0,
          "heat_feedback": "på", "heat_feedback_min_sp": 15.0, "heat_feedback_max_sp": 25.0, "heat_ramp_minutes": 15}
    log = [l for l in g.evaluate(st)["log"] if "Prio 5b" in l]
    assert log and "Rampen: börvärdet höjs högst 1 °C per 15 min (nu 15.0 °C på väg mot 22.0 °C)" in log[0]
