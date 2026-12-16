from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

import battery_support
from battery_plan import optimize


NOW = datetime(2026, 11, 30, 22, tzinfo=timezone.utc)
START = datetime(2026, 10, 31, 23, tzinfo=timezone.utc)


def slot(i, buy, sell):
    return {"t": NOW + timedelta(minutes=15 * i), "buy": buy, "sell": sell,
            "load_kw": 0.0, "ev_kw": 0.0, "solar_kw": 0.0}


def test_only_covered_import_prices_change_and_input_is_preserved():
    prices = [slot(0, 3.55, 2), slot(4, 5, 3.96)]
    actual, rate = battery_support.apply_credit(prices, (START, NOW, 1.02, 1000, 1), NOW, 5, 25)
    assert rate == 1.02
    assert prices[0]["buy"] == 3.55
    assert actual[0]["buy"] == pytest.approx(2.53)
    assert actual[0]["sell"] == 2
    assert actual[1] == prices[1]


@pytest.mark.parametrize("quote,fuse", [
    (None, 25),
    ((START, NOW, 1.02, 4999, 1), 25),
    ((START, NOW, 1.02, 1000, 0.5), 25),
    ((START, NOW, 1.02, 1000, 1), None),
])
def test_missing_or_cap_constrained_credit_leaves_ordinary_prices(quote, fuse):
    prices = [slot(0, 3.55, 2)]
    assert battery_support.apply_credit(prices, quote, NOW, 5, fuse) == (prices, 0.0)


def test_conditional_price_can_change_the_planned_charge_and_export():
    prices = [slot(0, 3.55, 1.5), slot(1, 6, 3.96)]
    discounted, _ = battery_support.apply_credit(prices, (START, NOW, 1.024, 1000, 1), NOW, 8, 25)
    params = dict(soc0_kwh=0, capacity_kwh=3, reserve_kwh=0, max_kwh=3,
                  charge_kw=8, discharge_kw=8, eff=0.9, cycle_cost=0.70,
                  switch_cost=0, terminal_pct=0, step_kwh=0.05)
    standard = optimize(prices, **params)
    supported = optimize(discounted, **params)
    assert standard["rows"][0]["action"] != "charge"
    assert [row["action"] for row in supported["rows"]] == ["charge", "discharge"]


def test_summer_does_not_start_a_quote_worker(monkeypatch):
    monkeypatch.setattr(battery_support.threading, "Thread", lambda *a, **k: pytest.fail("unexpected network worker"))
    assert battery_support.estimated_quote(None, {"country": "SE", "area": "SE4"},
                                           NOW.replace(month=7)) is None


def test_live_planning_uses_credit_only_when_explicitly_enabled(monkeypatch):
    import battery_plan
    import electricity_support
    import ew_settings
    import ha_solar_forecast
    import learning
    import nordpool
    import plan_snapshot

    prefs = {}
    monkeypatch.setattr(ew_settings, "load", lambda: dict(prefs))
    monkeypatch.setattr(electricity_support, "discount_kr_per_kwh", lambda *args: 0.30)
    monkeypatch.setattr(learning, "predict_base_load", lambda *args: 0)
    monkeypatch.setattr(ha_solar_forecast, "power_at", lambda *args: 0)
    monkeypatch.setattr(battery_plan, "_charge_samples", lambda *args: [])
    monkeypatch.setattr(nordpool, "full_buy_cost", lambda price, at: price)
    monkeypatch.setattr(nordpool, "full_sell_income", lambda price, t=None: price)
    monkeypatch.setattr(plan_snapshot, "capture", lambda *args, **kwargs: None)
    quote = MagicMock(return_value=(START, NOW, 1.024, 1000, 1))
    monkeypatch.setattr(battery_support, "estimated_quote", quote)
    engine = MagicMock()
    conn = engine.connect.return_value.__enter__.return_value
    prices = [(NOW, 3.55), (NOW + timedelta(minutes=15), 4.0)]
    conn.execute.side_effect = lambda sql, *args: MagicMock(
        fetchall=lambda: prices if "FROM elpriser" in str(sql) else [])
    settings = {"capacity_kwh": 10, "reserve_soc": 10, "max_soc": 100, "max_power_w": 4000, "efficiency": 0.9}
    inputs = engine, NOW, 20, settings, {}, {"auto", "charge", "discharge"}

    ordinary = battery_plan.plan_from_db(*inputs, support_fuse_a=25)
    quote.assert_not_called()
    prefs["battery_support_arbitrage"] = True
    conditional = battery_plan.plan_from_db(*inputs, support_fuse_a=25)
    quote.assert_called_once()
    assert ordinary["rows"][0]["buy"] == pytest.approx(3.55 - 0.30)
    assert conditional["rows"][0]["buy"] == pytest.approx(3.55 - 1.024)
    assert conditional["support_credit_kr_per_kwh"] == 1.024
    prefs["battery_allow_export"] = False
    assert battery_plan.plan_from_db(*inputs, support_fuse_a=25)["rows"][0]["buy"] == 3.55
    quote.assert_called_once()
