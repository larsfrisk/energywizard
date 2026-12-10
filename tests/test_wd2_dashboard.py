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

    # wd2 är klassiska sidor med nytt skal: base ../ så api/static går till samma ställen, app.js laddas före wd2.js
    html = (ROOT / "webdashboard/static/wd2/index.html").read_text(encoding="utf-8")
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    assert '<base href="../">' in html
    assert html.index('static/app.js') < html.index('static/wd2/wd2.js')
    assert 'static/wd2/wd2.css' in html and 'id="bnav"' in html and 'href="./"' in html
    assert "window.renderSidebar" in js and "window.renderOversikt" in js and "window.openPage" in js
    assert "Visa motorns motivering" in js and "Kurvlabb" in js and "api/curves" in js
    assert ".bnav" in css and "prefers-reduced-motion" in css
    # klassiska sidan är orörd av wd2 (ingen wd2-referens i den)
    assert "wd2" not in (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")


def test_wd2_har_alla_klassiska_skript():
    classic = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    wd2 = (ROOT / "webdashboard/static/wd2/index.html").read_text(encoding="utf-8")
    import re
    for src in re.findall(r'<script src="([^"]+)"', classic):
        assert f'<script src="{src}"' in wd2, src
