"""Del A av Testa ditt system: läsningar av allt som valts i installationen (system_check.py)."""
from datetime import datetime, timedelta, timezone

import system_check as sc

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


def S(state, unit=None, age_min=1, **attrs):
    a = dict(attrs)
    if unit:
        a["unit_of_measurement"] = unit
    return {"state": state, "attributes": a, "last_updated": (NOW - timedelta(minutes=age_min)).isoformat()}


CFG = {
    "heat_pump": {"enabled": True, "driver": "ha_entities", "entities": {
        "indoor_temp": "sensor.inne", "outdoor_temp": "sensor.ute", "power_w": ["sensor.p1", "sensor.p2"]}},
    "spa": {"enabled": True, "driver": "gecko", "entities": {"current_temp": "sensor.badtemp", "climate": "climate.bad"}},
    "evs": [{"id": "tesla", "name": "Tesla", "entities": {"soc": "sensor.soc", "wake_button": "button.wake"},
             "charger": {"entities": {"current_a": "sensor.strom", "status": "sensor.status"}}}],
}
STATES = {"sensor.inne": S("21.5", "°C"), "sensor.ute": S("-2.0", "°C"), "sensor.p1": S("1200", "W"), "sensor.p2": S("0.3", "kW"),
          "sensor.badtemp": S("38.5", "°C"), "climate.bad": S("auto", current_temperature=38.5),
          "sensor.soc": S("62", "%"), "button.wake": S("unknown"), "sensor.strom": S("0", "A"), "sensor.status": S("awaiting_start")}


def _g(groups, name):
    return next(g for g in groups if g["device"] == name)


def test_allt_friskt_ger_inga_fel_men_laddbox_utan_effekt_varnas():
    gs = sc.check_entities(CFG, STATES, NOW)
    assert [g["device"] for g in gs][:3] == ["Värmepump", "Spabad", "Tesla"]
    assert _g(gs, "Värmepump")["worst"] == sc.OK and _g(gs, "Tesla")["worst"] == sc.OK        # knappen 'unknown' är normalt
    box = _g(gs, "Laddbox, Tesla")
    assert box["worst"] == sc.WARN and any("0 kr" in i["note"] for i in box["items"])          # #578


def test_saknad_otillganglig_och_icke_numerisk_entitet():
    st = dict(STATES); st.pop("sensor.ute"); st["sensor.inne"] = S("unavailable"); st["sensor.p1"] = S("heat")
    gs = sc.check_entities(CFG, st, NOW)
    notes = {i["label"]: i for i in _g(gs, "Värmepump")["items"]}
    assert notes["Utetemperatur"]["status"] == sc.FAIL and "Finns inte" in notes["Utetemperatur"]["note"]
    assert notes["Innetemperatur"]["status"] == sc.FAIL and "unavailable" in notes["Innetemperatur"]["note"]
    assert any(i["status"] == sc.FAIL and "inte ett tal" in i["note"] for i in _g(gs, "Värmepump")["items"])
    assert _g(gs, "Värmepump")["worst"] == sc.FAIL


def test_orimliga_varden_och_gammal_data_varnas():
    st = dict(STATES); st["sensor.inne"] = S("250", "°C"); st["sensor.ute"] = S("-2.0", "°C", age_min=1500); st["sensor.soc"] = S("162", "%")
    gs = sc.check_entities(CFG, st, NOW)
    it = {i["label"]: i for i in _g(gs, "Värmepump")["items"]}
    assert it["Innetemperatur"]["status"] == sc.WARN and "Orimlig" in it["Innetemperatur"]["note"]
    assert it["Utetemperatur"]["status"] == sc.WARN and "uppdaterad" in it["Utetemperatur"]["note"]
    assert any(i["status"] == sc.WARN and "0 till 100" in i["note"] for i in _g(gs, "Tesla")["items"])


def test_climate_entitet_som_temperatur_lases_ur_attribut():
    cfg = {"spa": {"enabled": True, "driver": "gecko", "entities": {"current_temp": "climate.bad"}}}
    gs = sc.check_entities(cfg, {"climate.bad": S("heat", current_temperature=37.0)}, NOW)
    assert _g(gs, "Spabad")["worst"] == sc.OK
    gs = sc.check_entities(cfg, {"climate.bad": S("heat")}, NOW)
    assert _g(gs, "Spabad")["worst"] == sc.WARN


