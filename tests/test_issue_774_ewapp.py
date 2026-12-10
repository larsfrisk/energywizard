from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def test_ewapp_allows_zoom():
    html = (ROOT / "ewapp/static/index.html").read_text(encoding="utf-8")
    assert "user-scalable=no" not in html
    assert "maximum-scale=1" not in html


def test_ewapp_confirms_away_and_climall():
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert "function awaySheet()" in js
    assert 'b.dataset.k === "away" && v === "away"' in js
    assert 'Kopiera måndagens schema?' in js


def test_ewapp_touch_targets_and_web_sch_all_confirm():
    css = (ROOT / "ewapp/static/style.css").read_text(encoding="utf-8")
    assert ".mini { min-height:44px;" in css
    assert ".seg button { min-height:44px;" in css
    web_js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "Måndagens laddschema kommer att skriva över alla dagar i veckan. Fortsätta?" in web_js

