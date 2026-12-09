"""Export ur batteriet är inte solöverskott (gpm startade värmepump, varmvatten och bil på batteriets el)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
from solar_net import solar_attributed_net as f


def test_ren_batteriexport_ger_inget_soloverskott():
    # 2026-12-09: export 8154 W, batteriet laddade ur 8578 W, solen 1500 W
    assert f(-8154, -8578, 1500) == 0


def test_sol_och_batteri_ihop_raknar_bara_solen():
    assert f(-7000, -5000, 3000) == -2000       # 7 kW ut, 5 kW ur batteriet: 2 kW är sol
    assert f(-9000, -2000, 3000) == -3000       # solens andel kan inte överstiga produktionen


def test_okand_eller_noll_produktion_kapar_inte():
    assert f(-7000, -5000, None) == -2000
    assert f(-7000, -5000, 0) == -2000


def test_oforandrat_utan_urladdning_eller_export():
    assert f(-3000, 0, 4000) == -3000           # ren sol
    assert f(-3000, 1500, 4000) == -3000        # batteriet laddar
    assert f(-3000, None, 4000) == -3000
    assert f(800, -5000, 0) == 800              # import: peak-regler ser verkligt nät
    assert f(0, -5000, 0) == 0


def test_dalig_indata_ger_orort_varde():
    assert f(None, -5000, 1000) is None
    assert f("x", -5000, 1000) == "x"
