"""EW-NSW4R (2026-12-20): HA_IP=none i .env räknades som ifylld adress.

Motorn försökte nå https://none:8123 var 10:e sekund, HA-bryggan i ewapp
felade var 5:e sekund (89 % av loggen), startguidens sparade anslutning
användes aldrig och WD låste fältet som env-styrt så användaren inte kunde
laga det i gränssnittet. Hus utan utrustning rapporterade dessutom
mode:sharp. 'none'/'null'/tomt ska räknas som osatt överallt.
"""
from unittest.mock import patch

import pytest

import funnel
import homeassistant as ha


@pytest.mark.parametrize("value", ["none", "None", " NONE ", "null", "nil", "undefined",
                                   "<none>", '"none"', "'null'", "", "   ", None,
                                   "http://none:8123", "https://null/api"])
def test_none_och_null_ar_osatt(value):
    assert ha.clean_env_value(value) == ""


@pytest.mark.parametrize("value,expected", [("192.168.1.10", "192.168.1.10"),
                                            (" homeassistant.local ", "homeassistant.local"),
                                            ('"192.168.1.10"', "192.168.1.10")])
def test_riktiga_varden_behalls(value, expected):
    assert ha.clean_env_value(value) == expected


@pytest.fixture()
def unconfigured(tmp_path, monkeypatch):
    import ew_settings
    # reconfigure() skriver globaler som monkeypatch inte känner till; spara
    # och återställ dem, annars ser efterföljande tester ett okopplat hus
    # (_BASE="") och HA-skrivtesterna faller i full svit.
    orig = (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
            ha._unconfigured_warned)
    orig_cache = dict(ew_settings._cache)
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(ha, "SUPERVISOR_TOKEN", None)
    monkeypatch.setattr(ha, "_ENV_URL", "")
    monkeypatch.setattr(ha, "_ENV_TOKEN", "")
    monkeypatch.setattr(ha, "HA_IP", None)
    monkeypatch.setattr(ha, "INVALID_ENV", {"HA_IP": "none"})
    monkeypatch.setattr(ha, "_unconfigured_warned", False)
    ha.reconfigure()
    yield ew_settings
    (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
     ha._unconfigured_warned) = orig
    ew_settings._cache.update(orig_cache)


def test_ogiltig_env_laser_inte_ui_och_guidens_anslutning_tar_over(unconfigured):
    ew_settings = unconfigured
    assert ha.invalid_env_address() == {"var": "HA_IP", "value": "none"}
    assert ha.env_address_managed() is False
    assert ha.configured() is False and ha._BASE == ""
    # Startguiden sparar en riktig anslutning: den ska gälla trots HA_IP=none.
    ew_settings.update(ha_url="http://192.168.1.10:8123", ha_token="tok")
    ha.reconfigure()
    assert ha.configured() is True
    assert ha._BASE == "http://192.168.1.10:8123/api"


def test_sparad_none_adress_i_guiden_ar_ocksa_osatt(unconfigured):
    ew_settings = unconfigured
    ew_settings.update(ha_url="none", ha_token="none")
    ha.reconfigure()
    assert ha.configured() is False and ha._BASE == ""


def test_ingen_adress_ger_inget_natverksforsok_och_en_rad(unconfigured, capsys):
    with patch.object(ha.requests, "get") as get, patch.object(ha.requests, "post") as post:
        for _ in range(20):
            assert ha.update_states() is False
        ha.publish_states({"sensor.x": ("1", {})})
        assert ha._call_service("switch.x", "switch/turn_on", {"entity_id": "switch.x"}) is False
        with pytest.raises(ConnectionError):
            ha.post_service("switch/turn_on", {"entity_id": "switch.x"})
    get.assert_not_called()
    post.assert_not_called()
    out = capsys.readouterr().out
    assert out.count("HA-adressen i .env är ogiltig (HA_IP=none)") == 1


def test_test_connection_avvisar_none_utan_natverk():
    with patch.object(ha.requests, "get") as get:
        ok, msg = ha.test_connection("none", "tok")
        assert not ok and "ogiltig" in msg
        ok, msg = ha.test_connection("192.168.1.10", "none")
        assert not ok and "Token" in msg
    get.assert_not_called()


def test_utan_utrustning_rapporteras_shadow_aldrig_sharp(tmp_path, monkeypatch):
    monkeypatch.setenv("EW_SETTINGS_PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    assert funnel.mode({}, {}) == "shadow"
    assert funnel.mode({}, {"heat_pump": {"enabled": False}}) == "shadow"
    assert funnel.payload({}, {}, now=1000.0)["mode"] == "shadow"
    # Med utrustning och skuggläge av är det sharp som förut.
    cfg = {"heat_pump": {"enabled": True}}
    assert funnel.mode({}, cfg) == "sharp"
    assert funnel.mode({"shadow_mode": True}, cfg) == "shadow"
