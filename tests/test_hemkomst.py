"""Hemkomstdatum för bortaläget: starten räknas med husmodellen, en start gäller till hemkomsten, och datumet städas."""
import ast
import os
import sys
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import away_return
import i18n_py
from gpm import GlobalPriorityManager

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=TZ)
# Trögt hus: en tidskonstant på drygt fyra dygn och värme som märks efter flera timmar.
MODEL = {"ok": True, "g": [0.005, 0.01, 0.015], "b": 0.01, "k": 0.0, "s": 0.0, "d": 0.03, "curve": [4.9, 2.9, 2.4]}


def test_ett_kallare_hus_borjar_varmas_tidigare():
    hours = [away_return.heatup_hours(t, 20.0, 0.0, MODEL, 3.0) for t in (19.5, 18.0, 16.0)]
    assert hours == sorted(hours) and hours[0] < hours[-1] < away_return.MAX_H
    assert away_return.heatup_hours(20.5, 20.0, 0.0, MODEL, 3.0) == away_return.MARGIN_H


def test_kallare_ute_tar_langre_tid():
    assert away_return.heatup_hours(17, 20, -10, MODEL, 3.0) > away_return.heatup_hours(17, 20, 5, MODEL, 3.0)


def test_utan_modell_raknas_forsiktigt_och_med_tak():
    assert away_return.heatup_hours(17, 20) == pytest.approx(30 * 1.25 + 6)
    assert away_return.heatup_hours(None, 20) == pytest.approx(50 * 1.25 + 6)
    weak = dict(MODEL, g=[0.0, 0.0, 0.0])
    assert away_return.heatup_hours(15, 20, -10, weak, 3.0) == away_return.MAX_H


def test_borvardet_foljer_huset_upp():
    assert away_return.setpoint(15.2, 20.0) == 16.7
    assert away_return.setpoint(19.4, 20.0) == 20.0
    assert away_return.setpoint(12.0, 20.0) == 16.5
    assert away_return.setpoint(None, 20.0) == 20.0


def test_datum_fran_webben():
    assert away_return.parse("2027-01-03T16:00", NOW, TZ) == datetime(2027, 1, 3, 16, tzinfo=TZ)
    assert away_return.parse(None, NOW, TZ) is None and away_return.parse("", NOW, TZ) is None
    for bad in ("2026-12-23T11:00", "2028-01-03T16:00", "snart", 5):
        with pytest.raises(ValueError) as e:
            away_return.parse(bad, NOW, TZ)
        assert i18n_py.tr(str(e.value), "en") != str(e.value)


def test_det_som_visas():
    at = datetime(2027, 1, 3, 16, tzinfo=TZ)
    cfg = {"away_mode_enabled": True, "away_return_date": at.astimezone(ZoneInfo("UTC"))}
    ov = {away_return.START_AT: f"{away_return.key(at)}|2027-01-01T10:00:00+01:00"}
    assert away_return.shown(cfg, ov, TZ, NOW) == {"away_return": "2027-01-03T16:00", "away_start": "2027-01-01T10:00", "away_recovering": False}
    ov[away_return.STARTED] = away_return.key(at)
    assert away_return.shown(cfg, ov, TZ, NOW)["away_recovering"] is True
    assert away_return.shown(cfg, ov, TZ, at + timedelta(hours=1))["away_return"] is None
    other = dict(cfg, away_return_date=at + timedelta(days=1))           # nytt datum: den gamla starten gäller inte
    assert away_return.shown(other, ov, TZ, NOW)["away_start"] is None and not away_return.shown(other, ov, TZ, NOW)["away_recovering"]


