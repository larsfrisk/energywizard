"""Sök i mitt hem A: #1012 #1013 #1014 #1016 #1018, syntetiskt."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import home_search as hs


def thermia_ha(**over):
    device = {"kind": "heat_pump", "name": "Thermia värmepump",
              "maker": "Thermia", "model": "Diplomat", "ip": "192.168.1.40",
              "paths": [{"source": "ha", "can_read": True,
                         "can_control": False, "local": True,
                         "live_value": 21.5, "unit": "°C"}]}
    device.update(over)
    return device


def thermia_modbus():
    return hs.modbus_candidates([{"ip": "192.168.1.40",
                                  "model": "Diplomat"}])[0]


def test_samma_enhet_tva_vagar_ett_kort_modbus_foreslas():
    devices = hs.dedupe([thermia_ha(), thermia_modbus()])
    assert len(devices) == 1
    device = devices[0]
    assert [p["source"] for p in device["paths"]] == ["ha", "modbus"]
    rec = device["recommendation"]
    assert rec["owner"] == "modbus"
    assert rec["reserve"] == ["ha"]
    assert "bara läsa" in rec["why"]
    assert "aldrig en andra skrivare" in rec["never_double"]


def test_komplett_lokal_ha_vinner_och_agare_kan_flyttas():
    ha = thermia_ha()
    ha["paths"][0]["can_control"] = True
    device = hs.dedupe([ha, thermia_modbus()])[0]
    assert device["recommendation"]["owner"] == "ha"
    moved = hs.apply_owner(device, "modbus")
    assert moved["ok"]
    assert moved["recommendation"]["owner"] == "modbus"
    assert moved["recommendation"]["reserve"] == ["ha"]
    assert not hs.apply_owner(device, "mqtt")["ok"]


def test_moln_ha_forlorar_mot_lokal_modbus():
    ha = thermia_ha()
    ha["paths"][0].update(can_control=True, local=False, cloud=True)
    device = hs.dedupe([ha, thermia_modbus()])[0]
    assert device["recommendation"]["owner"] == "modbus"
    assert "molnet" in device["recommendation"]["why"]


def test_osaker_dedupe_marks_och_skuggforst():
    a = {"kind": "solar", "name": "Growatt", "maker": "Growatt",
         "paths": [{"source": "ha", "live_value": 2400, "unit": "W"}]}
    b = {"kind": "solar", "name": "Growatt växelriktare",
         "maker": "Growatt",
         "paths": [{"source": "mqtt", "live_value": 2410, "unit": "W",
                    "availability": True}]}
    devices = hs.dedupe([a, b])
    assert len(devices) == 1
    assert devices[0]["uncertain"] is True
    assert devices[0]["recommendation"]["shadow_first"] is True


def test_mqtt_discovery_och_availability():
    messages = [
        {"topic": "homeassistant/sensor/thermiq_1/config",
         "payload": '{"name": "ThermIQ pump", "device": '
                    '{"manufacturer": "ThermIQ", "model": "Room2"}}'},
        {"topic": "homeassistant/sensor/thermiq_1/availability",
         "payload": "online"},
        {"topic": "zigbee2mqtt/Garaget",
         "payload": '{"temperature": 19}'},
        {"topic": "homeassistant/sensor/energywizard_x/config",
         "payload": '{"name": "EnergyWizard"}'},
    ]
    devices = hs.mqtt_candidates(messages)
    names = [d["name"] for d in devices]
    assert "ThermIQ pump" in names
    assert "EnergyWizard" not in names
    thermiq = next(d for d in devices if d["name"] == "ThermIQ pump")
    assert thermiq["kind"] == "heat_pump"


def test_mqtt_utan_broker_sager_det_rakt():
    result = hs.probe_mqtt(None)
    assert not result["ok"]
    assert "Ingen MQTT-broker" in result["why"]


def test_ssdp_och_mdns_parse():
    device = hs.parse_ssdp(
        "HTTP/1.1 200 OK\r\nSERVER: HomeWizard P1\r\n"
        "ST: urn:schemas-upnp-org:device:Basic:1\r\n", "192.168.1.50")
    assert device["kind"] == "meter"
    assert device["ip"] == "192.168.1.50"
    query = hs.mdns_query()
    assert query[4:6] == b"\x00\x01"
    names = hs.parse_mdns_names(b"\x05shelly._http._tcp.local\x00")
    assert names and "shelly" in names[0]


def test_docker_bridge_sags_rakt():
    hint = hs.docker_bridge_hint(["172.17.0.2"], "192.168.1.10")
    assert hint and hint["blocked"]
    assert "host network" in hint["action"]
    assert hs.docker_bridge_hint(["192.168.1.20"], "192.168.1.10") is None


def test_energipanel_ateranvands_med_kalla():
    prefs = {"energy_sources": [
        {"type": "grid",
         "flow_from": [{"stat_energy_from": "sensor.pulse_import"}],
         "flow_to": [{"stat_energy_to": "sensor.pulse_export"}]},
        {"type": "solar", "stat_energy_from": "sensor.growatt_total"},
        {"type": "battery", "stat_energy_from": "sensor.batt_in",
         "stat_energy_to": "sensor.batt_out"}]}
    rows = hs.energy_panel_suggestions(prefs)
    assert {r["role"] for r in rows} == {
        "grid_import", "grid_export", "solar", "battery_in", "battery_out"}
    assert all(r["source"] == "Home Assistants energipanel" for r in rows)


def test_sakring_och_storlekar_foreslas_inte_gissas_tyst():
    fuse = hs.fuse_suggestion({"max_current_a": 25, "phases": 3})
    assert fuse["fuse_a"] == 25
    assert "Stämmer huvudsäkringen" in fuse["why"]
    assert hs.fuse_suggestion({}) is None
    sizes = hs.size_suggestions({"solar_kwp": 16.0})
    assert sizes[0]["value"] == 16.0
    assert "Stämmer det?" in sizes[0]["why"]


def test_kanda_fakta_fran_ha():
    facts = hs.known_house_facts(
        {"country": "SE", "time_zone": "Europe/Stockholm",
         "currency": "SEK", "unit_system": {"length": "km"}},
        {"place_name": "Taberg", "price_area": "SE3"})
    assert facts["place_name"] == "Taberg"
    assert facts["price_area"] == "SE3"
    assert facts["time_zone"] == "Europe/Stockholm"


def test_historikbevis_fangar_fel_val():
    good = hs.analyze_history([500, 2000, -1500, 3000, 800], "W")
    assert good["ok"]
    energy = hs.analyze_history([1, 2, 3, 4, 5], "kWh")
    assert not energy["ok"] and "energi" in energy["why"]
    forecast = hs.analyze_history([0, 0, 0, 0, 0], "W", role="solar")
    assert not forecast["ok"]
    little = hs.analyze_history([100], "W")
    assert not little["ok"]


def test_jamfor_matare_och_dubblettstopp():
    rows = hs.compare_meters([
        {"entity": "sensor.pulse", "name": "Pulse",
         "series": [1000, -2000, 5000, 3000]},
        {"entity": "sensor.easee", "name": "Easee",
         "series": [0, 7000, 7000, 0]}])
    assert rows[0]["entity"] in ("sensor.pulse", "sensor.easee")
    pulse = next(r for r in rows if r["entity"] == "sensor.pulse")
    assert pulse["role"] in ("main", "main_maybe")
    warnings = hs.duplicate_warning([
        {"kind": "charger", "name": "Easee", "serial": "EH123"},
        {"kind": "charger", "name": "Easee igen", "serial": "EH123"}])
    assert len(warnings) == 1


def test_summa_hjalpare_anton_fallet():
    plan = hs.sum_helper_plan(["sensor.growatt_1", "sensor.growatt_2"])
    assert plan["ok"]
    assert "sensor.growatt_1" in plan["template"]
    assert plan["marked"] == "Skapad av EnergyWizard"
    assert plan["undo"]
    assert not hs.sum_helper_plan(["sensor.ett"])["ok"]
    assert not hs.sum_helper_plan(["sensor.a; rm -rf", "sensor.b"])["ok"]


def test_provokation_hittar_rord_entitet():
    result = hs.provocation_result(
        {"sensor.a": 100, "sensor.b": 200},
        {"sensor.a": 7100, "sensor.b": 210})
    assert result["ok"]
    assert result["moved"][0]["entity"] == "sensor.a"


def test_forkontroll_ger_atgard_och_lank():
    rows = hs.precheck({"ha_reachable": False, "disk": True})
    assert rows[0]["check"] == "ha_reachable"
    assert rows[0]["action"]
    assert rows[0]["ha_link"]


def test_supportpaket_utan_hemligheter():
    package = hs.support_package(
        "1.2.3", {"ha_token": False},
        {"devices": hs.dedupe([thermia_ha(), thermia_modbus()])},
        {"token": "hemlig", "latitude": 57.68,
         "note": "pump 192.168.1.40 token abc123"},
        ["Bearer xyz789 fel"])
    text = str(package)
    for secret in ("hemlig", "57.68", "192.168.1.40", "abc123", "xyz789"):
        assert secret not in text


def test_snapshot_och_demohus():
    snap = hs.config_snapshot({"heat_pump": {"driver": "thermia_husdata"}})
    assert snap["sha256"]
    assert snap["config"]["heat_pump"]["driver"] == "thermia_husdata"
    demo = hs.demo_house()
    assert demo["demo"] is True
    assert len(demo["devices"]) == 2
    assert demo["devices"][0]["recommendation"]["owner"] == "modbus"


def test_profiler_och_okand_vag_framat():
    device = hs.dedupe([thermia_modbus()])[0]
    assert device["profile"]["id"] == "husdata_thermia"
    assert device["profile"]["verified_houses"] >= 1
    unknown = hs.dedupe([{"kind": "heat_pump", "name": "Mystisk pump",
                          "paths": [{"source": "ha"}]}])[0]
    assert unknown["profile"] is None
    assert len(unknown["guidance"]["wanted"]) == 3


def test_anonymt_fingeravtryck_utan_husdata():
    device = hs.dedupe([thermia_ha(serial="ABC123456"),
                         thermia_modbus()])[0]
    finger = hs.anonymized_fingerprint(device)
    text = str(finger)
    for secret in ("ABC123456", "192.168.1.40", "Thermia värmepump"):
        assert secret not in text
    assert finger["profile"] == "husdata_thermia"


def test_search_home_orkestrering():
    result = hs.search_home(
        ha_devices=[thermia_ha()],
        mqtt_result={"ok": False, "devices": [], "why": "ingen broker"},
        modbus_found=[{"ip": "192.168.1.40", "model": "Diplomat"}],
        lan_results=[{"ok": True, "devices": [], "why": "tomt"}],
        energy_prefs={"energy_sources": [
            {"type": "solar", "stat_energy_from": "sensor.sol"}]},
        checks={"ha_reachable": True})
    assert len(result["devices"]) == 1
    assert result["energy_panel"][0]["entity"] == "sensor.sol"
    assert "läser bara" in result["consent"]


def test_mqtt_av_med_flit_ar_inte_fel():
    """Ingen broker inställd = configured False, förkontrollen varnar inte."""
    import home_search as hs2
    result = hs2.probe_mqtt(None)
    assert result["configured"] is False and result["ok"] is False
