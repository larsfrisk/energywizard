from datetime import date, datetime, time, timedelta, timezone
import os
from types import SimpleNamespace

import psycopg
import pytest
from sqlalchemy import create_engine, text

import electricity_support as support


@pytest.mark.parametrize("at,country,area,expected", [
    ("2026-09-30T22:00:00Z", "SE", "SE4", "SE4"),
    ("2026-10-01T10:00:00Z", "SE", "SE3", None),
    ("2026-10-31T23:00:00Z", "SE", "SE3", "SE3"),
    ("2026-12-01T10:00:00Z", "SE", "SE1", "SE1"),
    ("2026-12-01T10:00:00Z", "CZ", "SE1", None),
    ("2026-12-01T10:00:00Z", "SE", "unknown", None),
    ("2026-12-31T23:00:00Z", "SE", "SE4", None),
])
def test_area_and_month_follow_swedish_calendar(at, country, area, expected):
    assert support.eligible_area({"country": country, "area": area}, datetime.fromisoformat(at)) == expected


def test_rate_from_average_is_the_covered_share_above_the_threshold():
    assert support.rate_from_average(1.75) == pytest.approx(0.225)
    assert support.rate_from_average(1.50) == 0
    assert support.rate_from_average(1.20) == 0
    assert support.rate_from_average(None) is None
    assert support.rate_from_average(float("nan")) is None


def test_comfort_setpoint_shrinks_the_drop_and_leaves_the_hour_alone():
    """22 °C komfort, 20 °C sparläge, 2 kr och 0,225 kr stöd: sänkningen blir 1,8 °C, 20,2 °C."""
    assert support.comfort_setpoint(22, 20, 2.0, 0.225) == 20.2
    assert support.comfort_setpoint(34, 32, 2.5, 0.225) == 32.2
    assert support.comfort_setpoint(22, 20, 0.10, 0.225) == 22.0   # stödet täcker hela timpriset
    assert support.comfort_setpoint(22, 20, 2.0, 0) == 20
    assert support.comfort_setpoint(22, 20, 2.0, None) == 20
    assert support.comfort_setpoint(22, 20, None, 0.225) == 20
    assert support.comfort_setpoint(20, 22, 2.0, 0.225) == 22       # ingen sänkning att mildra


def test_cached_rate_skips_the_network_outside_the_proposal_and_reuses_a_rate(monkeypatch):
    support._rate_cache.clear()
    now = datetime(2026, 1, 15, 12, tzinfo=support.STOCKHOLM)
    calls = []

    def average(area, start, end):
        calls.append((area, start, end))
        return 1.75

    assert support.cached_rate({"country": "SE", "area": "SE3"}, now, average=average) is None
    assert calls == []
    december = datetime(2026, 12, 3, 12, tzinfo=support.STOCKHOLM)
    assert support.cached_rate({"country": "SE", "area": "SE3"}, december, average=average) == pytest.approx(0.225)
    assert support.cached_rate({"country": "CZ", "area": "SE3"}, december, average=average) is None
    assert len(calls) == 1
    assert support.cached_rate({"country": "SE", "area": "SE3"}, december, average=average) == pytest.approx(0.225)
    assert len(calls) == 1
    support._rate_cache.clear()


@pytest.mark.parametrize("at,area,expected", [
    ("2026-10-15T10:00:00+02:00", "SE4", True),
    ("2026-10-15T10:00:00+02:00", "SE3", False),
    ("2026-11-01T00:30:00+01:00", "SE1", True),
    ("2026-12-03T12:00:00+01:00", "SE3", True),
    ("2027-01-01T00:30:00+01:00", "SE4", False),
])
def test_month_eligible_follows_the_same_months_as_the_area_check(at, area, expected):
    now = datetime.fromisoformat(at)
    month = now.astimezone(support.STOCKHOLM).strftime("%Y-%m")
    assert support.month_eligible({"country": "SE", "area": area}, month) is expected
    assert (support.eligible_area({"country": "SE", "area": area}, now) == area) is expected
    assert support.month_eligible({"country": "CZ", "area": area}, month) is False


def test_foregone_support_is_the_self_use_under_the_cap():
    assert support.foregone_support_kr(300, 300, 0.225) == -67.5
    assert support.foregone_support_kr(300, 4900, 0.225) == -22.5
    assert support.foregone_support_kr(300, 5000, 0.225) == 0
    assert support.foregone_support_kr(300, 6200, 0.225) == 0
    assert support.foregone_support_kr(300, 300, 0) == 0
    assert support.foregone_support_kr(300, None, 0.225) is None
    assert support.foregone_support_kr(300, 300, None) is None
    assert support.foregone_support_kr(float("nan"), 300, 0.225) is None


