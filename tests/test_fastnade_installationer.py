"""Fastnade nyinstallationer (punkt 5, 2026-12-21).

Bevis ur telemetrin 2026-12-21 09:15 CET: 193c63d1 hade uppdaterat och
rapporterade ärligt shadow utan utrustning (#1143 fungerar), men
Hoevelaken 4115abf3 + tre till aktiva hus rapporterade fortfarande
mode:sharp helt utan utrustning på äldre versioner, och av 107 aktiva
hus saknade 35 mätartagg / 37 innetemp / 13 bekräftad säkring.

Låser: sharp kräver styrbar utrustning på varje yta (funnel, telemetri,
verifiering, samlare/mejl), onboarding-listan säger exakt vad som
saknas och rensar sig själv, Pulse via drivrutin räknas som mätare.
"""
import importlib.util
import os
import pathlib
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))


def _collector():
    # Inte `import app`: i full suite är sys.modules["app"] redan
    # webdashboardens app, och samlarens funktioner saknas där.
    path = (pathlib.Path(__file__).resolve().parent.parent
            / "telemetry-collector" / "app.py")
    spec = importlib.util.spec_from_file_location(
        "collector_fastnade_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

import funnel  # noqa: E402
import onboarding_status  # noqa: E402
import verification as v  # noqa: E402


# ---- funnel: sharp utan utrustning rapporteras aldrig ----

def test_mode_utan_config_ar_shadow_inte_sharp(monkeypatch):
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    assert funnel.mode({}, None) == "shadow"
    assert funnel.mode({}, {}) == "shadow"
    # Solceller mäts bara: inget att styra skarpt.
    assert funnel.mode({}, {"solar": {"enabled": True}}) == "shadow"
    assert funnel.mode({}, {"heat_pump": {"enabled": True}}) == "sharp"
    assert funnel.mode({"shadow_mode": True},
                       {"heat_pump": {"enabled": True}}) == "shadow"


def test_sharp_steg_kraver_utrustning(tmp_path, monkeypatch):
    monkeypatch.setenv("EW_SETTINGS_PATH", str(tmp_path / "ew.json"))
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    # Gammalt kvitto kvar men utrustningen borta: shadow, aldrig sharp.
    p = funnel.payload({}, {"sharp_verification": {"at": 1}}, now=1000.0)
    assert p["mode"] == "shadow" and "sharp" not in p["steps"]
    # Timrapporteringen fortsätter första veckan trots gammalt sharp-steg.
    funnel.record_step("sharp", now=1000.0)
    assert funnel.onboarding_report_interval(2000.0, {}) == 3600.0


def test_pulse_via_drivrutin_ar_matare_i_funnel_och_telemetri(tmp_path, monkeypatch):
    monkeypatch.setenv("EW_SETTINGS_PATH", str(tmp_path / "ew.json"))
    import ew_settings
    import telemetry
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    cfg = {"power_meter": {"driver": "tibber_pulse"},
           "heat_pump": {"enabled": True, "driver": "shelly"}}
    p = funnel.payload(cfg, {}, now=1000.0)
    assert "meter_selected" in p["steps"]
    tags = telemetry._driver_summary(cfg, maker_fn=lambda sec: "")
    assert any(t.startswith("meter:") for t in tags), tags


# ---- verifiering: inget styrbart blockerar ----

def test_verifiering_blockerar_utan_styrbar_utrustning():
    cfg = {"_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
           "power_meter": {"driver": "tibber_pulse"},
           "solar": {"enabled": True}}
    items = v.build_items(cfg, {}, indoor_labels=["Hall"])
    row = [i for i in items if i["id"] == "utrustning"]
    assert row and row[0]["blocking"]
    assert v.validate_answers(items, [i["id"] for i in items]) is not None
    # Med utrustning finns ingen extra post: befintliga kvitton orörda.
    cfg["heat_pump"] = {"enabled": True, "driver": "shelly"}
    items = v.build_items(cfg, {}, indoor_labels=["Hall"])
    assert not [i for i in items if i["id"] == "utrustning"]


# ---- onboarding-listan: exakt vad som saknas, rensar sig själv ----

def test_onboarding_sager_exakt_vad_som_saknas():
    assert [m["id"] for m in onboarding_status.missing({}, {})] == [
        "utrustning", "lastmatare", "sakring", "innetemp"]
    full = {"heat_pump": {"enabled": True, "driver": "shelly"},
            "power_meter": {"driver": "tibber_pulse"},
            "_fuse_in_file": True, "fuse": {"main_fuse_a": 25}}
    assert onboarding_status.missing(full, {}, has_indoor=True) == []
    # Autoheal: innegivaren på plats -> raden borta av sig själv.
    assert [m["id"] for m in onboarding_status.missing(
        full, {}, has_indoor=False)] == ["innetemp"]
    # Rent batterihus utan värme jagas inte om innegivare.
    bat = {"battery": {"enabled": True, "driver": "foxess",
                       "capacity_kwh": 10},
           "power_meter": {"entities": {"power_w": "sensor.m"}},
           "_fuse_in_file": True}
    assert onboarding_status.missing(bat, {}, has_indoor=False) == []
    # Säkring vald i inställningarna räknas, standardvärde gör det inte.
    assert "sakring" not in [m["id"] for m in onboarding_status.missing(
        full | {"_fuse_in_file": False}, {"fuse_choice": {"a": 20}},
        has_indoor=True)]


# ---- samlaren: gamla klienters sharp-lögn normaliseras, mejlet ärligt ----

def _facts(tags, steps=None, mode="sharp", commands=None):
    now = datetime.now(timezone.utc)
    return {"house": "4115abf3ba00d9fa", "first_seen": now - timedelta(days=1),
            "version": "d09ef8c", "last_seen": now, "ping_only": False,
            "tags": tags, "steps": steps or {"installed": 0},
            "commands": commands or {}, "mode": mode, "scan": None,
            "errors": [], "error_total": 0}


def test_samlare_sharp_utan_utrustning_ar_inte_skarpt():
    collector = _collector()
    f = _facts(["size:fuse_25A", "mode:sharp", "indoor:none",
                "entityhealth:sakring:default_unconfirmed"],
               steps={"installed": 0, "verification_opened": 12,
                      "sharp": 60})
    a = collector._assess_new_install(f, datetime.now(timezone.utc))
    assert a["sharp"] is False
    assert a["status"] == "stuck"
    assert a["missing"] == ["utrustning att styra", "elmätare",
                            "vald huvudsäkring", "innetemperaturgivare"]
    _subject, body = collector._new_install_mail(
        f, a, "d1", datetime.now(timezone.utc), "logg")
    assert "Saknas exakt: utrustning att styra, elmätare" in body
    assert "skarpt (verifierat)" not in body


def test_samlare_matare_via_steg_jagas_inte_och_skarpt_med_utrustning():
    collector = _collector()
    # Äldre klient: Pulse via drivrutin gav ingen mätartagg, men steget
    # meter_selected finns — mejlet ska inte påstå att mätare saknas.
    f = _facts(["heatpump:shelly", "mode:shadow", "indoor:ha_sensors_1"],
               steps={"installed": 0, "equipment_saved": 10,
                      "meter_selected": 20},
               mode="shadow")
    a = collector._assess_new_install(f, datetime.now(timezone.utc))
    assert "elmätare" not in a["missing"]
    # Skarpt med utrustning + kvitto är fortfarande skarpt.
    f = _facts(["heatpump:shelly", "meter:tibber_pulse", "mode:sharp",
                "indoor:ha_sensors_1"],
               steps={"installed": 0, "equipment_saved": 10,
                      "meter_selected": 20, "verification_approved": 30,
                      "sharp": 30, "first_command_ok": 40})
    a = collector._assess_new_install(f, datetime.now(timezone.utc))
    assert a["sharp"] is True and a["status"] == "ok" and a["missing"] == []


def test_samlare_effective_mode():
    collector = _collector()
    assert collector._effective_mode(["mode:sharp"], "sharp") == "shadow"
    assert collector._effective_mode(["solar:generic"], "sharp") == "shadow"
    assert collector._effective_mode(["heatpump:shelly"], "sharp") == "sharp"
    assert collector._effective_mode([], "sharp", cmd_ok=3) == "sharp"
    assert collector._effective_mode([], "shadow") == "shadow"
    assert collector._effective_mode([], None) is None
