"""#1022: standardvärden för pris/avgift märks som uppskattning tills användaren sparat."""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_price_settings_marks_unsaved_values_as_estimates():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    seg = app[app.index('@app.get("/api/price-settings")'):app.index('@app.get("/api/distribution-schedules")')]
    assert '"estimated": estimated' in seg
    for key in ('"price_area"', '"price_buy_extra"', '"price_vat_pct"'):
        assert key in seg


def test_price_card_says_estimate_with_the_way_out():
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert "Uppskattning tills du sparar" in js and "d.estimated" in js
