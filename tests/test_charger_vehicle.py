"""#597: en entitet namnger vilken bil som sitter i laddboxen. Utan entiteten är kopplingen som förut."""
from datetime import datetime, timezone

from drivers.charger import NullChargerDriver
from drivers.charger_generic import GenericChargerDriver
from ev_handshake import apply_named_vehicles, car_id_from_name, resolve_charger_allocations
from house_config import (
    build_charger_drivers, build_default_car_per_charger, build_physical_charger_drivers,
    charger_vehicle_entities,
)
from system_check import check_entities


CARS = {"leaf": "Leaf", "id4": "ID.4"}


def test_id_och_namn_traffar_ratt_bil():
    assert car_id_from_name("id4", CARS) == "id4"
    assert car_id_from_name("  ID.4 ", CARS) == "id4"
    assert car_id_from_name("leaf", CARS) == "leaf"


def test_tomt_okant_och_tvetydigt_namn_gissar_inte():
    assert car_id_from_name(None, CARS) is None
    assert car_id_from_name("", CARS) is None
    assert car_id_from_name("okänd", CARS) is None
    assert car_id_from_name("unknown", CARS) is None
    assert car_id_from_name("ingen bil", CARS) is None
    assert car_id_from_name("någon annan", CARS) is None
    assert car_id_from_name("Bil", {"a": "Bil", "b": "Bil"}) is None


def test_entiteten_ersatter_gissningen_och_slapper_bilen_fran_andra_boxen():
    guessed = resolve_charger_allocations(
        {"vanster": True, "hoger": True},
        {"leaf": True, "id4": True},
        {"vanster": None, "hoger": None},
        {"vanster": "leaf", "hoger": "id4"},
    )
    assert guessed == {"vanster": "leaf", "hoger": "id4"}
    named = apply_named_vehicles(guessed, {"vanster": "id4", "hoger": None})
    assert named == {"vanster": "id4", "hoger": None}


def test_samma_bil_pa_tva_entiteter_stannar_pa_den_forsta():
    out = apply_named_vehicles({"a": None, "b": None}, {"a": "id4", "b": "id4"})
    assert out == {"a": "id4", "b": None}


def test_box_utan_entitet_behaller_hemmabilen():
    cfg = {"evs": [{"id": "leaf", "name": "Leaf", "charger": {"id": "cc2", "driver": "generic",
                                                              "entities": {"switch": "switch.cc2"}}}]}
    assert build_default_car_per_charger(cfg) == {"cc2": "leaf"}
    assert charger_vehicle_entities(cfg) == {}
    assert isinstance(build_charger_drivers(cfg)["leaf"], GenericChargerDriver)


def test_vehicle_entity_tar_bort_hemmabilen():
    cfg = {"evs": [{"id": "leaf", "name": "Leaf",
                    "charger": {"id": "cc2", "driver": "generic", "vehicle_entity": " input_text.bil ",
                                "entities": {"switch": "switch.cc2"}}}]}
    assert build_default_car_per_charger(cfg) == {}
    assert charger_vehicle_entities(cfg) == {"cc2": "input_text.bil"}
    assert isinstance(build_physical_charger_drivers(cfg)["cc2"], GenericChargerDriver)


def test_ogiltig_vehicle_entity_raknas_inte():
    cfg = {"evs": [{"id": "leaf", "charger": {"id": "cc2", "driver": "generic", "vehicle_entity": "bilens namn"}}]}
    assert charger_vehicle_entities(cfg) == {}
    assert build_default_car_per_charger(cfg) == {"cc2": "leaf"}


def test_toppniva_utan_koppling_och_fast_car():
    cfg = {"evs": [{"id": "leaf", "name": "Leaf"}, {"id": "id4", "name": "ID.4"}],
           "chargers": [
               {"id": "vanster", "driver": "generic", "vehicle_entity": "input_text.vanster",
                "entities": {"status": "sensor.vanster"}},
               {"id": "hoger", "driver": "generic", "car": "leaf", "entities": {"status": "sensor.hoger"}},
           ]}
    assert set(build_physical_charger_drivers(cfg)) == {"vanster", "hoger"}
    assert build_default_car_per_charger(cfg) == {"hoger": "leaf"}
    assert charger_vehicle_entities(cfg) == {"vanster": "input_text.vanster"}
    assert isinstance(build_charger_drivers(cfg)["leaf"], NullChargerDriver)
    assert isinstance(build_charger_drivers(cfg)["id4"], NullChargerDriver)


def test_samma_id_under_bilen_vinner_over_toppnivan():
    cfg = {"evs": [{"id": "leaf", "charger": {"id": "x", "driver": "generic", "entities": {"switch": "switch.nested"}}}],
           "chargers": [{"id": "x", "driver": "generic", "vehicle_entity": "input_text.bil",
                         "entities": {"switch": "switch.top"}}]}
    drv = build_physical_charger_drivers(cfg)["x"]
    assert drv._e == {"switch": "switch.nested"}
    assert charger_vehicle_entities(cfg) == {}
    assert build_default_car_per_charger(cfg) == {"x": "leaf"}


def test_systemkollen_ser_toppnivans_entitet():
    cfg = {"chargers": [{"id": "vanster", "driver": "generic", "vehicle_entity": "input_text.vanster",
                         "entities": {"status": "sensor.vanster"}}]}
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    states = {"input_text.vanster": {"state": "ID.4", "last_updated": now.isoformat()},
              "sensor.vanster": {"state": "available", "last_updated": now.isoformat()}}
    groups = {g["device"]: g for g in check_entities(cfg, states, now)}
    row = next(i for i in groups["Laddbox, vanster"]["items"] if i["entity"] == "input_text.vanster")
    assert row["label"] == "Inkopplad bil"
    assert row["status"] == "ok"