def test_avstangd_sektion_och_saknade_obligatoriska_val():
    cfg = {"heat_pump": {"enabled": False, "entities": {"indoor_temp": "sensor.x"}},
           "spa": {"enabled": True, "driver": "gecko", "entities": {}},
           "battery": {"enabled": True, "driver": "generic", "control": "styr", "entities": {}}}
    gs = sc.check_entities(cfg, {}, NOW)
    names = [g["device"] for g in gs]
    assert "Värmepump" not in names
    assert _g(gs, "Spabad")["worst"] == sc.FAIL and _g(gs, "Batteri")["worst"] == sc.FAIL
    # Samarbete (standard): saknad laddnivåsensor varnar, felar inte.
    cfg["battery"]["control"] = "samarbete"
    gs = sc.check_entities(cfg, {}, NOW)
    assert _g(gs, "Batteri")["worst"] == sc.WARN


def test_drivrutinsrader_och_sammanfattning():
    g = sc.driver_rows("Värmepump (drivrutin)", {"indoor_temp": 21.0, "outdoor_temp": None}, [("indoor_temp", "Inne"), ("outdoor_temp", "Ute")])
    assert g["worst"] == sc.WARN and g["items"][0]["status"] == sc.OK
    assert sc.driver_rows("X", None, [])["worst"] == sc.FAIL
    s = sc.summarize([g])
    assert "2 läsningar" in s and "1 fungerar" in s and "1 varningar" in s
    assert sc.summarize([]) == "Inga entiteter att kontrollera."


def test_falsklarm_som_ska_vara_borta():
    cfg = {"spa": {"enabled": True, "driver": "gecko", "entities": {
        "current_temp": "sensor.bad", "target_temp": "sensor.mal", "safety": {"overcurrent": "binary_sensor.skydd", "power_exceeded": "binary_sensor.skydd2"}}},
        "evs": [{"id": "t", "name": "Tesla", "entities": {"charging_amps": "number.amps", "distance_to_arrival": "sensor.dist", "soc": "sensor.soc"},
                 "charger": {"entities": {"power_kw": "sensor.effekt", "current_a": "sensor.strom"}}}]}
    st = {"sensor.bad": S("38.5", "°C"), "sensor.mal": S("38.5", "°C", age_min=900), "binary_sensor.skydd": S("off"), "binary_sensor.skydd2": S("off"),
          "number.amps": S("16", "A", age_min=1000), "sensor.dist": S("unknown"), "sensor.soc": S("60", "%", age_min=200),
          "sensor.effekt": S("0", "kW", age_min=1200), "sensor.strom": S("0", "A", age_min=1200)}
    gs = sc.check_entities(cfg, st, NOW)
    bad = [(g["device"], i["label"], i["note"]) for g in gs for i in g["items"] if i["status"] != sc.OK and "0 kr" not in i["note"]]
    assert bad == [], bad


def test_riktig_gammal_data_varnas_fortfarande_efter_tolv_timmar():
    cfg = {"spa": {"enabled": True, "driver": "gecko", "entities": {"current_temp": "sensor.bad"}}}
    gs = sc.check_entities(cfg, {"sensor.bad": S("38.5", "°C", age_min=900)}, NOW)
    assert gs[0]["worst"] == sc.WARN and "uppdaterad" in gs[0]["items"][0]["note"]


def test_driver_status_offline_ar_fel_inte_ok():
    import system_check as sc
    group = sc.driver_rows("Laddbox (Zeekr), drivrutinens läsning",
                           {"status": "offline", "current_a": None, "power_kw": None},
                           [("status", "Status"), ("current_a", "Ström"), ("power_kw", "Effekt")])
    assert group["worst"] == sc.FAIL
    assert group["items"][0]["status"] == sc.FAIL
    assert "offline" in group["items"][0]["note"]
    group = sc.driver_rows("Laddbox", {"status": "charging"},
                           [("status", "Status")])
    assert group["worst"] == sc.OK


# #1129 (Tiilin): batteriets styrsteg anger tjänster (service: huawei_solar.…).
# En tjänst har samma form som ett entity-id men finns inte bland tillstånden,
# så systemtestet rapporterade tre falska "Service – Finns inte i Home Assistant".
BATTERY_SERVICES_CFG = {
    "battery": {"enabled": True, "driver": "generic", "control": "styr",
                "entities": {"soc": "sensor.bat_soc"},
                "modes": {"auto": {"service": "huawei_solar.stop_forcible_charge", "data": {"device_id": "abc"}},
                          "charge": {"service": "huawei_solar.forcible_charge_soc", "data": {"device_id": "abc"}},
                          "discharge": {"service": "huawei_solar.forcible_discharge", "data": {"device_id": "abc"}}}}}
