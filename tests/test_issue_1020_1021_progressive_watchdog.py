"""#1020/#1021: delvis hus räcker direkt, kopplingskvitto, HA-IP-byte.

Bevisar de avgränsade luckorna som byggdes 2026-12-21:
- bara huvudmätare + pris ger översikt (partial, degraderat märkt),
  saknade delar kompletteras senare och blockerar aldrig;
- kopplingsstatus per enhet, okänt läge när hela HA är borta;
- HA som bytt IP: adressen byts med samma token, men bara efter att
  token provats mot den nya adressen (inget sparas vid avslag).
"""
import asyncio
import sys
from pathlib import Path

import contact_watch as cw
import progressive

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
APP_PY = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")

METER_ONLY = {"power_meter": {"driver": "generic",
                              "entities": {"power_w": "sensor.meter"}}}
FULL = {**METER_ONLY,
        "heat_pump": {"enabled": True, "driver": "nibe"},
        "evs": [{"id": "bil", "entities": {"soc": "sensor.bil_soc"}}],
        "battery": {"enabled": True, "driver": "generic"},
        "solar": {"enabled": True, "entities": {"pv_power_w": "sensor.pv"}}}


def test_bara_huvudmatare_och_pris_ger_oversikt_direkt():
    out = progressive.assess(METER_ONLY, price_known=True, indoor_known=False)
    assert out["level"] == "partial" and out["can_show_overview"] is True
    assert out["degraded"] is True
    assert out["present"] == ["meter", "price"]
    assert out["complete_later"] == ["indoor", "heat_pump", "car", "battery", "solar"]


def test_saknad_innegivare_blockerar_aldrig_och_okant_gissas_inte():
    out = progressive.assess(FULL, price_known=True, indoor_known=None)
    assert out["level"] == "complete" and out["missing"] == []
    out = progressive.assess(FULL, price_known=True, indoor_known=False)
    assert out["level"] == "partial" and out["missing"] == ["indoor"]
    assert out["can_show_overview"] is True


def test_tomt_och_trasig_config_ljuger_inte():
    assert progressive.assess({}, price_known=False)["level"] == "empty"
    assert progressive.assess({}, price_known=False)["can_show_overview"] is False
    out = progressive.assess(None)
    assert out["known"] is False and out["level"] == "unknown" and out["missing"] == []


def test_oversikt_utan_loggrad_visas_i_stallet_for_fel():
    assert '"no_log_yet": True' in APP_PY and "progressive.assess" in APP_PY
    assert "d.no_log_yet" in APP_JS and "progressiveCard" in APP_JS
    assert "Guiden behöver inte köras igen" in APP_JS


def test_kopplingskvitto_per_enhet_och_okant_nar_ha_borta():
    cfg = {**METER_ONLY,
           "evs": [{"id": "tesla", "name": "Tesla",
                    "entities": {"soc": "sensor.tesla_soc"}}]}
    rows = cw.status(cfg, {"sensor.meter": {"state": "1200"},
                           "sensor.tesla_soc": {"state": "unavailable"}})
    assert [(r["kind"], r["state"]) for r in rows] == [("meter", "ok"), ("car", "silent")]
    assert all("sensor." not in str(r) for r in rows)      # inga entitets-id i UI-svaret
    rows = cw.status(cfg, {})
    assert rows and all(r["state"] == "unknown" for r in rows)
    assert "/api/connection-health" in APP_PY and "api/connection-health" in APP_JS


def _app():
    from test_solax_modbus_battery import _builder
    _builder()
    return sys.modules["webdashboard_app"]


class _Req:
    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body


def test_ha_ip_byte_samma_token_provas_forst(monkeypatch):
    app = _app()
    saved = {}
    monkeypatch.setattr(app.AUTH, "session", lambda request: ("owner", None))
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "")
    monkeypatch.setattr(app.homeassistant, "env_address_managed", lambda: False)
    monkeypatch.setattr(app.ew_settings, "get",
                        lambda key, default=None: "stored-token" if key == "ha_token" else default)
    monkeypatch.setattr(app.ew_settings, "update", lambda **kw: saved.update(kw))
    monkeypatch.setattr(app.homeassistant, "reconfigure", lambda: None)
    seen = []
    monkeypatch.setattr(app.homeassistant, "test_connection",
                        lambda url, token: seen.append((url, token)) or (True, "ok"))
    out = asyncio.run(app.api_setup_ha(_Req({"url": "http://192.168.1.99:8123",
                                             "keep_token": True})))
    assert out["ok"] is True
    assert seen == [("http://192.168.1.99:8123", "stored-token")]
    assert saved["ha_url"].endswith("192.168.1.99:8123")
    assert "stored-token" not in str(out)                  # token lämnar aldrig servern


def test_ha_ip_byte_avvisad_token_sparar_inget(monkeypatch):
    app = _app()
    saved = {}
    monkeypatch.setattr(app.AUTH, "session", lambda request: ("owner", None))
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "")
    monkeypatch.setattr(app.homeassistant, "env_address_managed", lambda: False)
    monkeypatch.setattr(app.ew_settings, "get",
                        lambda key, default=None: "stored-token" if key == "ha_token" else default)
    monkeypatch.setattr(app.ew_settings, "update", lambda **kw: saved.update(kw))
    monkeypatch.setattr(app.homeassistant, "test_connection",
                        lambda url, token: (False, "Token avvisades"))
    out = asyncio.run(app.api_setup_ha(_Req({"url": "http://192.168.1.99:8123",
                                             "keep_token": True})))
    assert out.status_code == 400 and saved == {}


def test_ha_otillganglig_skiljs_fran_avvisad_token(monkeypatch):
    app = _app()
    app._HA_AUTH_CACHE.clear()
    monkeypatch.setattr(app.homeassistant, "SUPERVISOR_TOKEN", "")
    monkeypatch.setattr(app.homeassistant, "configured", lambda: True)
    monkeypatch.setattr(app, "_precheck_ha_token_clock", lambda: {})
    out = asyncio.run(app.api_ha_auth())
    assert out["rejected"] is False and out["unreachable"] is True
    assert "keep_token: true" in APP_JS and "api/setup/ha-suggest" in APP_JS