def _spot_day(day, price):
    start = datetime.combine(day, time.min, support.STOCKHOLM)
    end = datetime.combine(day + timedelta(days=1), time.min, support.STOCKHOLM)
    rows, cursor = [], start
    while cursor < end:
        stop = min(cursor + timedelta(hours=1), end)
        rows.append((cursor, stop, price if not callable(price) else price(cursor)))
        cursor = stop
    return rows


def test_rates_for_uses_only_eligible_months_and_elapsed_time(monkeypatch):
    calls = []

    def fake(area, day):
        calls.append((area, day))
        if day == date(2026, 11, 2):
            raise ValueError("saknas")
        return _spot_day(day, 1.75)

    monkeypatch.setattr(support, "_daily_spot", fake)
    now = datetime(2026, 11, 1, 12, tzinfo=support.STOCKHOLM)
    early = support.rates_for(["2026-05", "2026-10", "2026-11"], {"country": "SE", "area": "SE3"}, now)
    assert set(early) == {"2026-11"} and early["2026-11"] == pytest.approx(0.225)
    assert {day.month for _area, day in calls} == {11}
    missing = support.rates_for(["2026-11"], {"country": "SE", "area": "SE3"},
                                datetime(2026, 11, 3, 12, tzinfo=support.STOCKHOLM))
    assert missing["2026-11"] is None                                          # 2 november saknar serie
    assert support.rates_for(["2026-05"], {"country": "SE", "area": "SE3"}, now) == {}

    def priced(_area, day):
        return _spot_day(day, lambda cursor: 1.0 if cursor.astimezone(support.STOCKHOLM).hour < 12 else 3.0)

    monkeypatch.setattr(support, "_daily_spot", priced)
    assert support.rates_for(["2026-11"], {"country": "SE", "area": "SE4"}, now)["2026-11"] == 0
    done = support.rates_for(["2026-11"], {"country": "SE", "area": "SE4"},
                             datetime(2026, 12, 3, 8, tzinfo=support.STOCKHOLM))
    assert done["2026-11"] == pytest.approx(0.9 * (2.0 - 1.5))


def test_rates_for_gives_up_when_the_spot_series_does_not_arrive(monkeypatch):
    def slow(_area, _day):
        import time
        time.sleep(0.3)
        return _spot_day(date(2026, 11, 1), 1.75)

    monkeypatch.setattr(support, "_daily_spot", slow)
    now = datetime(2026, 11, 1, 12, tzinfo=support.STOCKHOLM)
    assert support.rates_for(["2026-11"], {"country": "SE", "area": "SE3"}, now, budget_s=0.05)["2026-11"] is None


def test_estimate_caps_measured_grid_import_and_clamps_rate():
    assert support.estimate_kr(1.75, 1000) == 225
    assert support.estimate_kr(1.75, 6200) == 1125
    assert support.estimate_kr(1.50, 1000) == 0
    assert support.estimate_kr(1.20, 1000) == 0
    assert support.estimate_kr(None, 1000) is None
    assert support.estimate_kr(1.75, None) is None


def test_rate_is_the_covered_part_of_the_average_without_the_cap():
    assert support.rate_kr_per_kwh(1.75) == pytest.approx(0.225)
    assert support.rate_kr_per_kwh(1.50) == 0
    assert support.rate_kr_per_kwh(1.20) == 0
    assert support.rate_kr_per_kwh(None) is None
    assert support.rate_kr_per_kwh(float("nan")) is None


def test_marginal_rate_stops_at_the_cap_and_outside_the_months():
    moment = datetime.fromisoformat("2026-12-03T12:00:00+01:00")
    se = {"country": "SE", "area": "SE3"}
    assert support.marginal_rate(se, moment, 1.75, 100) == pytest.approx(0.225)
    assert support.marginal_rate(se, moment, 1.75, None) == pytest.approx(0.225)
    assert support.marginal_rate(se, moment, 1.75, 5000) == 0
    assert support.marginal_rate(se, moment, None, 100) == 0
    assert support.marginal_rate({"country": "SE", "area": "SE4"}, datetime.fromisoformat("2027-01-15T12:00:00+01:00"), 1.75, 10) == 0


