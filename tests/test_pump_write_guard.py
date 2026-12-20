"""Pavan (Perth) 2026-12-19: ingen läsbar värmepump, men motorn loggade
"Sätter pumpens måltemp till 22.0°C..." varje minut för alltid."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import pump_write_guard


def test_ingen_pump_skriver_aldrig():
    g = pump_write_guard.PumpWriteGuard()
    assert g.should_attempt(220, 1000.0, has_pump=False) is False
    assert g.should_attempt(220, 999999.0, has_pump=False) is False


def test_misslyckad_skrivning_vantar_fore_omprov():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    assert g.should_attempt(220, 0.0, has_pump=True) is True
    g.record(220, False, 0.0)
    assert g.should_attempt(220, 60.0, has_pump=True) is False
    assert g.should_attempt(220, 899.0, has_pump=True) is False
    assert g.should_attempt(220, 900.0, has_pump=True) is True


def test_nytt_mal_provas_direkt_och_lyckad_nollstaller():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    g.record(220, False, 0.0)
    assert g.should_attempt(210, 60.0, has_pump=True) is True
    g.record(210, True, 60.0)
    assert g.should_attempt(220, 120.0, has_pump=True) is True

def test_lyckad_skrivning_samma_mal_upprepas_inte_varje_minut():
    # Pavan EW-FY37S: True-svar men börvärdet gick inte att läsa tillbaka,
    # så samma 15,0 °C skrevs/loggades varje minut i timmar.
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    assert g.should_attempt(150, 0.0, has_pump=True) is True
    g.record(150, True, 0.0)
    assert g.should_attempt(150, 60.0, has_pump=True) is False
    assert g.should_attempt(150, 899.0, has_pump=True) is False
    assert g.should_attempt(150, 900.0, has_pump=True) is True
    assert g.should_attempt(210, 60.0, has_pump=True) is True   # nytt mål direkt


def test_simulerad_skrivning_blockerar_inte_verklig_efter_bekraftelse():
    # #1121: drivrutinen svarar True i skuggläge. Efter att ägaren bekräftat
    # aktiv styrning ska samma mål skickas på riktigt direkt, inte vänta 15 min.
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    assert g.should_attempt(220, 0.0, has_pump=True, simulated=True) is True
    g.record(220, True, 0.0, simulated=True)
    assert g.should_attempt(220, 60.0, has_pump=True) is True
    g.record(220, True, 60.0)
    assert g.should_attempt(220, 120.0, has_pump=True) is False   # verklig upprepning stryps


def test_simulerad_upprepas_inte_varje_minut():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    g.record(220, True, 0.0, simulated=True)
    assert g.should_attempt(220, 60.0, has_pump=True, simulated=True) is False
    assert g.should_attempt(210, 60.0, has_pump=True, simulated=True) is True   # nytt mål direkt
    assert g.should_attempt(220, 900.0, has_pump=True, simulated=True) is True


def test_simulerad_nollstaller_inte_verkligt_felskydd():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    g.record(220, False, 0.0)                                   # verklig skrivning misslyckades
    g.record(220, True, 60.0, simulated=True)                   # journal i skuggläge
    assert g.should_attempt(220, 120.0, has_pump=True) is False
    assert g.should_attempt(220, 900.0, has_pump=True) is True
