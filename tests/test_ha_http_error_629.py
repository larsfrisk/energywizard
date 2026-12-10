"""#629: HTTPError från HA. 5xx (HA eller Supervisor startar om) är drift (⚠️); 4xx är ett fel i anropet (❌) och visar
HA:s eget svar, så att det går att se vad HA avvisade."""
import requests

import homeassistant


def _http_error(status, body=""):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    r.url = "http://ha.local:8123/api/services/climate/set_temperature"
    return requests.HTTPError(f"{status} Error", response=r)


def test_5xx_ar_drift(capsys):
    for code in (500, 502, 503, 504):
        homeassistant._fail("Fel vid climate.set_temperature", _http_error(code, "Bad Gateway"))
        out = capsys.readouterr().out
        assert out.startswith("⚠️") and "❌" not in out


def test_4xx_ar_fel_med_has_svar(capsys):
    homeassistant._fail("Fel vid climate.set_temperature", _http_error(400, '{"message": "Entity climate.x not found"}'))
    out = capsys.readouterr().out
    assert out.startswith("❌") and "HA svarade 400" in out and "climate.x not found" in out


def test_natverksfel_ar_fortfarande_drift(capsys):
    homeassistant._fail("Kunde inte nå HA", requests.ConnectionError("refused"))
    assert capsys.readouterr().out.startswith("⚠️")


def test_ovriga_fel_ar_fortfarande_fel(capsys):
    homeassistant._fail("Oväntat", ValueError("x"))
    assert capsys.readouterr().out.startswith("❌")


def test_ha_gecko_anvander_entitetens_doman(monkeypatch):
    from drivers import ha_gecko

    calls = []
    monkeypatch.setattr(homeassistant, "post_service", lambda svc, payload, timeout=5: calls.append((svc, payload)))
    assert ha_gecko.toggle_plug(True, "switch.spa_plug") is True
    assert ha_gecko.toggle_plug(False, "input_boolean.spa_power") is True
    assert ha_gecko.toggle_plug(True, "light.spa_relay") is True
    assert ha_gecko.set_economy(True, "input_boolean.spa_eco") is True
    assert calls == [
        ("switch/turn_on", {"entity_id": "switch.spa_plug"}),
        ("input_boolean/turn_off", {"entity_id": "input_boolean.spa_power"}),
        ("light/turn_on", {"entity_id": "light.spa_relay"}),
        ("input_boolean/turn_on", {"entity_id": "input_boolean.spa_eco"}),
    ]
