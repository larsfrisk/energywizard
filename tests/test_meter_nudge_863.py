"""Tester för #863 + fastnade installationer (2026-12-21): elmätaren som
saknas namnges exakt i onboarding-kortet på Översikt, med åtgärden i
samma kort. Kortet räknas live på servern och försvinner av sig självt
när mätaren är på plats — det gamla avstängningsbara bannret (klicka
bort för alltid via localStorage) är borta, eftersom ett blockerande
fel aldrig ska kunna gömmas för alltid."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_meter_nudge_i_onboarding_kortet_och_inte_avstangningsbar():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '"has_meter":' in py
    assert '"onboarding_missing":' in py
    assert 'id="onboardingslot"' in js
    assert 'id="onboardingcard"' in js
    assert "Elmätare saknas" in js
    assert "Tibber Pulse" in js and "HomeWizard P1" in js
    assert "ew_meter_nudge_dismissed" not in js
    assert "ew_indoor_nudge_dismissed" not in js
