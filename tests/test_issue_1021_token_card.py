"""#1021: ett token som Home Assistant inte tar emot syns i UI med en väg ut."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _app():
    from test_solax_modbus_battery import _builder
    _builder()
    return sys.modules["webdashboard_app"]


def test_avvisat_token_syns(monkeypatch):
    app = _app()
    app._HA_AUTH_CACHE.clear()
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "")
    monkeypatch.setattr(app.homeassistant, "_ENV_URL", "")
    monkeypatch.setattr(app.homeassistant, "_ENV_TOKEN", "")
    monkeypatch.setattr(app.homeassistant, "HA_IP", "")
    monkeypatch.setattr(app.homeassistant, "HA_URL", "http://ha.local:8123/")
    monkeypatch.setattr(app, "_precheck_ha_token_clock", lambda: {"ha_token": False})
    out = asyncio.run(app.api_ha_auth())
    assert out == {"ok": True, "rejected": True, "unreachable": False, "managed": "ui", "ha_ui": "http://ha.local:8123"}


def test_godkant_token_och_otillganglig_ha_ger_inget_kort(monkeypatch):
    app = _app()
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "")
    for checks in ({"ha_token": True}, {}):
        app._HA_AUTH_CACHE.clear()
        monkeypatch.setattr(app, "_precheck_ha_token_clock", lambda c=checks: c)
        assert asyncio.run(app.api_ha_auth())["rejected"] is False


def test_tillagget_sköts_av_supervisor(monkeypatch):
    app = _app()
    app._HA_AUTH_CACHE.clear()
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(app, "_precheck_ha_token_clock", lambda: (_ for _ in ()).throw(AssertionError("ska inte anropas")))
    assert asyncio.run(app.api_ha_auth())["managed"] == "supervisor"


def test_kortet_finns_i_oversikten():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="tokenslot"' in js and "api/ha-auth" in js and "keep_url: true" in js
    assert "/profile/security" in js
