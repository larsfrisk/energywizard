"""Laddeffekten provas upp stegvis (smartbox/charge_probe.py): en gång per kvart tills effekten i configen, säkringen eller
batteriet själv stoppar. Bryter slingan där den inlärda effekten bara speglar EnergyWizards egen beställning."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from battery_learning import planning_kw, probe_target_kw
from charge_probe import ChargeProbe, QUARTER_S

Q = QUARTER_S


def _charge(power_w, rule="plan"):
    return {"intent": "charge", "power_w": power_w, "rule": rule}


def _run(p, quarter, power_w, measured_w, **kw):
    kw.setdefault("soc", 30.0)
    kw.setdefault("since_s", 600)
    return p.advance(quarter * Q, _charge(power_w, kw.pop("rule", "plan")), measured_w, kw.pop("soc"), kw.pop("target", 10.0), **kw)


def test_hojer_ett_steg_per_kvart_tills_malet():
    p, cmd, seen = ChargeProbe(), 3190.0, []
    for q in range(1, 12):
        lvl = _run(p, q, cmd, cmd * 0.98)
        seen.append(lvl)
        cmd = (lvl or cmd / 1000.0) * 1000.0     # nästa kvart beställs den nya nivån och batteriet följer
    assert seen[0] == 4.19 and seen[1] == 5.19 and seen[5] == 9.19
    assert seen[6] == 10.0 and seen[-1] == 10.0     # stannar vid målet, aldrig över


def test_flera_anrop_i_samma_kvart_ger_ett_steg():
    p = ChargeProbe()
    first = _run(p, 5, 3190.0, 3300.0)
    again = _run(p, 5, 3190.0, 3300.0)
    assert first == again == 4.19


def test_samma_nivå_tills_batteriet_visat_att_det_foljer():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0, since_s=60) is None        # beställningen har just skrivits
    assert _run(p, 2, 3190.0, None) is None                      # ingen mätning
    assert _run(p, 3, 3190.0, 3300.0) == 4.19


def test_sakringstaket_stoppar_provningen():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0) == 4.19
    assert _run(p, 2, 2500.0, 2500.0, rule="fuse_cap") == 4.19          # kapad av säkringen: ingen höjning
    assert p.note == "säkringen sätter taket"
    assert _run(p, 3, 2500.0, 2500.0, rule="fuse_cap") == 4.19


def test_planen_kapar_sjalv_effekten_mot_sakringen():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0) == 4.19
    assert _run(p, 2, 3600.0, 3600.0) == 4.19      # planens effekt (grid_limit_kw) lägre än provad nivå: höj inte


def test_batteriet_foljer_inte_satter_tak_vid_det_det_visade():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3200.0) == 4.19
    assert _run(p, 2, 4190.0, 4100.0) == 5.19
    assert _run(p, 3, 5190.0, 3000.0) == 3.0 and p.ceiling_kw == 3.0     # beställde 5,2 men fick 3,0
    assert _run(p, 4, 3000.0, 3000.0) == 3.0                              # och höjs inte igen förrän glömt


def test_ingen_provning_nara_laddtaket():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 1500.0, soc=90.0, max_soc=100.0) is None    # laddningen avtar av sig själv


def test_glommer_nivan_efter_tolv_timmar_utan_laddning():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0) == 4.19
    for q in range(2, 50):
        assert p.advance(q * Q, {"intent": "auto", "power_w": None, "rule": "plan"}, 0.0, 50.0, 10.0) is not False
    assert p.level() is None and p.ceiling_kw is None


def test_av_med_steg_noll_och_utan_mal():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0, step_kw=0.0) is None
    assert p.advance(2 * Q, _charge(3190.0), 3300.0, 30.0, None) is None


def test_tillgangligt_fran_bms_begransar():
    p = ChargeProbe()
    assert _run(p, 1, 3190.0, 3300.0, available_charge_w=3600.0) == 3.6


def test_planning_kw_tar_provad_effekt_over_inlard_men_aldrig_over_taket():
    cfg = {"max_power_w": 10000.0, "charge_kw": 3.19}
    assert planning_kw(cfg, "charge") == 3.19
    assert planning_kw({**cfg, "charge_probe_w": 6000.0}, "charge") == 6.0
    assert planning_kw({**cfg, "charge_probe_w": 2000.0}, "charge") == 3.19      # provningen sänker aldrig
    assert planning_kw({**cfg, "charge_probe_w": 6000.0, "max_charge_w": 5000.0}, "charge") == 5.0
    assert planning_kw({**cfg, "charge_probe_w": 6000.0}, "discharge") == 10.0   # bara laddning


def test_mal_ar_max_charge_w_annars_max_power_w():
    assert probe_target_kw({"max_power_w": 10000.0}) == 10.0
    assert probe_target_kw({"max_power_w": 10000.0, "max_charge_w": 6000.0}) == 6.0
    assert probe_target_kw({}) == 5.0
