"""Köpkostnad och säljpris i Dygnet timme för timme (lokal utgåva)."""
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import electricity_support
import nordpool
import timeline

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 22, 8, 10, tzinfo=TZ)
COST = {"country": "SE", "area": "SE3", "vat_pct": 25.0, "buy_extra": 0.90, "sell_extra": 0.08, "sell_extra_base": 0.08,
        "sell_extra_schedule": [], "sell_factor": 1.0, "sell_negative_factor": 1.0, "buy_mode": "spot", "sell_mode": "spot",
        "buy_fixed": None, "sell_fixed": None, "sell_vat": False, "timezone": "Europe/Stockholm", "hdo_entity": "",
        "tou_extra": 0.30, "tou_hours": (6, 22), "tou_months": (11, 3), "tou_weekdays": True,
        "distribution_nt": None, "distribution_vt": None}


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    timeline._support_cache.clear()
    monkeypatch.setattr(nordpool, "cost_settings", lambda: dict(COST))
    monkeypatch.setattr(nordpool, "prices_include_vat", lambda: False)
    monkeypatch.setattr(electricity_support, "discount_kr_per_kwh",
                        lambda conn, m: {12: 0.26, 11: 0.31}.get(m.month, 0.0))


def _d(*rows):
    return {"hours": [t.isoformat() for t, _p in rows], "price": [p for _t, p in rows]}


def test_köp_har_moms_avgifter_och_tidstariff_och_sälj_har_nätnytta():
    d = timeline.add_costs(_d((NOW.replace(hour=8, minute=0), 2.0), (NOW.replace(hour=23, minute=0), 1.0)), None, NOW, False)
    assert d["buy_cost"] == [pytest.approx(2.5 + 0.9 + 0.3), pytest.approx(1.25 + 0.9)]
    assert d["sell_income"] == [pytest.approx(2.08), pytest.approx(1.08)]
    assert d["support_kr_per_kwh"] is None


def test_elstödet_dras_bara_från_köp():
    d = timeline.add_costs(_d((NOW.replace(hour=23, minute=0), 1.0)), None, NOW, True)
    assert d["buy_cost"] == [pytest.approx(2.15 - 0.26)]
    assert d["sell_income"] == [pytest.approx(1.08)]
    assert d["support_kr_per_kwh"] == 0.26


def test_varje_månad_får_sitt_eget_elstöd():
    now = datetime(2026, 12, 1, 8, tzinfo=TZ)
    d = timeline.add_costs(_d((now - timedelta(hours=9), 1.0), (now.replace(hour=0), 1.0)), None, now, True)
    assert d["buy_cost"] == [pytest.approx(2.15 - 0.31), pytest.approx(2.15 - 0.26)]
    now = datetime(2026, 12, 31, 14, tzinfo=TZ)
    d = timeline.add_costs(_d((now.replace(hour=23), 1.0), (now + timedelta(hours=10), 1.0)), None, now, True)
    assert d["buy_cost"] == [pytest.approx(2.15 - 0.26), pytest.approx(2.15)]


def test_timme_utan_pris_ger_ingen_kostnad():
    d = timeline.add_costs(_d((NOW, None)), None, NOW, True)
    assert d["buy_cost"] == [None] and d["sell_income"] == [None]
