"""Supportåtkomst till Home Assistant i läsläge: ägaren ger tidsbegränsad åtkomst,
EnergyWizard läser lokalt med sin egen HA-anslutning och skickar en ögonblicksbild.
HA-token lämnar aldrig huset, känsliga domäner följer aldrig med, och samlaren
kan bara begära medan åtkomsten gäller."""
import asyncio
import importlib.util
import os
import pathlib
import sys
from datetime import datetime, timedelta, timezone

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import ha_support
import telemetry

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
TOKEN = "eyJhbGciOiJIUzI1NiJ9.hemlig-token-som-aldrig-far-lamna-huset"


def _fetch_factory():
    cfg = {"version": "2026.12.1", "time_zone": "Australia/Perth", "country": "AU",
           "currency": "AUD", "location_name": "Hemma hos Pavan", "latitude": -31.95,
           "longitude": 115.86, "external_url": "https://pavan.example.com",
           "components": ["zeekr_ev", "foxess_ev_charger", "mqtt"]}
    states = [
        {"entity_id": "sensor.zeekr_7x_battery", "state": "31",
         "attributes": {"friendly_name": "Zeekr 7X Battery", "unit_of_measurement": "%",
                        "device_class": "battery", "access_token": TOKEN}},
        {"entity_id": "sensor.fox_charger_power", "state": "unavailable",
         "attributes": {"friendly_name": "Fox Charger Power", "unit_of_measurement": "W"}},
        {"entity_id": "person.pavan", "state": "home", "attributes": {"friendly_name": "Pavan"}},
        {"entity_id": "device_tracker.pavan_phone", "state": "home", "attributes": {}},
        {"entity_id": "lock.front_door", "state": "locked", "attributes": {}},
        {"entity_id": "camera.driveway", "state": "idle", "attributes": {"entity_picture": "/api/camera_proxy/x"}},
        {"entity_id": "zone.home", "state": "2", "attributes": {"latitude": -31.95}},
        {"entity_id": "sensor.router", "state": "192.168.1.50",
         "attributes": {"friendly_name": "Router http://192.168.1.1/admin"}},
    ]
    return lambda path: cfg if path == "/config" else states


def test_ogonblicksbild_behaller_entiteter_men_aldrig_hemligheter_eller_kansliga_domaner():
    text = ha_support.build_snapshot(fetch=_fetch_factory(), secrets=(TOKEN,), now=NOW)
    # Det supporten behöver för att hitta Pavans bil/laddbox:
    assert "sensor.zeekr_7x_battery | Zeekr 7X Battery | 31 %" in text
    assert "device_class=battery" in text
    assert "zeekr_ev" in text and "foxess_ev_charger" in text
    assert "unavailable/unknown" in text and "sensor.fox_charger_power" in text
    # Det som aldrig får följa med:
    for forbidden in (TOKEN, "person.pavan", "device_tracker", "lock.front_door", "camera.driveway",
                      "zone.home", "Hemma hos Pavan", "-31.95", "115.86", "192.168.1.50",
                      "192.168.1.1", "pavan.example.com", "access_token"):
        assert forbidden not in text, forbidden


def test_atkomst_klampas_och_gar_ut(monkeypatch):
    store = {}
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: store.update(kw))
    st = ha_support.grant(24, now=NOW)
    assert st["active"] and st["until"] == (NOW + timedelta(hours=24)).isoformat()
    assert ha_support.status(NOW + timedelta(hours=25))["active"] is False
    st = ha_support.grant(24 * 365, now=NOW)          # ett år blir en vecka
    assert st["until"] == (NOW + timedelta(days=7)).isoformat()
    assert ha_support.revoke()["active"] is False


class _Resp:
    def __init__(self, data):
        self._d = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


def test_poll_skickar_bara_med_aktiv_atkomst(monkeypatch):
    posts = []
    monkeypatch.setattr(telemetry, "house_hash", lambda cfg=None, create=True: "ab" * 8)
    monkeypatch.setattr(telemetry.requests, "get",
                        lambda url, params=None, timeout=None: _Resp({"id": 5}))
    monkeypatch.setattr(telemetry, "send_ha_snapshot",
                        lambda cfg, request_id=None: posts.append(request_id) or "EW-ABCDE")
    monkeypatch.setattr(ha_support, "status", lambda now=None: {"active": False})
    telemetry._poll_ha_support({})
    assert posts == []                                  # ingen åtkomst: ingenting skickas
    monkeypatch.setattr(ha_support, "status", lambda now=None: {"active": True})
    telemetry._poll_ha_support({})
    assert posts == [5]


