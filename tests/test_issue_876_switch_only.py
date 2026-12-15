"""#876: switch-only-laddare (bara på/av, ingen strömgräns) får bara starta när full
ström ryms inom säkringstaket, eller med egen lastbalansering (strömtång) och nätgräns
minst 1 A under huvudsäkringen. FTW-modellen."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import fuse_guard
import house_config


def test_full_strom_ryms_inte_i_taket_blockerar():
    # 16 A-laddare, tak 8 A: det gamla beteendet slog på och drog 16 A.
    assert fuse_guard.switch_only_decision(16, 8) == (False, "full_current_exceeds_cap")


def test_full_strom_ryms_exakt_tillater():
    assert fuse_guard.switch_only_decision(16, 16) == (True, "fits")
    assert fuse_guard.switch_only_decision(16, 25) == (True, "fits")


def test_okant_tak_ar_inte_ledigt():
    assert fuse_guard.switch_only_decision(16, None)[0] is False
    assert fuse_guard.switch_only_decision(None, 25)[0] is False
    assert fuse_guard.switch_only_decision(0, 25)[0] is False


def test_egen_lastbalansering_med_natgrans_under_sakringen_tillater():
    # Zappi med CT-klämma: nätgräns 24 A, huvudsäkring 25 A - laddaren stryper själv.
    assert fuse_guard.switch_only_decision(16, 8, own_load_balancing=True,
                                           grid_limit_a=24, fuse_a=25) == (True, "own_load_balancing")


def test_egen_lastbalansering_utan_giltig_natgrans_racker_inte():
    for grid in (None, 25, 32, 0, "x"):
        allowed, why = fuse_guard.switch_only_decision(16, 8, own_load_balancing=True,
                                                       grid_limit_a=grid, fuse_a=25)
        assert allowed is False and why == "own_load_balancing_invalid", grid


def _drv(charger):
    cfg = {"evs": [{"id": "bil1", "charger": {"id": "zappi", "driver": "generic", **charger}}]}
    return house_config.build_physical_charger_drivers(cfg)["zappi"]


def test_generisk_laddare_utan_stromgrans_ar_switch_only():
    # Attributen sätts av house_config: smartbox/drivers/ är vendored (release-manifest).
    drv = _drv({"entities": {"switch": "switch.zappi", "status": "sensor.zappi"}})
    assert drv.switch_only is True
    assert drv.own_load_balancing is False and drv.grid_limit_a is None


def test_generisk_laddare_med_number_eller_tjanst_kan_strypa():
    assert _drv({"entities": {"switch": "switch.a", "current_limit": "number.a"}}).switch_only is False
    svc = {"service": "chargeamps.set_max_current", "field": "max_current"}
    assert _drv({"entities": {"switch": "switch.a"}, "current_limit_service": svc}).switch_only is False
    # Ogiltig tjänst = ingen strypning = switch-only.
    assert _drv({"entities": {"switch": "switch.a"},
                 "current_limit_service": {"service": "felaktig"}}).switch_only is True


def test_installationen_anger_egen_lastbalansering():
    drv = _drv({"max_a": 16, "own_load_balancing": {"grid_limit_a": 24},
                "entities": {"switch": "switch.zappi"}})
    assert drv.switch_only is True
    assert drv.own_load_balancing is True and drv.grid_limit_a == 24.0

    drv2 = _drv({"own_load_balancing": True, "grid_limit_a": 20,
                 "entities": {"switch": "switch.zappi"}})
    assert drv2.own_load_balancing is True and drv2.grid_limit_a == 20.0


def test_andra_bilens_andel_raknas_bort_fran_taket():
    # Tak totalt 25 A, andra bilen laddar 16 A -> 9 A kvar, full 16 A ryms inte.
    avail = 25 - 16
    assert fuse_guard.switch_only_decision(16, avail)[0] is False
    # Andra bilen klar: hela taket ledigt.
    assert fuse_guard.switch_only_decision(16, 25)[0] is True
