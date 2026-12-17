"""Hemmets position (2026-11-15): var hårdkodad för alla installationer och låg 1,77 km från Emils hemzon. Hämtas nu ur
inställning eller Home Assistants zone.home."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))


def test_zone_home_används(monkeypatch):
    import homeassistant
    import weather
    monkeypatch.delenv("HOME_LATITUDE", raising=False)
    monkeypatch.delenv("HOME_LONGITUDE", raising=False)
    zon = {"latitude": -33.87, "longitude": 151.21}
    monkeypatch.setattr(homeassistant, "_get_numeric_attribute", lambda e, a: zon[a] if e == "zone.home" else None)
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    assert weather.refresh_location() == (-33.87, 151.21)
    assert "latitude=-33.87" in weather.open_meteo_url() and "longitude=151.21" in weather.open_meteo_url()


def test_inställning_går_före_zonen(monkeypatch):
    import homeassistant
    import weather
    monkeypatch.setenv("HOME_LATITUDE", "59.33")
    monkeypatch.setenv("HOME_LONGITUDE", "18.07")
    monkeypatch.setattr(homeassistant, "_get_numeric_attribute", lambda e, a: 1.0)
    assert weather.refresh_location() == (59.33, 18.07)


def test_ortnamn_avrundas_cachas_och_identifierar_appen(monkeypatch):
    """#989: orten bredvid koordinaterna. Bara de två decimaler som redan
    visas skickas externt, svaret cachas och appen identifierar sig."""
    import ew_settings
    import weather
    weather._PLACE_CACHE.clear()
    stored = {}
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: stored.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: stored.update(kw))
    calls = []

    class Svar:
        status_code = 200

        def json(self):
            return {"address": {"city": "Jönköping", "municipality": "Jönköpings kommun",
                                "county": "Jönköpings län"}}

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers, timeout))
        return Svar()

    monkeypatch.setattr(weather.requests, "get", fake_get)
    assert weather.place_name(57.6797, 14.1293, lang="sv") == "Jönköping"
    assert weather.place_name(57.6797, 14.1293, lang="sv") == "Jönköping"
    assert len(calls) == 1                      # andra gången ur cachen
    _url, params, headers, _timeout = calls[0]
    assert params["lat"] == "57.68" and params["lon"] == "14.13"
    assert headers["User-Agent"].startswith("EnergyWizard/")
    assert stored["place_name_cache"]["57.68,14.13,sv"]["name"] == "Jönköping"


def test_ortnamn_misslyckande_ger_none_och_cachas(monkeypatch):
    """Misslyckat uppslag: ingen påhittad ort, och ingen ny fråga direkt."""
    import ew_settings
    import weather
    weather._PLACE_CACHE.clear()
    stored = {}
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: stored.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: stored.update(kw))
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        raise weather.requests.RequestException("nätet nere")

    monkeypatch.setattr(weather.requests, "get", fake_get)
    assert weather.place_name(59.3293, 18.0686, lang="sv") is None
    assert weather.place_name(59.3293, 18.0686, lang="sv") is None
    assert len(calls) == 1
    assert weather.place_name(0, 0, lang="sv") is None
