"""#1029: Pavan i Perth - Zeekr 7X LR + Fox A-series laddbox + Foxcloud.

Skanningen ska hitta bilen även när märket bara står i entitets-id, hitta
Fox-laddboxen när den finns i HA (OCPP/Modbus) utan att klassa
Fox-växelriktaren som laddbox, och Australien/Perth ska vara ärligt
(Amber = NEM via HA, Perth = Synergy flat/ToU, tidszon Australia/Perth).
"""
from unittest.mock import patch

import home_search
from discovery import discover_house


def _e(eid, name, d="dev", dn=None, m=None, mo=None, dc=None, u=None, st="1"):
    return {"e": eid, "n": name, "a": None, "d": d, "dn": dn, "m": m, "mo": mo,
            "dc": dc, "u": u, "st": st}


ZEEKR = [
    _e("sensor.zeekr_l6t79zce5rp123456_battery_level", "Battery Level", d="dev_zeekr",
       dn="Zeekr 7X Long Range", dc="battery", u="%", st="72"),
    _e("sensor.zeekr_l6t79zce5rp123456_range", "Range", d="dev_zeekr",
       dn="Zeekr 7X Long Range", u="km", st="410"),
    _e("binary_sensor.zeekr_l6t79zce5rp123456_plugged_in", "Plugged In", d="dev_zeekr",
       dn="Zeekr 7X Long Range", st="on"),
    _e("binary_sensor.zeekr_l6t79zce5rp123456_charging_status", "Charging Status",
       d="dev_zeekr", dn="Zeekr 7X Long Range", st="off"),
]


def test_zeekr_7x_lr_hittas_via_entitets_id_utan_tillverkare():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        result = discover_house(ZEEKR)
    assert len(result["cars"]) == 1
    car = result["cars"][0]
    assert car["soc_entity"] == "sensor.zeekr_l6t79zce5rp123456_battery_level"
    assert car["plugged_in_entity"] == "binary_sensor.zeekr_l6t79zce5rp123456_plugged_in"
    assert car["battery_kwh_suggestion"] == 95.0  # 100 nominellt, ~95 användbart
    assert car["driver"] == "generic_ev"
    # Bilen ska aldrig samtidigt bli husbatteri.
    assert result["battery"] is None


def test_zeekr_7x_utan_utforande_far_inget_kwh_forslag():
    ents = [dict(e, dn="Zeekr 7X") for e in ZEEKR]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        car = discover_house(ents)["cars"][0]
    assert car["battery_kwh_suggestion"] is None


def test_batteriprocent_med_bilnamn_utan_bilbevis_blir_inte_bil():
    ents = [_e("sensor.zeekr_tablet_battery_level", "Battery Level", d="dev_tab",
               dn="Zeekr Tablet", dc="battery", u="%", st="80")]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        assert discover_house(ents)["cars"] == []


FOX_CHARGER = [
    _e("sensor.foxess_ev_charger_status", "Status", d="dev_foxchg",
       dn="FoxESS EV Charger", m="FoxESS", mo="A022KP1-E-B", st="Charging"),
    _e("switch.foxess_ev_charger_charging", "Charging", d="dev_foxchg",
       dn="FoxESS EV Charger", m="FoxESS", mo="A022KP1-E-B", st="on"),
    _e("number.foxess_ev_charger_max_charging_current", "Max Charging Current",
       d="dev_foxchg", dn="FoxESS EV Charger", m="FoxESS", mo="A022KP1-E-B",
       u="A", st="16"),
    _e("sensor.foxess_ev_charger_charging_power", "Charging Power", d="dev_foxchg",
       dn="FoxESS EV Charger", m="FoxESS", mo="A022KP1-E-B", dc="power", u="W",
       st="11000"),
]

FOX_INVERTER_CLOUD = [
    _e("sensor.foxess_bat_soc", "FoxESS - Bat SoC", d="dev_foxinv", dn="60BH1234567",
       m="FoxESS", mo="H3-10", dc="battery", u="%", st="70"),
    _e("select.foxess_work_mode", "FoxESS - Work Mode", d="dev_foxinv", dn="60BH1234567",
       m="FoxESS", mo="H3-10", st="Self-Use"),
    _e("sensor.foxess_status", "Status", d="dev_foxinv", dn="60BH1234567",
       m="FoxESS", mo="H3-10", st="Normal"),
    _e("switch.foxess_something", "Charging", d="dev_foxinv", dn="60BH1234567",
       m="FoxESS", mo="H3-10", st="on"),
]


def test_fox_a_series_laddbox_hittas_med_generiskt_forslag():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        result = discover_house(FOX_CHARGER)
    assert len(result["chargers"]) == 1
    charger = result["chargers"][0]
    assert charger["maker"] == "FoxESS"
    assert charger["generic_suggestion"]["entities"] == {
        "switch": "switch.foxess_ev_charger_charging",
        "status": "sensor.foxess_ev_charger_status",
        "power": "sensor.foxess_ev_charger_charging_power",
        "current_limit": "number.foxess_ev_charger_max_charging_current",
    }
    assert "OCPP 1.6J" in charger["note"] and "Foxcloud" in charger["note"]


def test_fox_vaxelriktare_via_foxcloud_blir_aldrig_laddbox():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        result = discover_house(FOX_INVERTER_CLOUD)
    assert result["chargers"] == []
    assert result["battery"]["control_preset"] == "foxess_cloud"


