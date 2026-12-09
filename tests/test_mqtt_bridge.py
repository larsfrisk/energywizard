"""MQTT med autodiscovery (mqtt_bridge.py): samma entitets-id som REST-sensorerna, en enhet "EnergyWizard",
tillgänglighet, och två brytare från HA."""
import json

import mqtt_bridge


def test_discovery_behaller_entitets_id_och_enhet():
    topic, p = mqtt_bridge.discovery_payload("sensor.smartbox_prisprognos",
                                             {"friendly_name": "Smartbox Prisprognos", "unit_of_measurement": "kr/kWh", "icon": "mdi:chart-bar", "idag": [1]})
    assert topic == "homeassistant/sensor/energywizard/smartbox_prisprognos/config"
    assert p["name"] == "Prisprognos" and p["unique_id"] == "energywizard_smartbox_prisprognos"
    assert p["default_entity_id"] == "sensor.smartbox_prisprognos" and p["object_id"] == "smartbox_prisprognos"
    assert p["unit_of_measurement"] == "kr/kWh" and p["availability_topic"] == "energywizard/status"
    assert p["device"]["identifiers"] == ["energywizard"] and "idag" not in p
    json.dumps(p)


def test_binar_sensor_och_brytare():
    _, p = mqtt_bridge.discovery_payload("binary_sensor.smartbox_elbil_laddar_fran_natet", {"friendly_name": "Elbil laddar"})
    assert p["payload_on"] == "on"
    topic, s = mqtt_bridge.switch_payload("shadow_mode")
    assert topic.startswith("homeassistant/switch/energywizard/") and s["command_topic"] == "energywizard/switch/shadow_mode/set"


def test_av_utan_broker(monkeypatch, tmp_path):
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.delenv("MQTT_HOST", raising=False)
    assert mqtt_bridge.config() is None
    assert mqtt_bridge.publish({"sensor.smartbox_puls": ("x", {})}) is False      # ha_publisher använder REST
    ew_settings.update(mqtt_host="192.168.1.10", mqtt_user="ew")
    assert mqtt_bridge.config() == {"host": "192.168.1.10", "port": 1883, "user": "ew", "password": None}


def test_alla_id_ar_ascii():
    for key in mqtt_bridge.SWITCHES:
        _, s = mqtt_bridge.switch_payload(key)
        assert s["default_entity_id"].isascii() and s["command_topic"].isascii()


def test_bilens_laddlage_som_vaeljare_i_ha():
    """#557: varje bil får en väljare (Auto, Ladda nu, Pausa) som Bil-kortet visar som knappar."""
    topic, p = mqtt_bridge.car_select_payload("nissan", "Nissan Leaf")
    assert topic == "homeassistant/select/energywizard/energywizard_ev_nissan_mode/config"
    assert p["options"] == ["Auto", "Ladda nu", "Pausa"] and p["default_entity_id"] == "select.energywizard_ev_nissan_mode"
    assert p["command_topic"] == "energywizard/select/ev_nissan/set" and p["state_topic"] == "energywizard/select/ev_nissan/state"
    json.dumps(p)


def test_laddlage_ur_overstyrningarna():
    assert mqtt_bridge.car_mode("tesla", {}) == "Auto"
    assert mqtt_bridge.car_mode("tesla", {"tesla_force_amps": "16"}) == "Ladda nu"
    assert mqtt_bridge.car_mode("tesla", {"tesla_hold": "on"}) == "Pausa"
    assert mqtt_bridge.car_mode("tesla", {"tesla_hold": "on", "tesla_force_amps": "16"}) == "Ladda nu"     # tvång går före spärr


def test_knapparna_sätter_samma_overstyrningar_som_appen():
    got = {}
    assert mqtt_bridge.apply_car_mode("tesla", "Ladda nu", 16, got.__setitem__) is True
    assert got["tesla_force_amps"] == "16" and got["tesla_hold"] == "off" and got["tesla_charge_now_target"] == ""
    got.clear()
    assert mqtt_bridge.apply_car_mode("tesla", "Pausa", 16, got.__setitem__) and got["tesla_hold"] == "on" and got["tesla_force_amps"] == "0"
    got.clear()
    assert mqtt_bridge.apply_car_mode("tesla", "Auto", 16, got.__setitem__)
    assert got["tesla_hold"] == "off" and got["tesla_force_amps"] == "0" and got["force_ev_recalc"] == "true"
    got.clear()
    assert mqtt_bridge.apply_car_mode("tesla", "Köp en ny bil", 16, got.__setitem__) is False and got == {}      # okänt: ingenting ändras


