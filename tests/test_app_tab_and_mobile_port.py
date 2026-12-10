"""Tester för toppnivåfliken App, Android-banner på förstasidan och delad port (8503 /mobile/)."""
import time
from pathlib import Path

import mobile_proxy as mp

ROOT = Path(__file__).resolve().parent.parent


def test_verify_ewapp_cookie_giltig_och_ogiltig():
    secret = b"testhemlighet"
    cookie = mp.ewapp_cookie("owner", "emil", secret, ttl=120)
    assert mp.verify_ewapp_cookie(cookie, secret) == ("owner", "emil")
    assert mp.verify_ewapp_cookie(cookie, b"annan") == (None, None)
    assert mp.verify_ewapp_cookie(cookie + "x", secret) == (None, None)
    expired = mp.ewapp_cookie("family", "anna", secret, ttl=-5)
    assert mp.verify_ewapp_cookie(expired, secret) == (None, None)
    assert mp.verify_ewapp_cookie("", secret) == (None, None)


def test_upstream_headers_forward_authorization_bara_nar_explicit():
    base = {"accept": "application/json", "authorization": "Bearer ewt_abc"}
    h_default = mp.upstream_headers(base, "owner", "emil", b"s")
    assert "authorization" not in h_default
    h_fwd = mp.upstream_headers(base, "owner", "emil", b"s", forward_authorization="Bearer ewt_abc")
    assert h_fwd["authorization"] == "Bearer ewt_abc"


def test_app_flik_finns_och_doljs_aldrig():
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '{"id": "app", "name": "App", "icon": "📱", "built": True, "group": "System"}' in py
    assert '{"oversikt", "app", "installningar", "system"}' in py


def test_forstasida_har_avstangningsbar_android_info_och_egen_app_flik():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    # Förstasidan: avstängningsbar banner om Android-appen
    assert "androidpromobanner" in js
    assert "ew_android_promo_dismissed" in js
    assert "Visa inte igen" in js
    # Egen App-flik med portinfo och parning
    assert "async function renderApp()" in js
    assert 'else if (id === "app")' in js
    assert "Port 8503" in js
    assert "port 443" in js
    assert "ANDROID_APK_URL" in js
    # Parningen ska ligga i renderApp, inte i renderInstallningar
    app_start = js.index("async function renderApp()")
    inst_start = js.index("async function renderInstallningar()")
    inst_end = js.index("function openPage(")
    assert 'id="paircard"' in js[app_start:inst_start]
    assert 'id="paircard"' not in js[inst_start:inst_end]
