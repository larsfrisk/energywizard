"""#1013: MQTT-brokern hittas via Home Assistant och föreslås, sparas aldrig av sig själv."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import mqtt_suggest


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def _get(status=200, data=None):
    calls = []

    def get(url, headers=None, timeout=None):
        calls.append((url, headers))
        return _Resp(status, {"result": "ok", "data": data or {}})
    get.calls = calls
    return get


def test_supervisor_service_gives_full_broker(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    get = _get(data={"host": "core-mosquitto", "port": 1883, "username": "addons",
                     "password": "hemligt", "ssl": False, "protocol": "3.1.1"})
    found = mqtt_suggest.resolve(get)
    assert found == {"host": "core-mosquitto", "port": 1883, "user": "addons",
                     "password": "hemligt", "ssl": False}
    assert get.calls[0][0] == "http://supervisor/services/mqtt"


def test_suggestion_never_carries_the_password(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    get = _get(data={"host": "core-mosquitto", "port": 1883, "username": "addons", "password": "hemligt"})
    s = mqtt_suggest.suggest(ws_result=None, get=get)
    assert s["source"] == "supervisor" and s["has_password"] is True
    assert "hemligt" not in repr(s)


def test_outside_the_addon_the_integration_title_is_the_host(monkeypatch):
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    seen = []

    def ws(msg_type, payload):
        seen.append((msg_type, payload))
        return [{"domain": "mqtt", "title": "192.168.1.10", "state": "loaded"}]
    s = mqtt_suggest.suggest(ws_result=ws)
    assert seen == [("config_entries/get", {"domain": "mqtt"})]
    assert s == {"source": "ha_integration", "host": "192.168.1.10", "port": None,
                 "user": None, "has_password": False, "ssl": False}


def test_a_failed_or_odd_integration_gives_no_suggestion(monkeypatch):
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    assert mqtt_suggest.suggest(ws_result=lambda *a: [{"title": "x", "state": "setup_error"}]) is None
    assert mqtt_suggest.suggest(ws_result=lambda *a: [{"title": "Mosquitto broker", "state": "loaded"}]) is None
    assert mqtt_suggest.suggest(ws_result=lambda *a: None) is None
    assert mqtt_suggest.resolve() is None


def test_supervisor_error_falls_back_to_the_integration(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    s = mqtt_suggest.suggest(ws_result=lambda *a: [{"title": "core-mosquitto", "state": "loaded"}],
                             get=_get(status=400))
    assert s["source"] == "ha_integration" and s["host"] == "core-mosquitto"


def test_the_addon_asks_supervisor_for_the_mqtt_service():
    cfg = open(os.path.join(ROOT, "ha-addon", "smartbox", "config.yaml"), encoding="utf-8").read()
    assert "mqtt:want" in cfg


def test_web_only_saves_the_ha_broker_on_an_explicit_tap():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert "mqtt_suggest.suggest" in app and 'b.get("from_ha")' in app
    assert 'postJSON("api/mqtt-settings", { from_ha: true })' in js
    assert js.index("mqttHaBrokerHtml(d.ha_broker)") < js.index('postJSON("api/mqtt-settings", { from_ha: true })')
