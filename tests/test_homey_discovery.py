"""#1046: Homey-upptäckt - förslag ur enhetslistan, aldrig lås/larm, aldrig nyckeln."""
import homey_discovery as hd
from drivers.homey import HomeyClient


DEVICES = {
    "vp1": {"name": "Värmepump", "class": "thermostat",
            "capabilitiesObj": {"target_temperature": {"value": 21, "setable": True},
                                "measure_temperature": {"value": 20.5}}},
    "spa1": {"name": "Spabad", "class": "heater",
             "capabilitiesObj": {"target_temperature": {"value": 37, "setable": True}}},
    "ev1": {"name": "Zaptec Go", "class": "evcharger",
            "capabilitiesObj": {"evcharger_charging": {"value": False, "setable": True},
                                "measure_power": {"value": 0}}},
    "bat1": {"name": "Batteri", "class": "battery",
             "capabilitiesObj": {"measure_battery": {"value": 55}, "measure_power": {"value": 100}}},
    "lock1": {"name": "Ytterdörr", "class": "lock", "capabilitiesObj": {"locked": {"value": True, "setable": True}}},
    "lamp": {"name": "Lampa", "class": "light", "capabilitiesObj": {"onoff": {"value": True, "setable": True}}},
}


def test_suggestions_map_sections_and_skip_locks():
    out = hd.suggest(DEVICES)
    by_id = {d["device_id"]: d for d in out}
    assert set(by_id) == {"vp1", "spa1", "ev1", "bat1"}
    assert by_id["vp1"]["section"] == "heat_pump" and by_id["vp1"]["can_control"] is True
    assert by_id["spa1"]["section"] == "spa"
    assert by_id["ev1"]["section"] == "charger" and by_id["ev1"]["can_control"] is True
    assert by_id["bat1"]["can_control"] is False
    assert all(d["verified"] is False for d in out)
    assert "control_unverified: false" in by_id["vp1"]["yaml"]
    assert "driver: homey" in by_id["ev1"]["yaml"] and "device_id: ev1" in by_id["ev1"]["yaml"]


def test_snippet_is_valid_yaml_for_house_config():
    import yaml
    for d in hd.suggest(DEVICES):
        doc = yaml.safe_load(d["yaml"])
        assert isinstance(doc, dict) and len(doc) == 1


def test_scan_without_env_is_not_configured():
    assert hd.scan(HomeyClient(base_url="", api_key="")) == {"configured": False, "reachable": False, "devices": []}


def test_scan_never_returns_key():
    class Resp:
        status_code = 200
        def json(self):
            return DEVICES

    class Sess:
        def get(self, *a, **kw):
            return Resp()

    res = hd.scan(HomeyClient(base_url="192.168.1.9", api_key="hemlig-nyckel-123", session=Sess(), cache_ttl_s=0))
    assert res["configured"] and res["reachable"] and len(res["devices"]) == 4
    assert "hemlig-nyckel-123" not in repr(res)


def test_names_are_sanitized_in_snippet():
    out = hd.suggest({"x": {"name": "Pump\n  evil: true", "class": "thermostat",
                            "capabilitiesObj": {"target_temperature": {"setable": True}}}})
    import yaml
    doc = yaml.safe_load(out[0]["yaml"])
    assert "evil" not in doc["heat_pump"]
