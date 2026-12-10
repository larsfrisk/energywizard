"""Tester för det parallella gränssnittet /wd2/ bredvid klassiska webdashboard."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_wd2_filer_och_rutter_finns_och_gamla_wd_ar_kvar():
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '@app.get("/wd2")' in py
    assert '@app.get("/wd2/")' in py
    assert '@app.get("/{full_path:path}")' in py
    assert py.index('@app.get("/wd2/")') < py.index('@app.get("/{full_path:path}")')
    assert '"hgw_running": row.get("hgw_running")' in py

    # Gamla index.html och app.js finns kvar
    assert (ROOT / "webdashboard/static/index.html").exists()
    assert (ROOT / "webdashboard/static/app.js").exists()

    # Nya wd2-filer finns och använder relativa ../api- och ../static-sökvägar (Ingress-säkert)
    html = (ROOT / "webdashboard/static/wd2/index.html").read_text(encoding="utf-8")
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    assert '../static/wd2/wd2.css' in html
    assert '../static/wd2/wd2.js' in html
    assert 'href="../"' in html
    assert 'fetch("../" + path' in js
    assert "Följer enheterna planen idag?" in js
    assert "Komfortkvitto" in js
    assert "Var kom husets el ifrån?" in js
    assert "flow-beam-in" in css and "prefers-reduced-motion" in css
