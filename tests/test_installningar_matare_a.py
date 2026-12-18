"""Inställningar A (Emil 2026-12-18): systemet föreslår, användaren bekräftar."""
from pathlib import Path
APP = (Path(__file__).resolve().parents[1] / "webdashboard/static/app.js").read_text(encoding="utf-8")

def test_pump_question_proposal_not_sensor_mass():
    assert "Har värmepumpen en egen elmätare?" in APP
    assert 'value="no"' in APP and "Nej / vet inte" in APP
    assert 'id="meterpumprow"' in APP  # listan dold tills Ja

def test_main_meter_never_pump_meter():
    assert "husets huvudmätare – kan inte väljas här" in APP
    assert "blockedPump[mainChosen]" in APP
    assert "blockedPump[_meter.recommended]" in APP
    assert '" disabled"' in APP
    assert "filter(e => e !== main)" in APP

def test_price_in_ore_and_factor_explained():
    assert "öre/kWh" in APP and "62,7" in APP and "2,1 öre betyder 2,1" in APP
    assert "Number(raw) / 100" in APP  # sparas som kr/kWh
    assert "1 = oförändrat" in APP

def test_explain_bar_reserves_space():
    assert "document.body.style.paddingBottom" in APP
