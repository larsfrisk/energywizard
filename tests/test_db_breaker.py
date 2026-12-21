"""Databasbrytaren (2026-12-21, hus 684a1da6 belgiskt + 556484fe tjeckiskt).

Rotorsak: när databasen stod still (full disk hos det tjeckiska huset, överbelastad
HA-värd hos det belgiska) väntade varje modul i huvudloopen poolens timeout (10 s)
eller frågans tak (statement_timeout 5 min) var för sig. Loopen stod still i minuter,
elmätaren frös i datan, historiken fick hål och samma rotfel rapporterades per modul
(556484fe: ~540 PoolTimeout per modul). Fixen: en delad brytare i env_errors som efter
tre miljöfel faller direkt (DatabaseBackoff) under en växande paus, med ett provförsök
efter pausen. Anroparna behåller sina fallbacker (senast kända värden, okänt väder).
Ingen riktig databas här - felen simuleras, klockan styrs.
"""
from contextlib import contextmanager

import pytest

import env_errors


class PoolTimeout(Exception):
    pass


@pytest.fixture(autouse=True)
def _reset_breaker():
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)
    yield
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)


def _fail(n, now=1000.0):
    for _ in range(n):
        env_errors.db_failure(PoolTimeout("couldn't get a connection"), now=now)


def test_brytaren_oppnar_efter_tre_miljofel(capsys):
    assert env_errors.db_gate(now=1000.0)
    _fail(2)
    assert env_errors.db_gate(now=1000.0)              # två fel: fortfarande öppen väg
    _fail(1)
    assert not env_errors.db_gate(now=1000.0)          # tredje felet: paus, direkt fallback
    assert env_errors.db_backoff_remaining(now=1000.0) == env_errors.BREAKER_BASE_S
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out             # en varning, inget ärende per modul


def test_programfel_oppnar_inte_brytaren():
    for _ in range(5):
        env_errors.db_failure(TypeError("bugg hos anroparen"), now=1000.0)
    assert env_errors.db_gate(now=1000.0)


def test_lyckad_fraga_raknar_ner_men_nollar_inte():
    _fail(2)
    env_errors.db_success()                            # databasen svarar varannan gång...
    _fail(2)
    assert not env_errors.db_gate(now=1000.0)          # ...ska ändå öppna brytaren till slut


def test_provforsok_lyckas_stanger_brytaren():
    _fail(3)
    assert not env_errors.db_gate(now=1010.0)
    assert env_errors.db_gate(now=1031.0)              # pausen över: ett provförsök släpps igenom
    assert not env_errors.db_gate(now=1031.0)          # övriga väntar på utfallet
    env_errors.db_success()
    assert env_errors.db_gate(now=1031.0)
    assert env_errors.db_backoff_remaining(now=1031.0) == 0.0


def test_provforsok_misslyckas_ger_langre_paus():
    _fail(3)
    assert env_errors.db_gate(now=1031.0)
    env_errors.db_failure(PoolTimeout("fortfarande nere"), now=1031.0)
    assert env_errors.db_backoff_remaining(now=1031.0) == 2 * env_errors.BREAKER_BASE_S
    assert not env_errors.db_gate(now=1050.0)


def test_pausen_vaxer_till_taket():
    now = 1000.0
    _fail(3, now=now)
    for expected in (60.0, 120.0, 240.0, 300.0, 300.0):
        now += env_errors.db_backoff_remaining(now=now) + 1
        assert env_errors.db_gate(now=now)
        env_errors.db_failure(PoolTimeout("nere"), now=now)
        assert env_errors.db_backoff_remaining(now=now) == expected


def test_databasebackoff_ar_miljofel_som_grupperas():
    assert env_errors.is_env("DatabaseBackoff")
    assert env_errors.is_env_key("weather.get_weather_at: DatabaseBackoff")
    import ew_journal
    assert ew_journal.level_of("❌ Fel: DatabaseBackoff") == "varning"


def test_get_settings_behaller_senast_lasta_under_pausen(monkeypatch):
    """Aldrig fabriksvärden (25 A) mitt i drift bara för att brytaren pausar."""
    import settings
    monkeypatch.setattr(settings, "_last_settings", {"fuse_size_a": 16.0, "cheap_hours_count": 8})

    @contextmanager
    def backoff_db(timeout=None):
        raise env_errors.DatabaseBackoff("databasen svarade inte nyss")
        yield  # pragma: no cover

    monkeypatch.setattr(settings, "get_db", backoff_db)
    assert settings.get_settings()["fuse_size_a"] == 16.0


def test_weather_degraderar_med_varning_inte_fel(monkeypatch, capsys):
    import weather
    from datetime import datetime

    @contextmanager
    def backoff_db(timeout=None):
        raise env_errors.DatabaseBackoff("databasen svarade inte nyss")
        yield  # pragma: no cover

    monkeypatch.setattr(weather, "get_db", backoff_db)
    assert weather.get_weather_at(datetime(2026, 12, 21, 8, 0)) == (None, None, None, None)
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_nordpool_init_db_pooltimeout_ar_varning(monkeypatch, capsys):
    import nordpool

    @contextmanager
    def timeout_db(timeout=None):
        raise PoolTimeout("couldn't get a connection after 10.00 sec")
        yield  # pragma: no cover

    monkeypatch.setattr(nordpool, "get_db", timeout_db)
    monkeypatch.setattr(nordpool, "_init_db_done", set())
    monkeypatch.setattr(nordpool, "_init_db_retry_at", {})
    assert nordpool.init_db() is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
