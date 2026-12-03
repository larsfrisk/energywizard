"""Hemma/Borta (#557): samma bortaläge som motorn redan läser, utan att gissa en hemkomsttid."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import away_mode

SWE = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 3, 18, 0, tzinfo=SWE)


def test_hemma_och_borta():
    assert away_mode.enabled_of("Borta") is True and away_mode.enabled_of("hemma") is False
    assert away_mode.enabled_of(True) is True and away_mode.enabled_of(False) is False
    assert away_mode.enabled_of("Köp en resa") is None
    assert away_mode.choice(True) == "Borta" and away_mode.choice(False) == "Hemma"


def test_hemkomst_maste_ligga_framat_och_inom_60_dygn():
    assert away_mode.parse_return("", NOW) is None and away_mode.parse_return(None, NOW) is None
    back = away_mode.parse_return("2026-12-10T18:00", NOW)
    assert back.tzinfo is not None and back.astimezone(SWE).hour == 18
    aware = away_mode.parse_return("2026-12-10T17:00:00+00:00", NOW)
    assert aware.astimezone(SWE).hour == 18
    for raw in ("2026-12-03T18:00", "2026-12-01T08:00", "inte en tid", NOW + timedelta(days=61)):
        try:
            away_mode.parse_return(raw, NOW)
        except ValueError:
            continue
        raise AssertionError(raw)


def test_hemma_slacker_tiden_och_borta_behaller_den():
    saved = NOW + timedelta(days=4)
    assert away_mode.transition("Hemma", saved) == (False, None)
    assert away_mode.transition("Borta", saved) == (True, saved)          # knappen i HA skriver inte över tiden
    new = NOW + timedelta(days=2)
    assert away_mode.transition("borta", saved, new) == (True, new)
    assert away_mode.transition("borta", saved, None) == (True, None)     # uttryckligen utan tid
    assert away_mode.transition("annat", saved) is None


def test_orsak_nar_frostskyddet_inte_kan_skickas():
    assert away_mode.block_reason(away=False, shadow=True, manual=True) == ""
    assert "manuellt" in away_mode.block_reason(away=True, shadow=False, manual=True)
    assert "Skuggläge" in away_mode.block_reason(away=True, shadow=True, manual=False)
    both = away_mode.block_reason(away=True, shadow=True, manual=True)
    assert "manuellt" in both and "Skuggläge" in both


def test_loggen_sager_vad_som_hander():
    assert "planen" in away_mode.journal(False, NOW)
    assert "15 °C" in away_mode.journal(True, None)
    assert "2026-12-10 18:00" in away_mode.journal(True, datetime(2026, 12, 10, 17, tzinfo=ZoneInfo("UTC")))