def _collector(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.delenv("STATS_TOKEN", raising=False)
    monkeypatch.delenv("STATS_TOKENS", raising=False)
    path = pathlib.Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    spec = importlib.util.spec_from_file_location("collector_ha_support_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Req:
    def __init__(self, body=None):
        self.headers, self._body, self.cookies = {}, body, {}

    async def json(self):
        return self._body


def _status(resp):
    return getattr(resp, "status_code", 200)


def test_samlaren_kraver_aktiv_atkomst_och_sparar_bilden(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    house = "730bfa05" + "0" * 8
    asyncio.run(mod.ingest_drivers(Req({"house": house, "version": "1.2.358", "drivers": []})))
    # Utan ägarens åtkomst kan administratören inte begära något.
    r = asyncio.run(mod.create_ha_support_request(Req({"house": house[:8]})))
    assert _status(r) == 409
    # Ägaren ger 24 timmar (huset registrerar), för lång tid avvisas.
    too_long = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    assert _status(asyncio.run(mod.ha_support_grant(Req({"house": house, "until": too_long})))) == 400
    until = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
    assert asyncio.run(mod.ha_support_grant(Req({"house": house, "until": until})))["ok"]
    # Nu går begäran, huset ser den vid poll, och svaret lagras med referens.
    req = asyncio.run(mod.create_ha_support_request(Req({"house": house[:8]})))
    assert req["ok"] and not req["already"]
    assert asyncio.run(mod.poll_ha_support_request(house=house))["id"] == req["id"]
    text = ("sensor.zeekr_7x_battery | Zeekr 7X Battery | 31 %\n"
            "person.pavan | Pavan | home\n"
            f"token={TOKEN} mot 192.168.1.50")
    ing = asyncio.run(mod.ingest_ha_support(Req(
        {"house": house, "version": "1.2.358", "text": text, "request_id": req["id"]})))
    assert ing["ok"] and ing["ref"].startswith("EW-")
    snap = asyncio.run(mod.ha_support_snapshot(Req(), ref=ing["ref"]))
    assert "sensor.zeekr_7x_battery" in snap["text"]
    for forbidden in ("person.pavan", TOKEN, "192.168.1.50"):
        assert forbidden not in snap["text"], forbidden
    # Återkallelse stänger dörren direkt: ny begäran avvisas, poll svarar tomt.
    asyncio.run(mod.ha_support_grant(Req({"house": house, "until": None})))
    assert _status(asyncio.run(mod.create_ha_support_request(Req({"house": house[:8]})))) == 409
    assert asyncio.run(mod.poll_ha_support_request(house=house))["id"] is None
    # Ägarens eget skicka-knapp-tryck (utan begäran) tas emot ändå.
    ing2 = asyncio.run(mod.ingest_ha_support(Req(
        {"house": house, "version": "1.2.358", "text": "sensor.x | X | 1"})))
    assert ing2["ok"]


def test_variant_a_arende_skapar_kod_och_mailar(monkeypatch, tmp_path):
    """A: supportkort under felvarningen -> ärende med supportkod mailas,
    åtkomsten gäller 7 dygn, beskrivningen saneras, återkallelse stänger."""
    mod = _collector(monkeypatch, tmp_path)
    house = "730bfa05" + "0" * 8
    mails = []
    asyncio.run(mod.ingest_drivers(Req({"house": house, "version": "1.2.359", "drivers": []})))
    monkeypatch.setattr(mod, "_mail_ha_support_case",
                        lambda ref, h, v, until, desc: mails.append((ref, desc)) or True)
    until = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    out = asyncio.run(mod.ha_support_case(Req(
        {"house": house, "version": "1.2.359", "until": until,
         "description": f"Zeekr: laddnivån saknas. token={TOKEN}"})))
    assert out["ok"] and out["ref"].startswith("EW-") and out["mail_sent"] is True
    assert mails and mails[0][0] == out["ref"] and "Zeekr" in mails[0][1]
    assert TOKEN not in mails[0][1]                     # beskrivningen saneras före mail
    # Åtkomsten är registrerad: administratören kan begära ögonblicksbild.
    req = asyncio.run(mod.create_ha_support_request(Req({"house": house[:8]})))
    assert req["ok"]
    # För lång åtkomst avvisas även via ärendevägen.
    too_long = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    assert _status(asyncio.run(mod.ha_support_case(Req(
        {"house": house, "until": too_long, "description": "x"})))) == 400
    # Återkallelse: ny begäran avvisas.
    asyncio.run(mod.ha_support_grant(Req({"house": house, "until": None})))
    assert _status(asyncio.run(mod.create_ha_support_request(Req({"house": house[:8]})))) == 409
