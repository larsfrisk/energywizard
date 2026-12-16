"""Skuggläge (shadow.py): ingenting skickas till prylarna, allt loggas, läsning och egna sensorer fungerar."""
import os
from unittest.mock import patch

import pytest

import ew_settings
import homeassistant
import shadow


@pytest.fixture(autouse=True)
def _ren(monkeypatch, tmp_path):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    shadow._last.clear()
    monkeypatch.setattr(shadow, "record", lambda what, detail="": logged.append((what, detail)))
    logged.clear()


logged = []


def test_av_som_standard_skickar_som_vanligt():
    assert not shadow.active()
    with patch.object(homeassistant, "_requests_real") as real:
        homeassistant.requests.post("http://ha/api/services/climate/set_temperature", json={"entity_id": "climate.x"})
    real.post.assert_called_once()
    assert logged == []


def test_pa_stoppar_tjanster_men_inte_last_eller_egna_sensorer():
    ew_settings.update(shadow_mode=True)
    assert shadow.active()
    with patch.object(homeassistant, "_requests_real") as real:
        r = homeassistant.requests.post("http://ha/api/services/select/select_option",
                                        json={"entity_id": "select.batteri", "option": "Force Charge"})
        assert r.status_code == 200 and r.json() == []
        real.post.assert_not_called()
        homeassistant.requests.post("http://ha/api/states/sensor.smartbox_plan", json={"state": 1})
        homeassistant.requests.post("http://ha/api/template", json={"template": "{{ 1 }}"})
        assert real.post.call_count == 2
    assert logged == [("select/select_option", "entity_id=select.batteri, option=Force Charge")]


def test_miljovariabel_slar_pa(monkeypatch):
    monkeypatch.setenv("SHADOW_MODE", "true")
    assert shadow.active()


def test_thermia_och_heishamon_skriver_inte(monkeypatch):
    ew_settings.update(shadow_mode=True)
    import pump
    monkeypatch.setattr(pump, "PUMP_IPS", ["192.0.2.10"])      # en pump med adress (utan adress skrivs inget alls, #172)
    with patch.object(pump, "_get_client") as gc:
        assert pump._write_holding(13, 600) is True
    gc.assert_not_called()
    from drivers.heatpump_heishamon import HeishaMonHeatPumpDriver
    class Http:
        def get(self, *a, **k):
            raise AssertionError("inget anrop i skuggläget")
    assert HeishaMonHeatPumpDriver("hm", session=Http())._command("SetHeatpump", 0)
    assert ("Thermia (Husdata) register", "13 = 600") in logged and ("HeishaMon", "SetHeatpump=0") in logged


def test_skuggblockerat_svar_markeras_sa_loggen_inte_ljuger(monkeypatch):
    """Easee-anrop i skuggläge ska logga 'skickades INTE', inte 'skickade' (odlan 2026-12-16)."""
    monkeypatch.setenv("SHADOW_MODE", "1")
    assert shadow.FakeResponse().shadow_blocked is True
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "drivers", "ha_easee.py"),
               encoding="utf-8").read()
    assert "shadow_blocked" in src and "skickades INTE" in src


def test_manuellt_laddkommando_gar_igenom_skugglaget():
    """Ägarens egna start/stopp i appen ska gå igenom trots skuggläge; automatiken spärras."""
    src = open(os.path.join(os.path.dirname(__file__), "..", "ewapp", "app.py"), encoding="utf-8").read()
    assert src.count("_shadow.bypass()") >= 2


def test_spa_normaltemp_kan_sattas_till_10():
    """Anton vill hålla badet på 10 °C nu — normalmålet får inte ha golv 20."""
    src = open(os.path.join(os.path.dirname(__file__), "..", "ewapp", "app.py"), encoding="utf-8").read()
    assert '"spa_normal_temp": ("float", 10.0, 40.0, 0.5)' in src


def test_komfortgranser_oppnar_formular():
    src = open(os.path.join(os.path.dirname(__file__), "..", "webdashboard", "static",
                            "verification.js"), encoding="utf-8").read()
    assert "comfort-save" in src and "vcomfortmin" in src


def test_inkopplad_bil_raknas_hemma_utan_tracker():
    src = open(os.path.join(os.path.dirname(__file__), "..", "ewapp", "app.py"), encoding="utf-8").read()
    assert 'home = tracker == "home" or plugged or power_kw > 0.3' in src
    assert '"plugged_in": ev.get("plugged_in")' in src


def test_tomt_batteriskal_och_husdata_varmvatten_i_verifieringen():
    import verification
    cfg = {"battery": {"enabled": True},
           "heat_pump": {"enabled": True, "driver": "thermia_husdata"}}
    items = {i["id"]: i for i in verification.build_items(cfg, {})}
    assert "inget" in items["batteri"]["title"]
    assert "via värmepumpen" in items["varmvatten"]["title"]
