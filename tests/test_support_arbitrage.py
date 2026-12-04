from datetime import datetime, timedelta, timezone

import pytest

from support_arbitrage import best_pair, estimated_credit


SETTINGS = {"efficiency": 0.9, "cycle_cost": 0.70, "reversal_cost_sek": 0,
            "charge_wear_cost_sek_per_kwh": 0, "discharge_wear_cost_sek_per_kwh": 0}
START = datetime(2026, 11, 30, 22, tzinfo=timezone.utc)


def slot(i, buy, sell):
    start = START + timedelta(minutes=i * 15)
    return start, start + timedelta(minutes=15), 2, buy, sell


def test_preview_charges_wear_on_ac_output_and_uses_net_tariffs():
    pair = best_pair([slot(0, 3.306125, 5), slot(1, 5, 4.18 * 0.95)], SETTINGS, 1.01529)
    assert pair["exported_kwh"] == pytest.approx(0.9)
    assert pair["wear_kr"] == pytest.approx(0.63)
    assert round(pair["break_even_sell"] / 0.95, 2) == 4.60
    assert round(pair["break_even_sell_with_credit"] / 0.95, 2) == 3.42
    assert pair["margin"] < 0 < pair["margin_with_credit"]
    assert best_pair([slot(0, 1, 9)], SETTINGS) is None


def test_credit_changes_pair_only_for_charges_in_the_covered_month():
    prices = [slot(3, 3.2, 0), slot(4, 2.7, 0), slot(5, 9, 4)]
    boundary = START + timedelta(hours=1)
    standard = best_pair(prices, SETTINGS)
    conditional = best_pair(prices, SETTINGS, 1, boundary)
    assert standard["buy_start"] == boundary.isoformat()
    assert standard["margin_with_credit"] is None
    assert conditional["buy_start"] == prices[0][0].isoformat()
    assert conditional["margin_with_credit"] == pytest.approx(standard["margin"] + 0.5)
    assert best_pair(prices[1:], SETTINGS, 1, boundary)["credit"] == 0


def test_estimated_credit_observes_the_cap_and_missing_inputs():
    assert estimated_credit(2.5, 1000) == pytest.approx(0.9)
    assert estimated_credit(2.5, 4999.75) == pytest.approx(0.225)
    assert estimated_credit(2.5, 5100) == 0
    assert estimated_credit(1.49, 1000) == 0
    assert estimated_credit(None, 1000) is None
    assert estimated_credit(2.5, None) is None
