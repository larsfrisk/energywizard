"""Tester för att wd2 är standardgränssnittet på webbdashboarden och /wd2/ redirectar dit."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_wd2_ar_standard_och_wd2_rutt_redirectar():
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '@app.get("/wd2")' in py
    assert '@app.get("/wd2/")' in py
    assert py.index('@app.get("/wd2/")') < py.index('@app.get("/{full_path:path}")')
    assert '"wd2/wd2.css", "wd2/wd2.js"' in py

    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    assert "<base" not in html
    assert html.index("static/app.js") < html.index("static/wd2/wd2.js")
    assert "static/wd2/wd2.css" in html and 'id="bnav"' in html and 'id="themebtn"' in html
    assert 'href="mobile/"' in html
    assert "kurvlabb" in js and "bnav" in js and "html.w2m" in css
