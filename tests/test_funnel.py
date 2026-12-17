"""Funnel + kommandokvitto (variant A, 2026-12-17): steg ur fast lista,
härledning ur config, kvitto per typ/utfall, läge alltid angivet, version
aldrig okänd, uppdateringsnudge efter 14 dygn. Ingen entitetsdata i payloaden."""
import json

import pytest


@pytest.fixture()
def funnel(tmp_path, monkeypatch):
    monkeypatch.setenv("EW_SETTINGS_PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    import ew_settings
    import funnel as funnel_mod
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    return funnel_mod


def test_steg_markeras_en_gang_och_okanda_ignoreras(funnel):
    funnel.record_step("scan_done", now=1000.0)
    funnel.record_step("scan_done", now=2000.0)
    funnel.record_step("sensor.vardagsrum", now=2000.0)   # inte i fasta listan
    p = funnel.payload({}, {}, now=3000.0)
    assert p["steps"]["installed"] == 0
    assert p["steps"]["scan_done"] == 0        # första tiden gäller (mätstart = första steget)
    assert "sensor.vardagsrum" not in p["steps"]


def test_harledda_steg_ur_config_och_kvitto(funnel):
    cfg = {"heat_pump": {"enabled": True, "driver": "husdata"},
           "power_meter": {"entities": {"power": "sensor.matare"}},
           "indoor": [{"entity": "sensor.inne", "label": "Vardagsrum"}]}
    p = funnel.payload(cfg, {"shadow_mode": True}, now=1000.0)
    assert {"installed", "equipment_saved", "meter_selected", "indoor_selected", "shadow"} <= set(p["steps"])
    assert "sharp" not in p["steps"] and p["mode"] == "shadow"
    # Skuggläge av utan verifieringskvitto är inte bevis för skarp styrning
    p = funnel.payload(cfg, {}, now=2000.0)
    assert "sharp" not in p["steps"] and p["mode"] == "sharp"
    p = funnel.payload(cfg, {"sharp_verification": {"at": 1}}, now=3000.0)
    assert {"verification_approved", "sharp"} <= set(p["steps"])


def test_kommandokvitto_och_forsta_kommandot(funnel):
    funnel.record_command("climate/set_temperature", "confirmed", now=1000.0)
    funnel.record_command("climate/set_temperature", "timeout", now=1100.0)
    funnel.record_command("switch/turn_on", "rejected", now=1200.0)
    funnel.record_command("nagon/okand_tjanst", "confirmed", now=1300.0)
    funnel.record_command("switch/turn_on", "sensor.hemlig", now=1400.0)  # okänt utfall ignoreras
    p = funnel.payload({}, {}, now=2000.0)
    assert p["commands"]["climate_set_temperature"] == {"confirmed": 1, "timeout": 1}
    assert p["commands"]["switch_on"] == {"rejected": 1}
    assert p["commands"]["other"] == {"confirmed": 1}
    assert "first_command_ok" in p["steps"]
    # Payloaden bär aldrig entiteter/värden: bara fasta namn och heltal
    assert "sensor" not in json.dumps(p)


def test_aktiv_efter_7_dygn(funnel):
    funnel.record_step("installed", now=0.0)
    assert "active_7d" not in funnel.payload({}, {}, now=6 * 86400.0)["steps"]
    # Stegtiden är när det först observerades (dygn 8 här), inte exakt dygn 7
    assert funnel.payload({}, {}, now=8 * 86400.0)["steps"]["active_7d"] == 8 * 86400


def test_lage_alltid_angivet_i_telemetrin(funnel, monkeypatch):
    import ew_settings
    import telemetry
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    assert "mode:sharp" in telemetry._setup_summary({})
    monkeypatch.setattr(ew_settings, "load", lambda: {"shadow_mode": True})
    assert "mode:shadow" in telemetry._setup_summary({})


def test_version_aldrig_okand(monkeypatch):
    import telemetry
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.setattr(telemetry.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("ingen git")))
    assert telemetry._software_version() == "dev"
    monkeypatch.setenv("APP_VERSION", "1.314")
    assert telemetry._software_version() == "1.314"


def test_uppdateringsnudge_efter_14_dygn(funnel):
    status = {"outdated": True, "running": "1.300", "latest": "1.314", "kind": "docker",
              "changelog": "https://example.invalid"}
    assert funnel.update_nudge(status, 0.0, now=14 * 86400.0) is None
    nudge = funnel.update_nudge(status, 0.0, now=15 * 86400.0)
    assert nudge["age_days"] == 15 and "1.314" in nudge["text"] and "rättningar" in nudge["text"]
    assert funnel.update_nudge({**status, "outdated": False}, 0.0, now=99 * 86400.0) is None
    assert funnel.update_nudge(status, None, now=99 * 86400.0) is None