def test_hemma_eller_borta_som_vaeljare_i_ha():
    """#557: Hemmet och Värme visar Hemma och Borta från samma inställning som appen."""
    topic, p = mqtt_bridge.away_select_payload()
    assert topic == "homeassistant/select/energywizard/energywizard_away_mode/config"
    assert p["options"] == ["Hemma", "Borta"] and p["default_entity_id"] == "select.energywizard_away_mode"
    assert p["command_topic"] == "energywizard/select/away/set" and p["json_attributes_topic"] == "energywizard/select/away/attributes"
    json.dumps(p)
    assert mqtt_bridge.away_label(False) == "Hemma" and mqtt_bridge.away_label(True) == "Borta"


def test_bortaknapparna_satter_samma_installning_som_appen():
    got = []
    assert mqtt_bridge.apply_away_mode("Borta", got.append) and got == [True]
    got.clear()
    assert mqtt_bridge.apply_away_mode("Hemma", got.append) and got == [False]
    got.clear()
    assert mqtt_bridge.apply_away_mode("Varm", got.append) is False and got == []


def test_borta_visar_varfor_borvardet_inte_skickas():
    assert mqtt_bridge.away_block({}, False) == ""
    assert mqtt_bridge.away_block({}, True) == "shadow"
    assert mqtt_bridge.away_block({"pump_smart_mode": "manual"}, True) == "manual"
def test_varmens_lage_som_vaeljare_i_ha():
    """#557: Värme-kortet visar Auto, Varm och Sänkt från samma överstyrning som appen."""
    topic, p = mqtt_bridge.heat_select_payload()
    assert topic == "homeassistant/select/energywizard/energywizard_heat_mode/config"
    assert p["options"] == ["Auto", "Varm", "Sänkt"] and p["default_entity_id"] == "select.energywizard_heat_mode"
    assert p["command_topic"] == "energywizard/select/heat/set" and p["json_attributes_topic"] == "energywizard/select/heat/attributes"
    json.dumps(p)
    assert mqtt_bridge.heat_mode({}) == "Auto"
    assert mqtt_bridge.heat_mode({"heat": "on"}) == "Varm"
    assert mqtt_bridge.heat_mode({"heat": "off"}) == "Sänkt"
    assert mqtt_bridge.heat_mode({"heat": "något annat"}) == "Auto"


def test_varmeknapparna_satter_samma_overstyrning_som_appen():
    got = {}
    assert mqtt_bridge.apply_heat_mode("Varm", got.__setitem__) and got["heat"] == "on"
    got.clear()
    assert mqtt_bridge.apply_heat_mode("Sänkt", got.__setitem__) and got["heat"] == "off"
    got.clear()
    assert mqtt_bridge.apply_heat_mode("Auto", got.__setitem__) and got["heat"] == "auto"
    got.clear()
    assert mqtt_bridge.apply_heat_mode("Hemma", got.__setitem__) is False and got == {}


def test_varme_visar_varfor_laget_inte_nar_pumpen():
    assert mqtt_bridge.heat_block({}, False) == ""
    assert mqtt_bridge.heat_block({}, True) == "shadow"
    assert mqtt_bridge.heat_block({"pump_smart_mode": "manual"}, True) == "manual"     # manuellt läge vinner över skuggan


def test_varmens_valjare_finns_bara_nar_pumpen_ar_pa(tmp_path, monkeypatch):
    path = tmp_path / "house.yaml"
    path.write_text("house_id: test\nheat_pump:\n  enabled: false\n", encoding="utf-8")
    monkeypatch.setattr(mqtt_bridge, "_HOUSE_CFG", str(path))
    assert mqtt_bridge.heat_enabled() is False
    path.write_text("house_id: test\nheat_pump:\n  enabled: true\n  driver: generic_climate\n", encoding="utf-8")
    assert mqtt_bridge.heat_enabled() is True


def test_kommandot_skrivs_i_historiken_med_vem():
    from contextlib import contextmanager
    rows = []

    class Cur:
        def execute(self, sql, args=None):
            rows.append((sql, args))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Conn:
        def cursor(self):
            return Cur()

        def commit(self):
            rows.append(("commit", None))

    @contextmanager
    def fake_db():
        yield Conn()

    mqtt_bridge.remember_command("Hemma eller borta: Borta", fake_db)
    assert ("Home Assistant", "Hemma eller borta: Borta") in [r[1] for r in rows if r[1]]
    mqtt_bridge.remember_command("Värme: Varm", fake_db)
    assert ("Home Assistant", "Värme: Varm") in [r[1] for r in rows if r[1]]


