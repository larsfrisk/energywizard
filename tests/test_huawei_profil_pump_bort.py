"""Anton Solinen 2026-12-17: Sök i mitt hem kände inte igen Huawei
("Batterier / Huawei / Okänd enhet") eftersom profilistan saknade Huawei,
Zaptec och Polestar - drivrutinerna fanns i skanningen men inte profilerna.
Och värmepumpen gick inte att ta bort: sparad pump behölls alltid vid
Spara, det fanns inget uttryckligt borttagningsval."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))

import home_search
import house_config


def test_huawei_batteri_kanns_igen():
    device = {"kind": "battery", "name": "Batterier", "maker": "Huawei",
              "paths": [{"source": "ha", "detail": "huawei"}]}
    profile = home_search.match_profile(device)
    assert profile and profile["id"] == "huawei_luna"
    assert profile["driver"] == "huawei"
    assert "parameter configuration" in profile["pitfalls"]


def test_zaptec_och_polestar_kanns_igen():
    zap = home_search.match_profile(
        {"kind": "charger", "name": "Zaptec Go 2", "maker": "Zaptec", "paths": []})
    assert zap and zap["id"] == "zaptec"
    pol = home_search.match_profile(
        {"kind": "car", "name": "Polestar", "maker": "Polestar", "paths": []})
    assert pol and pol["id"] == "polestar"


def test_huawei_telefon_blir_inte_batteri():
    # Samma tillverkare, fel sort: profilen ska inte matcha en bil/telefon.
    assert home_search.match_profile(
        {"kind": "car", "name": "Huawei P60", "maker": "Huawei", "paths": []}) is None


def test_okand_enhet_far_fortfarande_vag_framat():
    devices = home_search.dedupe([{
        "kind": "battery", "name": "Batterier", "maker": "Huawei",
        "paths": [{"source": "ha", "can_control": True, "detail": "huawei"}]}])
    assert devices[0]["profile"]["id"] == "huawei_luna"
    assert devices[0]["guidance"] is None


def test_varmepump_kan_tas_bort_uttryckligen():
    existing = {"heat_pump": {"enabled": True, "driver": "generic_climate",
                              "entities": {"climate": "climate.pump"}},
                "fuse": {"main_fuse_a": 20}}
    generated = {"heat_pump": {"enabled": False}}
    # Utan uttryckligt val behålls pumpen (Modbus-pump som inte syns i HA).
    kept = house_config.running_config_for_download(
        existing, generated, heat_pump_selected=False)
    assert kept["heat_pump"]["enabled"] is True
    # Med uttryckligt val tas den bort helt, även i merge vid Spara.
    removed = house_config.running_config_for_download(
        existing, generated, heat_pump_selected=False, heat_pump_remove=True)
    assert removed["heat_pump"] == {"enabled": False}
    merged = house_config.merge_setup_config(existing, removed,
                                             heat_pump_remove=True)
    assert merged["heat_pump"] == {"enabled": False}
    assert merged["fuse"] == {"main_fuse_a": 20}