def test_average_from_starts_weights_complete_quarters_and_rejects_gaps():
    start = datetime(2026, 12, 1, 23, tzinfo=timezone.utc)
    rows = [(start + timedelta(minutes=15 * i), 1.0 if i < 2 else 3.0) for i in range(4)]
    end = start + timedelta(hours=1)
    assert support.average_from_starts(rows, start, end) == pytest.approx(2.0)
    assert support.average_from_starts(rows, start, start + timedelta(minutes=30)) == pytest.approx(1.0)
    assert support.average_from_starts(rows[:1], start, start + timedelta(minutes=10)) == pytest.approx(1.0)
    assert support.average_from_starts(rows[:1], start, start + timedelta(minutes=30)) is None
    hourly = [(start, 1.0), (start + timedelta(hours=1), 3.0)]
    assert support.average_from_starts(hourly, start, start + timedelta(minutes=90)) == pytest.approx((3600 + 3 * 1800) / 5400)
    assert support.average_from_starts(rows[:2], start, end) is None
    assert support.average_from_starts([], start, end) is None
    gapped = [rows[0], rows[2], rows[3]]
    assert support.average_from_starts(gapped, start, end) is None


def test_discount_follows_a_complete_series_and_ignores_other_months(monkeypatch):
    import nordpool
    now = datetime.fromisoformat("2026-12-01T00:30:00+01:00")
    start, end = support.month_to_date(now)
    rows = [(start, 1.0), (start + timedelta(minutes=15), 3.0)]
    seen = {}

    def execute(statement, params):
        seen["sql"] = str(statement)
        seen["params"] = params
        return SimpleNamespace(fetchall=lambda: rows)

    monkeypatch.setattr(nordpool, "cost_settings", lambda: {"country": "SE", "area": "SE3"})
    monkeypatch.setattr(support, "spot_average", lambda *args: None)
    monkeypatch.setattr(support, "grid_import", lambda *args: (120.0, 1.0))
    conn = SimpleNamespace(execute=execute, rollback=lambda: None)
    assert support.discount_kr_per_kwh(conn, now) == pytest.approx(0.45)
    monkeypatch.setattr(support, "spot_average", lambda *args: 1.75)
    assert support.discount_kr_per_kwh(SimpleNamespace(execute=lambda *a, **k: (_ for _ in ()).throw(AssertionError("db"))), now) == pytest.approx(0.225)
    monkeypatch.setattr(support, "spot_average", lambda *args: None)
    assert "elpriser" in seen["sql"] and seen["params"]["b"] == end

    monkeypatch.setattr(support, "grid_import", lambda *args: (5000.0, 1.0))
    assert support.discount_kr_per_kwh(conn, now) == 0

    def unavailable(*args):
        raise RuntimeError("sensor_log missing")

    monkeypatch.setattr(support, "grid_import", unavailable)
    rolled = {"n": 0}
    conn.rollback = lambda: rolled.__setitem__("n", rolled["n"] + 1)
    assert support.discount_kr_per_kwh(conn, now) == pytest.approx(0.45)
    assert rolled["n"] == 1

    assert support.average_from_starts(rows[:1], start, end) is None
    monkeypatch.setattr(support, "grid_import", lambda *args: (_ for _ in ()).throw(AssertionError("no average")))
    assert support.discount_kr_per_kwh(SimpleNamespace(execute=lambda *a, **k: SimpleNamespace(fetchall=lambda: rows[:1])), now) == 0
    assert support.discount_kr_per_kwh(SimpleNamespace(execute=lambda *a, **k: (_ for _ in ()).throw(AssertionError("query"))),
                                       datetime.fromisoformat("2027-01-02T00:30:00+01:00")) == 0


def test_spot_average_uses_area_and_elapsed_time_across_dst(monkeypatch):
    start = datetime(2026, 10, 24, 22, tzinfo=timezone.utc)
    day = date(2026, 10, 25)  # Stockholm has 25 hours on this day.
    end = start + timedelta(hours=25)
    rows = [
        {"time_start": (start + timedelta(hours=i)).isoformat(),
         "time_end": (start + timedelta(hours=i + 1)).isoformat(),
         "SEK_per_kWh": 1.0 if i < 12 else 2.0}
        for i in range(25)
    ]
    urls = []

    def get(url, **kwargs):
        urls.append(url)
        return SimpleNamespace(status_code=200, json=lambda: rows)

    support._daily_spot.cache_clear()
    monkeypatch.setattr(support.requests, "get", get)
    try:
        assert support.spot_average("SE4", start, end) == pytest.approx(38 / 25)
        assert support.spot_average("SE4", start, start + timedelta(hours=12, minutes=30)) == pytest.approx(13 / 12.5)
        assert urls == ["https://www.elprisetjustnu.se/api/v1/prices/2026/10-25_SE4.json"]
        rows.pop(4)
        assert support.spot_average("SE3", start, end) is None
        assert urls[-1].endswith(f"{day:%Y/%m-%d}_SE3.json")
    finally:
        support._daily_spot.cache_clear()


