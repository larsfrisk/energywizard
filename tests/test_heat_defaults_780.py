"""#780: smartare standardval för rumsåterkoppling, ramp och tillsatsvakt.

Rekommendation när rumsgivare finns men återkopplingen är av, ett klick till
skuggläge (sedan på) med beprövade standardvärden - och befintliga sparade
inställningar ändras aldrig."""
import asyncio
import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import heat_defaults as hd


def test_rekommendation_bara_med_rumsgivare_och_av():
    assert hd.status({}, 2, True)["recommend"] is True
    assert hd.status({}, 0, True)["recommend"] is False
    assert hd.status({"heat_feedback": "skugga"}, 2, True)["recommend"] is False
    assert hd.status({"heat_feedback": "på"}, 2, True)["recommend"] is False
    assert hd.status({"heat_feedback": "trasigt"}, 2, True)["mode"] == "av"


def test_skydden_aktiva_forst_i_skugga_eller_pa():
    st = {"heat_ramp_minutes": 15, "heat_ramp_step": 1.0, "heat_aux_guard_dm": -600}
    av = hd.status(st, 1, True)
    assert not av["ramp_active"] and not av["aux_guard_active"]
    skugga = hd.status({**st, "heat_feedback": "skugga"}, 1, True)
    assert skugga["ramp_active"] and skugga["aux_guard_active"]
    # Utan pumprapportering kan tillsatsvakten inte verka; rampen kan det.
    utan = hd.status({**st, "heat_feedback": "på"}, 1, False)
    assert utan["ramp_active"] and not utan["aux_guard_active"]
    # Osatt tillsatsvakt visar motorns inbyggda standard -600.
    assert hd.status({}, 1, True)["aux_guard_dm"] == -600
    assert hd.status({}, 1, True)["ramp_minutes"] is None


def test_ett_klick_fyller_standardvarden_nar_pumpen_rapporterar():
    upd = hd.recommended_update({}, "skugga", pump_reports=True)
    assert upd == {"heat_feedback": "skugga", "heat_ramp_minutes": 15,
                   "heat_ramp_step": 1.0, "heat_aux_guard_dm": -600}
    upd = hd.recommended_update({}, "på", pump_reports=True)
    assert upd["heat_feedback"] == "på"


def test_utan_pumprapportering_bara_laget():
    assert hd.recommended_update({}, "skugga", pump_reports=False) == {"heat_feedback": "skugga"}


def test_befintliga_varden_andras_aldrig():
    st = {"heat_feedback": "av", "heat_ramp_minutes": 0, "heat_ramp_step": 0.5,
          "heat_aux_guard_dm": -300}
    # Även ett medvetet 0 (ramp av) och egna värden lämnas orörda.
    assert hd.recommended_update(st, "skugga", pump_reports=True) == {"heat_feedback": "skugga"}
    # Delvis satt: bara det som saknas fylls i.
    upd = hd.recommended_update({"heat_ramp_minutes": 30}, "på", pump_reports=True)
    assert upd == {"heat_feedback": "på", "heat_ramp_step": 1.0, "heat_aux_guard_dm": -600}
    with pytest.raises(ValueError):
        hd.recommended_update({}, "av", pump_reports=True)


def test_pumprapportering_ur_config():
    assert hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": True, "driver": "thermia_husdata"}})
    assert hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": True, "driver": "heishamon"}})      # framledning
    assert hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": True, "driver": "ha_entities",
                       "entities": {"degree_minutes": "sensor.dm"}}})
    assert hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": True, "driver": "generic_climate",
                       "entities": {"forward_temp": "sensor.fram"}}})
    assert not hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": True, "driver": "generic_climate", "entities": {}}})
    assert not hd.pump_reports_dm_or_forward(
        {"heat_pump": {"enabled": False, "driver": "thermia_husdata"}})
    assert not hd.pump_reports_dm_or_forward({})
    assert not hd.pump_reports_dm_or_forward(None)


# ---------- endpointen (webdashboard) ----------

class _Req:
    def __init__(self, body=None, cookies=None):
        self._body = body or {}
        self.cookies = cookies or {}
        self.headers = {}
        self.client = type("c", (), {"host": "10.0.0.9"})()
        self.url = type("u", (), {"path": "/api/heat-feedback"})()

    async def json(self):
        return self._body


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import ew_settings, homeassistant, webauth
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(webauth, "PASSWORD", "")
    monkeypatch.setattr(homeassistant, "SUPERVISOR_TOKEN", None)
    monkeypatch.setattr(homeassistant, "_ENV_URL", "")
    monkeypatch.setattr(homeassistant, "_ENV_TOKEN", "")
    monkeypatch.setattr(homeassistant, "HA_IP", None)
    homeassistant.reconfigure()
    cwd = Path.cwd()
    os.chdir(ROOT / "webdashboard")
    try:
        spec = importlib.util.spec_from_file_location(
            "webdashboard_app_heat780", ROOT / "webdashboard" / "app.py")
        wd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wd)
    finally:
        os.chdir(cwd)
    hc = tmp_path / "house_config.yaml"
    hc.write_text("heat_pump:\n  enabled: true\n  driver: thermia_husdata\n")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(hc))
    yield wd, ew_settings
    homeassistant.reconfigure()


def _owner(wd):
    return {wd.AUTH.cookie: wd.AUTH.sign(int(time.time()) + 3600, "owner", "owner")}


def test_endpoint_rekommenderar_och_ett_klick_till_skugga(env):
    wd, ew_settings = env
    ew_settings.update(sensors={"indoor": [{"key": "in_1", "entity": "sensor.vardagsrum",
                                           "label": "Vardagsrum"}]})
    st = asyncio.run(wd.api_heat_feedback())
    assert st["mode"] == "av" and st["recommend"] is True and st["indoor_sensors"] == 1
    assert st["pump_reports"] is True and not st["ramp_active"]

    r = asyncio.run(wd.api_heat_feedback_save(_Req({"recommended": "skugga"}, _owner(wd))))
    assert r["ok"] is True
    saved = ew_settings.load()
    assert saved["heat_feedback"] == "skugga"
    assert saved["heat_ramp_minutes"] == 15 and saved["heat_ramp_step"] == 1.0
    assert saved["heat_aux_guard_dm"] == -600

    st = asyncio.run(wd.api_heat_feedback())
    assert st["recommend"] is False and st["ramp_active"] and st["aux_guard_active"]

    # Aktivera med ett klick: sparade värden rörs inte.
    ew_settings.update(heat_ramp_minutes=30)
    asyncio.run(wd.api_heat_feedback_save(_Req({"recommended": "på"}, _owner(wd))))
    assert ew_settings.get("heat_feedback") == "på"
    assert ew_settings.get("heat_ramp_minutes") == 30


def test_endpoint_kraver_agare_och_giltigt_lage(env):
    wd, ew_settings = env
    r = asyncio.run(wd.api_heat_feedback_save(_Req({"recommended": "skugga"})))
    assert r.status_code == 403 and "heat_feedback" not in ew_settings.load()
    r = asyncio.run(wd.api_heat_feedback_save(_Req({"recommended": "av"}, _owner(wd))))
    assert r.status_code == 400 and "heat_feedback" not in ew_settings.load()
