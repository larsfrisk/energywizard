"""Regressionstester för #812, #814 och #815: LoopStall i settings/logger/main."""
import os
import sys
import types
from datetime import datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import settings
import logger


class _DummyConn:
    def __init__(self, rows=None, colnames=None):
        self._rows = rows or []
        self._colnames = colnames or []
        self.description = [(c,) for c in self._colnames]

    def cursor(self):
        return self

    def execute(self, *args, **kwargs):
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_815_get_db_defaults_to_bounded_pool_timeout(monkeypatch):
    seen = []

    class _FakePool:
        def connection(self, timeout=None):
            seen.append(timeout)
            return _DummyConn()

    monkeypatch.setattr(settings, "get_db_pool", lambda: _FakePool())
    with settings.get_db():
        pass
    with settings.get_db(timeout=2):
        pass
    assert seen == [settings._SETTINGS_POOL_TIMEOUT_S, 2]


def test_815_get_settings_pool_timeout_fallback(monkeypatch):
    seen_timeouts = []

    class _TimeoutCtx:
        def __init__(self, timeout):
            seen_timeouts.append(timeout)

        def __enter__(self):
            raise settings.PoolTimeout("pool exhausted")

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(settings, "_last_settings", {"cheap_hours_count": 6, "fuse_size_a": 16.0})
    monkeypatch.setattr(settings, "get_db", lambda timeout=None: _TimeoutCtx(timeout))

    res = settings.get_settings()
    assert seen_timeouts == [None]
    assert res["cheap_hours_count"] == 6
    assert res["fuse_size_a"] == 16.0


def test_814_get_ev_schedule_without_pandas_read_sql(monkeypatch):
    settings._schema_ensured.clear()
    rows = [
        ("bil1", 0, datetime(2026, 1, 1, 7, 0).time(), 85, True, False),
    ]
    cols = ["car_id", "day_of_week", "target_time", "target_soc", "enabled", "panic_mode"]

    class _SeqConn(_DummyConn):
        def __init__(self):
            super().__init__(rows=rows, colnames=cols)
            self._step = 0

        def fetchone(self):
            self._step += 1
            if self._step == 1:
                return ("testdb", "public")
            if self._step == 2:
                return (None,)
            if self._step == 3:
                return ("panic_mode",)
            return None

    class _Ctx:
        def __enter__(self):
            return _SeqConn()

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(settings, "get_db", lambda timeout=None: _Ctx())
    monkeypatch.setattr(pd, "read_sql", MagicMock(side_effect=AssertionError("read_sql should not be used")))

    sched = settings.get_ev_schedule(["bil1"])
    assert sched["bil1"][0]["enabled"] is True
    assert sched["bil1"][0]["target_time"] == "07:00"
    assert sched["bil1"][0]["target_soc"] == 85


def test_812_get_monthly_power_peaks_stale_cache_triggers_bg_refresh(monkeypatch):
    started = []

    class _FakeThread:
        def __init__(self, target=None, args=(), daemon=None, name=None):
            started.append((target, args, daemon, name))

        def start(self):
            pass

    monkeypatch.setattr(logger, "_cached_monthly_peaks", {"bas_p1": 4.2, "bas_p2": 3.1, "hog_p1": 5.0, "hog_p2": 4.0})
    monkeypatch.setattr(logger, "_cached_monthly_peaks_time", datetime(2020, 1, 1, 0, 0, tzinfo=logger._local_tz()))
    monkeypatch.setattr(logger, "_monthly_peaks_refresh_inflight", False)
    monkeypatch.setattr(logger.threading, "Thread", _FakeThread)
    monkeypatch.setattr(logger, "_compute_monthly_power_peaks", MagicMock(side_effect=AssertionError("must not block caller")))

    res = logger.get_monthly_power_peaks()
    assert res["bas_p1"] == 4.2
    assert len(started) == 1
    assert started[0][3] == "ew-monthly-peaks"