HA_SERVICES = {"huawei_solar.stop_forcible_charge", "huawei_solar.forcible_charge_soc",
               "huawei_solar.forcible_discharge", "chargeamps.set_max_current", "switch.turn_on"}


def test_batteriets_tjanster_ar_inte_saknade_entiteter_1129():
    gs = sc.check_entities(BATTERY_SERVICES_CFG, {"sensor.bat_soc": S("55", "%")}, NOW, services=HA_SERVICES)
    items = _g(gs, "Batteri")["items"]
    assert _g(gs, "Batteri")["worst"] == sc.OK, items
    svc = [i for i in items if i["label"] == "Tjänst"]
    assert {i["entity"] for i in svc} == HA_SERVICES - {"chargeamps.set_max_current", "switch.turn_on"}
    assert all(i["status"] == sc.OK for i in svc)


def test_felstavad_tjanst_ar_ett_arligt_fel_med_namnet_1129():
    cfg = {"battery": {"enabled": True, "driver": "generic", "control": "styr",
                       "entities": {"soc": "sensor.bat_soc"},
                       "modes": {"charge": {"service": "huawei_solar.forcible_charg_soc", "data": {"device_id": "abc"}}}}}
    gs = sc.check_entities(cfg, {"sensor.bat_soc": S("55", "%")}, NOW, services=HA_SERVICES)
    svc = [i for i in _g(gs, "Batteri")["items"] if i["label"] == "Tjänst"]
    assert len(svc) == 1 and svc[0]["status"] == sc.FAIL
    assert "huawei_solar.forcible_charg_soc" in svc[0]["note"] and "finns inte" in svc[0]["note"]
    assert _g(gs, "Batteri")["worst"] == sc.FAIL


def test_ohamtbar_tjanstelista_varnar_men_felar_inte_1129():
    # Okänt är inte fel: utan tjänstelista får tjänster varken rapporteras som
    # saknade entiteter (Tiilins falska fel) eller tyst visas som OK.
    for services in (None,):
        gs = sc.check_entities(BATTERY_SERVICES_CFG, {"sensor.bat_soc": S("55", "%")}, NOW, services=services)
        items = _g(gs, "Batteri")["items"]
        assert not any(i["status"] == sc.FAIL for i in items), items
        svc = [i for i in items if i["label"] == "Tjänst"]
        assert len(svc) == 3 and all(i["status"] == sc.WARN for i in svc)
        assert all("Kunde inte kontrollera" in i["note"] for i in svc)
    # Utan services-argument alls (äldre anropare) gäller samma sak.
    gs = sc.check_entities(BATTERY_SERVICES_CFG, {"sensor.bat_soc": S("55", "%")}, NOW)
    assert not any(i["status"] == sc.FAIL for i in _g(gs, "Batteri")["items"])


def test_laddboxens_current_limit_service_kontrolleras_som_tjanst_1129():
    cfg = {"evs": [{"id": "bil", "name": "Bil", "entities": {"soc": "sensor.soc"},
                    "charger": {"entities": {"power_kw": "sensor.effekt"},
                                "current_limit_service": {"service": "chargeamps.set_max_current",
                                                          "field": "max_current"}}}]}
    st = {"sensor.soc": S("60", "%"), "sensor.effekt": S("0", "kW")}
    gs = sc.check_entities(cfg, st, NOW, services=HA_SERVICES)
    svc = [i for i in _g(gs, "Laddbox, Bil")["items"] if i["label"] == "Tjänst"]
    assert len(svc) == 1 and svc[0]["status"] == sc.OK and svc[0]["entity"] == "chargeamps.set_max_current"
    # Saknas tjänsten i HA (integrationen borttagen) är det ett fel, inte tyst.
    gs = sc.check_entities(cfg, st, NOW, services={"switch.turn_on"})
    svc = [i for i in _g(gs, "Laddbox, Bil")["items"] if i["label"] == "Tjänst"]
    assert svc[0]["status"] == sc.FAIL and "chargeamps.set_max_current" in svc[0]["note"]
