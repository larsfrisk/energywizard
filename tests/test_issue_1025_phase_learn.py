"""#1025: laddfasen mäts ur huvudmätarens fasströmmar, bara som förslag."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import phase_learn as pl


def _rows(on_phase_add, n=40):
    idle = [(3.0, 4.0, 2.5, 0.0)] * n
    charging = [(3.0 + on_phase_add[0], 4.0 + on_phase_add[1], 2.5 + on_phase_add[2], 3.3)] * n
    return idle + charging


def test_one_phase_kia_on_l2():
    r = pl.analyze(_rows((0.3, 14.3, 0.2)))
    assert r["phases"] == 1 and r["on"] == ["L2"] and r["power_kw"] == 3.3


def test_three_phase_charger():
    r = pl.analyze(_rows((15.8, 16.1, 15.9)))
    assert r["phases"] == 3 and r["on"] == ["L1", "L2", "L3"]


def test_too_little_data_or_no_signal_gives_nothing():
    assert pl.analyze(_rows((0.3, 14.3, 0.2), n=5)) is None
    assert pl.analyze(_rows((0.5, 0.4, 0.6))) is None
    assert pl.analyze([("x", None, 1, 2)]) is None


def test_web_only_suggests():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    seg = app[app.index('"/api/house-config/charger-phases-learned"'):app.index('@app.post("/api/house-config/car-phases")')]
    assert "open(" not in seg and "ew_settings.update" not in seg