def test_fox_ocpp_laddbox_far_16j_notis_och_sessionens_grans():
    ocpp = [
        _e("switch.fox_a022_charge_control", "Charge Control", d="dev_ocpp",
           dn="FoxESS A022KP1", m="FoxESS", mo="A022KP1-E-B", st="on"),
        _e("number.fox_a022_maximum_current", "Maximum Current", d="dev_ocpp",
           dn="FoxESS A022KP1", m="FoxESS", mo="A022KP1-E-B", u="A", st="32"),
        _e("number.fox_a022_session_current_limit", "Session Current Limit", d="dev_ocpp",
           dn="FoxESS A022KP1", m="FoxESS", mo="A022KP1-E-B", u="A", st="16"),
        _e("sensor.fox_a022_status_connector", "Status Connector", d="dev_ocpp",
           dn="FoxESS A022KP1", m="FoxESS", mo="A022KP1-E-B", st="Charging"),
    ]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        charger = discover_house(ocpp)["chargers"][0]
    ent = charger["generic_suggestion"]["entities"]
    assert ent["current_limit"] == "number.fox_a022_session_current_limit"
    assert "1.6J" in charger["note"]


def test_perth_tidszon_accepteras_inte_tvingad_sydney(monkeypatch):
    import ew_settings
    import nordpool
    monkeypatch.setattr(ew_settings, "get", lambda key: None)
    monkeypatch.setenv("PRICE_COUNTRY", "AU")
    monkeypatch.setenv("PRICE_TIMEZONE", "Australia/Perth")
    assert nordpool.price_timezone_name() == "Australia/Perth"
    monkeypatch.delenv("PRICE_TIMEZONE")
    assert nordpool.price_timezone_name() == "Australia/Sydney"  # AU-standard, ändras av användaren


def test_pavans_helhus_ger_sol_laddningskedjan():
    """Sol-laddning automatiskt kräver hela kedjan: bil SOC/plugged, laddbox
    switch+strömgräns, soleffekt och huvudmätare med nätets netto (överskott).
    Laddboxens egen effekt får aldrig bli huvudmätaren (A022KP1 innehåller P1)."""
    foxcloud = [
        _e("sensor.foxess_pv_power", "FoxESS - PV Power", d="dev_foxinv", dn="60BH1",
           m="FoxESS", mo="H3-10", dc="power", u="kW", st="6.5"),
        _e("sensor.foxess_grid_consumption_power", "FoxESS - Grid Consumption Power",
           d="dev_foxinv", dn="60BH1", m="FoxESS", mo="H3-10", dc="power", u="kW", st="-4.2"),
        _e("sensor.foxess_bat_soc", "FoxESS - Bat SoC", d="dev_foxinv", dn="60BH1",
           m="FoxESS", mo="H3-10", dc="battery", u="%", st="70"),
        _e("sensor.foxess_battery_power", "FoxESS - Battery Power", d="dev_foxinv",
           dn="60BH1", m="FoxESS", mo="H3-10", dc="power", u="kW", st="1.0"),
        _e("select.foxess_work_mode", "FoxESS - Work Mode", d="dev_foxinv", dn="60BH1",
           m="FoxESS", mo="H3-10", st="Self-Use"),
    ]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        r = discover_house(ZEEKR + FOX_CHARGER + foxcloud)
    assert r["cars"][0]["soc_entity"].endswith("_battery_level")
    assert r["chargers"][0]["generic_suggestion"]["entities"]["current_limit"].endswith(
        "_max_charging_current")
    assert r["solar"]["pv_power_entity"] == "sensor.foxess_pv_power"
    assert r["battery"]["power_entity"] == "sensor.foxess_battery_power"
    assert r["power_meter"]["entities"]["power_w"] == "sensor.foxess_grid_consumption_power"
    assert all(g["power_entity"] != "sensor.foxess_ev_charger_charging_power"
               for g in r["grid_meters"])


def test_profiler_zeekr_och_fox_a_overifierade():
    zeekr = home_search.match_profile({"name": "Zeekr 7X", "maker": "Zeekr", "kind": "car"})
    assert zeekr["id"] == "zeekr_7x" and zeekr["verified_houses"] == 0
    fox = home_search.match_profile(
        {"name": "FoxESS EV Charger", "maker": "FoxESS", "model": "A022KP1-E-B", "kind": "charger"})
    assert fox["id"] == "fox_a_charger" and fox["verified_houses"] == 0
    assert "Foxcloud" in fox["pitfalls"]
    # Fox-växelriktaren ensam ska inte matcha laddboxprofilen.
    inv = home_search.match_profile({"name": "FoxESS", "maker": "FoxESS", "model": "H3-10"})
    assert inv is None or inv["id"] != "fox_a_charger"


def test_fox_laddbox_blir_aldrig_husbatteri_1085():
    """#1085 (Pavan): Fox-laddboxen blev husbatteri utan laddnivå och effekt, så systemtestet
    visade "ingen sensor vald" och 0/2 batteriläsningar."""
    with patch("discovery._check_configured_heat_pump", return_value=None):
        r = discover_house(FOX_CHARGER + ZEEKR)
    assert r["chargers"] and r["battery"] is None
    # Även när laddboxen saknar status-sensor och därför inte känns igen som laddbox.
    bare = [e for e in FOX_CHARGER if not e["e"].startswith("sensor.foxess_ev_charger_status")]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        assert discover_house(bare)["battery"] is None


def test_fox_vaxelriktare_med_batteri_hittas_fortfarande_bredvid_laddboxen():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        r = discover_house(FOX_CHARGER + FOX_INVERTER_CLOUD)
    assert r["battery"]["soc_entity"] == "sensor.foxess_bat_soc"