def test_month_bounds_exclude_current_incomplete_minute():
    start, end = support.month_to_date(datetime.fromisoformat("2026-11-24T12:15:32+01:00"))
    assert start == datetime.fromisoformat("2026-10-31T23:00:00Z")
    assert end == datetime.fromisoformat("2026-11-24T11:15:00Z")


def test_grid_import_counts_each_measured_minute_once(db):
    params = dict(db.info.get_parameters(), password=os.environ["POSTGRES_PASSWORD"])
    engine = create_engine("postgresql+psycopg://", creator=lambda: psycopg.connect(**params))
    start = datetime.fromisoformat("2026-11-01T00:00:00+01:00")
    end = start + timedelta(minutes=5)
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TEMP TABLE sensor_log (timestamp TIMESTAMPTZ, net_power NUMERIC)"))
            assert support.grid_import(conn, start, end) == (None, 0)
            conn.execute(text("INSERT INTO sensor_log VALUES (:timestamp, :power)"), [
                {"timestamp": start + timedelta(seconds=seconds), "power": power}
                for seconds, power in [
                    (-1, 9000), (0, 3000), (20, 9000), (60, -3000), (120, None),
                    (180, "NaN"), (240, 0), (300, 9000),
                ]
            ])
            assert support.grid_import(conn, start, end) == pytest.approx((0.1, 0.6))
    finally:
        engine.dispose()


def test_reglerna_går_att_ändra_när_stödet_förlängs(monkeypatch):
    import ew_settings
    own = {}
    monkeypatch.setattr(ew_settings, "load", lambda: {support.SETTING: own})
    january, se3 = datetime(2027, 1, 10, 12, tzinfo=support.STOCKHOLM), {"country": "SE", "area": "SE3"}
    assert support.eligible_area(se3, january) is None and support.rate_from_average(2.0) == pytest.approx(0.45)
    own.update(last_month="2027-01", threshold=1.0, share=0.8, cap_kwh=2000)
    assert support.eligible_area(se3, january) == "SE3" and support.month_eligible(se3, "2027-01") and not support.month_eligible(se3, "2027-02")
    assert not support.month_eligible(se3, "2026-10")               # oktober gällde bara elområde 4
    assert support.rate_from_average(2.0) == pytest.approx(0.8) and support.estimate_kr(2.0, 3000) == pytest.approx(1600)
    assert support.marginal_rate(se3, january, 2.0, 2500) == 0
    own.update(last_month="2027-13", threshold=-1, share=float("nan"), cap_kwh=True)
    assert support.rule() == {"threshold": 1.5, "share": 0.9, "cap_kwh": 5000, "last_month": "2026-12"}


def test_bara_ägaren_ändrar_elstödets_regler(tmp_path, monkeypatch):
    import asyncio
    import importlib.util
    from pathlib import Path
    import ew_settings
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.chdir(root / "webdashboard")
    spec = importlib.util.spec_from_file_location("webdash_support", root / "webdashboard/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    who = {"s": ("viewer", "gäst")}
    monkeypatch.setattr(mod.AUTH, "session", lambda request: who["s"])

    def post(body):
        out = asyncio.run(mod.api_support_rule_save(SimpleNamespace(json=lambda: asyncio.sleep(0, body))))
        return out if isinstance(out, dict) else out.status_code
    assert post({"share": 0.8}) == 403
    who["s"] = ("owner", "ägaren")
    for bad in ([], {"share": 90}, {"last_month": "januari"}, {"annat": 1}, {"threshold": "1,5"}):
        assert post(bad) == 400 and mod.api_support_rule()["own"] == {}
    assert post({"last_month": "2027-02", "share": None})["own"] == {"last_month": "2027-02"} == mod.api_support_rule()["own"]
    assert post({"last_month": None}) == {"ok": True, "own": {}} and support.rule()["last_month"] == "2026-12"