def test_kommandon_journalfors_med_kalla_enhet_och_lage():
    """#557 restpunkt: apply_* rapporterar källa/enhet/läge till journalen, även avvisade, utan att styrningen ändras."""
    events, got = [], {}
    assert mqtt_bridge.apply_car_mode("tesla", "Ladda nu", 16, got.__setitem__, journal=events.append)
    assert got["tesla_force_amps"] == "16"
    assert events == [{"source": "Home Assistant via MQTT", "device": "tesla", "mode": "Ladda nu",
                       "accepted": True, "reason": ""}]
    events.clear(); got.clear()
    assert mqtt_bridge.apply_car_mode("tesla", "Köp en ny bil", 16, got.__setitem__, journal=events.append) is False
    assert got == {} and events[0]["accepted"] is False and events[0]["reason"] == "okänt laddläge"
    events.clear()
    assert mqtt_bridge.apply_away_mode("Borta", lambda on: None, journal=events.append)
    assert events[0]["device"] == "Hemmet" and events[0]["mode"] == "Borta" and events[0]["accepted"] is True
    events.clear()
    assert mqtt_bridge.apply_heat_mode("Varmt", got.__setitem__, journal=events.append) is False
    assert events[0]["device"] == "Värme" and events[0]["accepted"] is False


def test_journalfel_faller_inte_kommandot():
    def boom(_ev):
        raise RuntimeError("databasen nere")
    got = {}
    assert mqtt_bridge.apply_heat_mode("Varm", got.__setitem__, journal=boom) is True and got["heat"] == "on"


def test_journal_command_skriver_kalla_och_avvisande_i_historiken():
    from contextlib import contextmanager
    rows = []

    class Cur:
        def execute(self, sql, args=None):
            rows.append((sql, args))
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class Conn:
        def cursor(self):
            return Cur()
        def commit(self):
            pass

    @contextmanager
    def fake_db():
        yield Conn()

    assert mqtt_bridge.journal_command("Tesla (tesla): laddläge", "Pausa", get_db=fake_db) == "Tesla (tesla): laddläge: Pausa"
    assert ("Home Assistant via MQTT", "Tesla (tesla): laddläge: Pausa") in [r[1] for r in rows if r[1]]
    rows.clear()
    txt = mqtt_bridge.journal_command("Okänd bil (x): laddläge", "Auto", accepted=False,
                                      reason="bilen finns inte i installationen", get_db=fake_db)
    assert txt.startswith("Avvisat kommando") and "bilen finns inte" in txt
    assert ("Home Assistant via MQTT", txt) in [r[1] for r in rows if r[1]]
    # control_journal (planuppföljning per minut) ska inte få kommandorader
    assert not any("control_journal" in (r[0] or "") for r in rows)


def test_sommarstrategi_som_vaeljare_i_ha():
    """#557: Värme-kortet visar sommarstrategin från samma överstyrning som motorn läser."""
    topic, p = mqtt_bridge.summer_strategy_payload()
    assert topic == "homeassistant/select/energywizard/energywizard_summer_strategy/config"
    assert p["options"] == ["Endast varmvatten", "Sänkt värmestopp", "Av"]
    assert p["default_entity_id"] == "select.energywizard_summer_strategy"
    assert p["command_topic"] == "energywizard/select/summer_strategy/set"
    assert p["state_topic"] == "energywizard/select/summer_strategy/state"
    json.dumps(p)
    assert mqtt_bridge.summer_strategy({}) == "Endast varmvatten"          # motorns standard (hot_water)
    assert mqtt_bridge.summer_strategy({"summer_mode_strategy": "heat_stop"}) == "Sänkt värmestopp"
    assert mqtt_bridge.summer_strategy({"summer_mode_strategy": "off"}) == "Av"
    assert mqtt_bridge.summer_strategy({"summer_mode_strategy": "något annat"}) == "Av"   # okänt gör ingenting i motorn


def test_sommarstrategiknapparna_satter_motorns_overstyrning_och_journalfors():
    events, got = [], {}
    for option, value in (("Endast varmvatten", "hot_water"), ("Sänkt värmestopp", "heat_stop"), ("Av", "off")):
        got.clear(); events.clear()
        assert mqtt_bridge.apply_summer_strategy(option, got.__setitem__, journal=events.append)
        assert got == {"summer_mode_strategy": value}
        assert events == [{"source": "Home Assistant via MQTT", "device": "Värme: sommarstrategi",
                           "mode": option, "accepted": True, "reason": ""}]
    got.clear(); events.clear()
    assert mqtt_bridge.apply_summer_strategy("Auto", got.__setitem__, journal=events.append) is False
    assert got == {} and events[0]["accepted"] is False and events[0]["reason"] == "okänd strategi"


def test_sommarstrategins_tillstand_publiceras_bara_med_pump(monkeypatch):
    import logger
    sent = []
    client = type("C", (), {"publish": lambda self, topic, payload, retain=False: sent.append((topic, payload, retain))})()
    monkeypatch.setattr(logger, "get_all_overrides", lambda: {"summer_mode_strategy": "heat_stop"})
    monkeypatch.setattr(mqtt_bridge, "heat_enabled", lambda: True)
    mqtt_bridge._publish_summer_strategy(client)
    assert sent == [("energywizard/select/summer_strategy/state", "Sänkt värmestopp", True)]
    sent.clear()
    monkeypatch.setattr(mqtt_bridge, "heat_enabled", lambda: False)
    mqtt_bridge._publish_summer_strategy(client)
    assert sent == []
