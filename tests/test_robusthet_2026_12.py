"""Robusthetsgenomgången 2026-12-18: källkontroller för motorns delar som bara går att nå i huvudloopen."""
from pathlib import Path

MAIN = (Path(__file__).resolve().parents[1] / "smartbox/main.py").read_text(encoding="utf-8")


def test_kontaktvakten_kors_i_loopen_och_aviserar_med_kategori():
    assert "_contact_watch.update(house_cfg, homeassistant.states_snapshot(fetch=False), now)" in MAIN
    assert "notifier.send_emil(_ct, _cm, key=_ck)" in MAIN


def test_klimatschemat_raknar_okand_position_som_hemma():
    assert "_dist = 0.0 if (_lat is None or _lon is None) else calc_distance(" in MAIN


def test_pausa_slapps_bara_pa_overgangen_i_till_ur():
    body = MAIN.split("def _release_hold_on_unplug")[1].split("def _process_charge_now_timeouts")[0]
    assert "if was and not now_conn" in body and 'logger.set_override(f"{_c}_hold", "off")' in body
    assert "_release_hold_on_unplug(all_overrides)" in MAIN


def test_sommarstrategibyte_aterstaller_bara_det_ew_satt():
    assert 'summer_strategy != "hot_water" and pump_operating_mode_from_pump == 4 and last_sent_operating_mode == 4' in MAIN
    assert 'summer_strategy != "heat_stop" and _saved_ws not in ("auto", "")' in MAIN


def test_sigterm_slapper_solgransen_men_inte_spa_eller_laddbox():
    body = MAIN.split("def _on_sigterm")[1].split("signal.signal(signal.SIGTERM")[0]
    assert "solar_driver.set_export_limit_pct(100)" in body
    assert "set_spa" not in body and "set_limit_a" not in body
