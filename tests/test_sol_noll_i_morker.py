"""0 W från solcellerna i mörker är ett riktigt värde, inte en fryst givare (lokal utgåva)."""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import energy_balance

TZ = ZoneInfo("Europe/Stockholm")


def test_noll_i_mörker_gryning_och_snö_är_riktigt():
    assert energy_balance.zero_solar_is_real(0.0, -20.0)
    assert energy_balance.zero_solar_is_real(0, 1.5)
    assert energy_balance.zero_solar_is_real(0.0, 30.0, snow_covered=True)


def test_fryst_givare_är_fortfarande_okänd():
    assert not energy_balance.zero_solar_is_real(0.0, 30.0)          # 0 W mitt på en ljus dag
    assert not energy_balance.zero_solar_is_real(850.0, -20.0)           # fast värde på natten
    assert not energy_balance.zero_solar_is_real(None, -20.0)
    assert not energy_balance.zero_solar_is_real(0.0, None)


def test_husets_förbrukning_blir_känd_på_natten():
    for hour, minute in ((3, 0), (9, 12), (16, 0)):
        deg = energy_balance.sun_elevation(59.6, 16.5, datetime(2026, 12, 22, hour, minute, tzinfo=TZ))
        assert energy_balance.zero_solar_is_real(0.0, deg)
    assert energy_balance.house_consumption_w(0.0, 25.0, -420.0) == 445.0


def test_solhöjden_stämmer():
    at = lambda *a: energy_balance.sun_elevation(59.6, 16.5, datetime(*a, tzinfo=TZ))
    assert abs(at(2026, 12, 22, 9, 5) - 0.6) < 1.0              # Home Assistants sol: 0,6 grader (med ljusbrytning)
    assert abs(at(2026, 6, 21, 12, 55) - 53.8) < 1.0
    assert abs(at(2026, 12, 22, 11, 52) - 7.0) < 1.0


def test_motorn_använder_regeln():
    src = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    assert "if not energy_balance.zero_solar_is_real(_raw_pv, _sun_deg, _snow):" in src