@pytest.fixture
def motor():
    """main.py kör huvudloopen vid import. Därför körs de två verkliga funktionerna ur filen med låtsade grannar."""
    saved, sent, sql = {}, [], []

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, q, *a): sql.append(q)
        def cursor(self): return self
        def commit(self): pass
    path = os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_away_outdoor", "_evaluate_away_recovery")]
    m = SimpleNamespace(
        logger=SimpleNamespace(set_override=saved.__setitem__, get_db=Cur), time=time, timedelta=timedelta, away_return=away_return,
        notifier=SimpleNamespace(notify_away_recovery_started=lambda *a: sent.append(a)), homeassistant=None,
        nordpool=SimpleNamespace(forecast_price_at=lambda t: (None, None)),
        weather=SimpleNamespace(get_weather_at=lambda t: (None, None, None, None)), _local_tz=lambda: TZ,
        lokal_mpc_run=SimpleNamespace(_learned={"at": NOW, "model": MODEL, "max_kw": 3.0}, enabled=lambda: True),
        last_away_recovery_notified=None, _process_started=time.monotonic(), _saved=saved, _sent=sent, _sql=sql)
    exec(compile(tree, path, "exec"), m.__dict__)
    return m


def _step(m, now, indoor, at, overrides):
    return m._evaluate_away_recovery(now, {"temp_cheap": 20.0}, True, at, indoor, 0.0, 2.0, overrides)


def test_vantar_startar_och_haller_i(motor):
    at, ov = NOW + timedelta(days=11), {}
    assert _step(motor, NOW, 17.0, at, ov) == (False, True)
    assert motor._saved[away_return.START_AT].startswith(away_return.key(at)) and not motor._sent
    late = at - timedelta(hours=8)
    assert _step(motor, late, 17.0, at, ov) == (True, True)
    assert len(motor._sent) == 1
    # Huset är varmt en stund senare: uppvärmningen släpper inte, inte heller efter en omstart (läget ligger i databasen).
    assert _step(motor, late + timedelta(minutes=1), 20.5, at, dict(motor._saved)) == (True, True)
    assert len(motor._sent) == 1


def test_vid_hemkomst_stangs_laget_av_och_datumet_tas_bort(motor):
    assert _step(motor, NOW, 20.0, NOW - timedelta(minutes=1), {}) == (False, False)
    assert any("away_mode_enabled = FALSE" in q and "away_return_date = NULL" in q for q in motor._sql)


def test_vantar_pa_husmodellen_efter_omstart(motor):
    motor.lokal_mpc_run._learned = {"at": None}
    assert _step(motor, NOW, 16.0, NOW + timedelta(hours=20), {}) == (False, True)
    motor._process_started -= 3600
    assert _step(motor, NOW, 16.0, NOW + timedelta(hours=20), {}) == (True, True)


def test_billigare_timme_strax_fore_valjs(motor):
    at = NOW + timedelta(days=2)
    start = at - timedelta(hours=away_return.heatup_hours(19.0, 20.0, 0.0, MODEL, 3.0, 2.0))
    motor.nordpool.forecast_price_at = lambda t: (0.5 if t <= start - timedelta(hours=3) else 1.0, None)
    assert _step(motor, start - timedelta(hours=3), 19.0, at, {}) == (True, True)
    motor._saved.clear()
    motor.nordpool.forecast_price_at = lambda t: (1.0, None)
    assert _step(motor, start - timedelta(hours=3), 19.0, at, {}) == (False, True)


def test_motorn_anvander_borvardet_under_uppvarmningen():
    def target(**kw):
        g = GlobalPriorityManager()
        return g.evaluate({"now": NOW, "last_heartbeat": NOW, "current_price": 1.0, "indoor_temp": 16.0, "outdoor_temp": 0.0,
                           "temp_cheap": 20.0, "temp_expensive": 18.0, "away_mode_active": True, "peak_shaving_enabled": False, **kw})["pump_target_temp"]
    assert target() == 15.0
    assert target(away_recovering=True, away_recovery_sp=17.5) == 17.5
    assert target(away_recovering=True) == 20.0


def test_notisen_ar_oversatt():
    msg = "Uppvärmningen har börjat, så att huset är varmt till 2027-01-03 16:00. Bortaläget stängs av då."
    assert "2027-01-03 16:00" in i18n_py.tr(msg, "en") and "Warm-up has started" in i18n_py.tr(msg, "en")
