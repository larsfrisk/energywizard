"""Adapterkontraktet (docs/adapterkontrakt.md): varje drivrutin deklarerar
ärligt vad den kräver, kan läsa, kan styra och inte kan — och aggregation
av flera enheter ljuger aldrig med delsumma, rakt medel eller 0 för okänt.
"""
import json
import os

import jsonschema
import pytest

import adapter_contract as ac
import contracts
import ftw_discovery

ROOT = os.path.join(os.path.dirname(__file__), "..")
SCHEMA = contracts.schema("driver-adapter")
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def test_schema_is_valid_and_versioned():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["x-api-version"] == contracts.API_VERSION
    assert SCHEMA["$id"].endswith("driver-adapter.schema.json")


def test_every_bundled_ftw_driver_has_a_valid_declaration():
    catalog = ftw_discovery.catalog()
    assert len(catalog) >= 90
    for meta in catalog:
        decl = ac.ftw_declaration(meta)
        errors = list(VALIDATOR.iter_errors(decl))
        assert not errors, f"{meta['driver']}: {errors[0].message}"
        assert ac.validate_declaration(decl) == [], meta["driver"]
        # Overifierad styrning börjar alltid i skuggläge.
        if decl["can_control"] and decl["verification"] not in (
                "production", "tested"):
            assert decl["shadow_first"], meta["driver"]


def test_every_native_role_interface_has_a_valid_declaration():
    for role in ac.ROLE_SIGNALS:
        decl = ac.interface_declaration(role)
        assert VALIDATOR.is_valid(decl), role
        assert ac.validate_declaration(decl) == [], role
        entry = decl["roles"][0]
        # Varje kommando är klassat exakt en gång.
        assert sorted(entry["writable"] + entry["unsupported"]) == \
            sorted(ac.ROLE_COMMANDS[role])


def test_partial_writable_lands_in_unsupported_not_in_limbo():
    decl = ac.interface_declaration("charger", writable=["set_limit_a"])
    entry = decl["roles"][0]
    assert entry["writable"] == ["set_limit_a"]
    assert set(entry["unsupported"]) == {"set_phases", "turn_on", "turn_off"}
    assert decl["can_control"] is True
    read_only = ac.interface_declaration("charger", writable=[])
    assert read_only["can_control"] is False


def test_ftw_promises_are_honest():
    by_driver = {m["driver"]: ac.ftw_declaration(m)
                 for m in ftw_discovery.catalog()}
    # Sol utan pv-curtail lovar ingen exportbegränsning.
    solar = [d for d in by_driver.values()
             for e in d["roles"] if e["role"] == "solar"]
    assert solar and any(e["unsupported"] == ["set_export_limit_pct"]
                         for d in solar for e in d["roles"]
                         if e["role"] == "solar")
    # Konto krävs sägs rakt ut, det göms inte i en probe som aldrig svarar.
    assert any(d["requires_account"] for d in by_driver.values())


def test_validate_declaration_catches_silent_promises():
    decl = ac.interface_declaration("battery", verification="experimental")
    decl["shadow_first"] = False          # overifierad men skarp direkt
    assert [d["code"] for d in ac.validate_declaration(decl)] == \
        ["unverified_shadow_first"]

    decl = ac.interface_declaration("charger", writable=["set_limit_a"])
    decl["roles"][0]["unsupported"] = []  # kommandon oklassade
    assert ac.validate_declaration(decl)

    decl = ac.interface_declaration("battery")
    decl["roles"][0]["required"] = ["finns_inte"]
    assert ac.validate_declaration(decl)


def test_check_state_distinguishes_missing_from_unknown():
    decl = ac.interface_declaration("battery")
    missing = ac.check_state(decl, "battery", {"power_w": 0})
    assert [(d["code"], d["signal"]) for d in missing] == \
        [("missing_required_signal", "soc_pct")]
    unknown = ac.check_state(decl, "battery",
                             {"soc_pct": None, "power_w": 0})
    assert [(d["code"], d["signal"]) for d in unknown] == \
        [("unknown_value", "soc_pct")]
    assert ac.check_state(decl, "battery",
                          {"soc_pct": 0, "power_w": 0}) == []


def test_weighted_soc_is_capacity_weighted_and_honest():
    # Stort batteri 80 % + litet 20 % är inte 50 %.
    assert ac.weighted_soc_pct([(80, 20), (20, 5)]) == pytest.approx(68.0)
    assert ac.weighted_soc_pct([(50, 10)]) == pytest.approx(50.0)
    # Okänt hos något batteri ger okänd total, aldrig delsumma eller medel.
    assert ac.weighted_soc_pct([(80, 20), (None, 5)]) is None
    assert ac.weighted_soc_pct([(80, None)]) is None
    assert ac.weighted_soc_pct([]) is None


def test_sum_known_never_partial_never_zero_for_unknown():
    assert ac.sum_known([100, 250]) == 350
    assert ac.sum_known([100, None]) is None
    assert ac.sum_known([]) is None
    assert ac.sum_known([0, 0]) == 0


def test_duplicate_meters_validate_instead_of_summing():
    assert ac.meters_agree(1000, 1050) is True       # inom 100 W
    assert ac.meters_agree(10000, 10150) is True     # inom 2 %
    assert ac.meters_agree(1000, 2000) is False
    assert ac.meters_agree(1000, None) is None


def test_shared_range_is_intersection_validated_before_any_write():
    assert ac.shared_range([(6, 16), (10, 32)]) == (10, 16)
    assert ac.shared_range([(6, 10), (16, 32)]) is None
    assert ac.shared_range([(6, None)]) is None
    assert ac.validate_shared_value(12, [(6, 16), (10, 32)]) is None
    # 8 A passar den ena laddboxen men inte den andra: ingenting skickas.
    diag = ac.validate_shared_value(8, [(6, 16), (10, 32)])
    assert diag["code"] == "shared_range_empty"
    assert ac.validate_shared_value(None, [(6, 16)])["code"] == "unknown_value"


def test_diagnostics_are_structured_and_translated():
    diag_schema = {"$ref": "#/$defs/diagnostic", "$defs": SCHEMA["$defs"]}
    validator = jsonschema.Draft202012Validator(diag_schema)
    languages = json.load(open(os.path.join(
        ROOT, "smartbox", "i18n", "languages.json"), encoding="utf-8"))
    codes = list(languages)
    catalogs = {}
    for code in codes:
        if code == "sv":
            continue
        path = os.path.join(ROOT, "smartbox", "i18n", f"{code}.json")
        if os.path.exists(path):
            catalogs[code] = json.load(open(path, encoding="utf-8"))
    assert len(catalogs) >= 14
    for code in ac.DIAGNOSTICS:
        diag = ac.diagnostic(code)
        assert validator.is_valid(diag), code
        for lang, catalog in catalogs.items():
            assert diag["message"] in catalog, f"{lang}: {diag['message']}"
            assert diag["action"] in catalog, f"{lang}: {diag['action']}"
