"""#800: läsningsinvarianten - misslyckad läsning utelämnas, aldrig 0;
implausibla drivervärden ignoreras med logg.

FTW-mönstret i EW:s egna läsningsvägar (smartbox/drivers/ är vendored och
rörs inte; ftw_drivers synkas i #799). Här testas kärnan: den gemensamma
hjälparen, elmätaren, energibalansen, vädret, live-flödet och att gpm/
batteristyrningen inte läser okänt nät som 0 W.
"""
from datetime import datetime
from unittest.mock import patch

import pytest

import energy_balance as eb
import homeassistant as ha
import live_flow
import reading
import weather


@pytest.fixture(autouse=True)
def _reset_log_throttle():
    reading._last_log.clear()
    yield
    reading._last_log.clear()


# --- Hjälparen -------------------------------------------------------------

def test_plausible_saknat_ar_none_och_tyst():
    lines = []
    assert reading.plausible(None, name="x", lo=0, hi=10, log=lambda *a, **k: lines.append(a)) is None
    assert lines == []


def test_plausible_verklig_nolla_ar_nolla():
    assert reading.power_w(0, "mätaren") == 0.0
    assert reading.temp_c(0.0, "ute") == 0.0
    assert reading.percent(0, "soc") == 0.0


def test_plausible_implausibelt_ignoreras_med_logg():
    lines = []
    log = lambda msg, **k: lines.append(msg)
    assert reading.percent(255, "bilens laddnivå", log=log) is None
    assert reading.temp_c(85, "innegivaren", log=log) is None          # DS18B20-felvärde
    assert reading.power_w(float("nan"), "mätaren", log=log) is None
    assert reading.power_w(True, "mätaren bool", log=log) is None           # bool är ingen effekt
    assert reading.power_w("1500", "mätaren text", log=log) is None
    assert len(lines) == 5 and all("Implausibelt" in line for line in lines)


def test_plausible_loggen_stryps_per_givare():
    lines = []
    log = lambda msg, **k: lines.append(msg)
    for t in (0.0, 10.0, 20.0):
        assert reading.percent(255, "soc", log=log, now=t) is None
    assert len(lines) == 1
    assert reading.percent(255, "soc", log=log, now=7200.0) is None
    assert len(lines) == 2


# --- Energibalansen ----------------------------------------------------------

def test_husforbrukning_okand_del_ar_none():
    assert eb.house_consumption_w(1000, 2000, 0) == 3000
    assert eb.house_consumption_w(None, 2000, 0) is None     # solgivaren svarar inte
    assert eb.house_consumption_w(1000, None, 0) is None     # elmätaren svarar inte
    assert eb.house_consumption_w(1000, 2000, None) is None  # batteriet svarar inte
    assert eb.house_consumption_w(0, 0, 0) == 0              # verklig nolla


def test_husforbrukning_implausibel_summa_ar_none_inte_noll():
    # #139: fel tecken/enhet gav -17 kW hus; förut visades/loggades 0 W.
    assert eb.house_consumption_w(0, -2000, 15000) is None
    assert eb.house_consumption_w(500, -700, 0) == -200      # liten negativ = mätbrus, kvar


def test_solgolv_saknad_solgivare():
    assert eb.pv_floor_from_export(None, -5000, 0) == 5000       # exporten måste vara sol
    assert eb.pv_floor_from_export(None, 2000, 0) is None        # import: produktionen okänd
    assert eb.pv_floor_from_export(None, None, 0) is None        # ingen mätare: okänd
    assert eb.pv_floor_from_export(1000, None, 0) == 1000        # känd sol står kvar
    assert eb.pv_floor_from_export(None, -5000, None) is None    # exporten kan vara batteriets


def test_pumpeffekt_implausibel_loggas_och_kurvan_tar_over(capsys):
    est = lambda fwd: 2192.0
    assert eb.pump_el_w({"compressor_running": 1, "compressor_power_w": 99999}, est) == 2192
    assert "Implausibelt" in capsys.readouterr().out


# --- Elmätaren (homeassistant.read_power_meter) ------------------------------

STATE = {}


def _meter(entities, states):
    STATE.clear(); STATE.update(states)
    ha.configure_power_meter(entities)
    with patch.object(ha, "_get_numeric_state", lambda e: STATE.get(e)):
        return ha.read_power_meter()


def test_matare_saknad_export_hittar_inte_pa_import():
    # Båda konfigurerade, exportgivaren svarar inte: nettot är okänt, inte = import.
    assert _meter({"import_w": "s.imp", "export_w": "s.exp"}, {"s.imp": 2000}) is None
    assert _meter({"import_w": "s.imp", "export_w": "s.exp"}, {"s.exp": 3000}) is None
    r = _meter({"import_w": "s.imp", "export_w": "s.exp"}, {"s.imp": 200, "s.exp": 3200})
    assert r["net_power_w"] == -3000


def test_matare_bara_import_konfigurerad_ar_verklig_nolla_export():
    r = _meter({"import_w": "s.imp"}, {"s.imp": 1500})
    assert r["net_power_w"] == 1500
    assert _meter({"import_w": "s.imp"}, {}) is None


def test_matare_implausibla_varden_ignoreras():
    assert _meter({"power_w": "s.p"}, {"s.p": 999999}) is None        # sentinel
    assert _meter({"import_w": "s.imp", "export_w": "s.exp"},
                  {"s.imp": -500, "s.exp": 0}) is None                # negativ köpeffekt
    # Implausibel fasström blir None i sin kolumn, nettot står kvar.
    r = _meter({"power_w": "s.p", "current_l1": "s.i1"}, {"s.p": 1000, "s.i1": 9999})
    assert r["net_power_w"] == 1000 and r["l1_a"] is None
    # Implausibel fasspänning fäller hela U×I-läsningen.
    ents = {f"voltage_l{n}": f"s.v{n}" for n in (1, 2, 3)} | {f"current_l{n}": f"s.i{n}" for n in (1, 2, 3)}
    states = {"s.v1": 2300, "s.v2": 230, "s.v3": 230, "s.i1": 10, "s.i2": 10, "s.i3": 10}
    assert _meter(ents, states) is None


def test_lastmatare_implausibel_strom_ar_none():
    ha.configure_load_meter({f"current_l{n}": f"s.i{n}" for n in (1, 2, 3)})
    STATE.clear(); STATE.update({"s.i1": 10, "s.i2": -5, "s.i3": 10})
    with patch.object(ha, "_get_numeric_state", lambda e: STATE.get(e)):
        assert ha.read_load_meter() is None     # lastsidans ström är alltid positiv


def test_timenergi_implausibel_ar_none():
    ha.configure_power_meter({"hour_kwh": "s.h"})
    STATE.clear(); STATE.update({"s.h": -3})
    with patch.object(ha, "_get_numeric_state", lambda e: STATE.get(e)):
        assert ha.read_hour_kwh() is None
    STATE.update({"s.h": 4.2})
    with patch.object(ha, "_get_numeric_state", lambda e: STATE.get(e)):
        assert ha.read_hour_kwh() == 4.2


def test_temperaturer_implausibla_blir_none(monkeypatch):
    monkeypatch.setattr(ha, "indoor_sensors",
                        lambda: [{"key": "in_1", "entity": "s.t", "label": "Vardagsrum"}])
    monkeypatch.setattr(ha, "sensor_config", lambda: {"outdoor": "s.ute"})
    STATE.clear(); STATE.update({"s.t": 85.0, "s.ute": -127.0})
    with patch.object(ha, "_get_numeric_state", lambda e: STATE.get(e)):
        out = ha.read_temperatures()
    assert out == {"in_1": None, "ute": None}


# --- Vädret ------------------------------------------------------------------

def test_vader_saknad_prognos_ar_none_inte_klar_himmel(monkeypatch):
    monkeypatch.setattr(weather, "get_db", lambda: (_ for _ in ()).throw(RuntimeError("db nere")))
    assert weather.get_weather_at(datetime(2026, 12, 9, 12)) == (None, None, None, None)


def test_solprognos_okant_moln_utan_extern_ar_none(monkeypatch):
    import ha_solar_forecast
    monkeypatch.setattr(ha_solar_forecast, "power_at", lambda dt: None)
    assert weather.get_smart_solar_w(None, datetime(2026, 6, 9, 12)) is None
    assert weather.get_smart_solar_w(0.0, datetime(2026, 6, 9, 12)) > 0   # verklig klar himmel


def test_solutsikt_utan_prognos_ar_okand(monkeypatch):
    monkeypatch.setattr(weather, "get_weather_at", lambda h: (None, None, None, None))
    import ha_solar_forecast
    monkeypatch.setattr(ha_solar_forecast, "hourly_w", lambda dt: None)
    monkeypatch.setattr(weather.learning, "get_solar_profile", lambda: {})
    out = weather.sun_outlook(datetime(2026, 6, 9, 8), 4)
    assert out == {"kwh": None, "clear_kwh": None, "sunny": False}


# --- Live-flödet ("just nu") ---------------------------------------------------

def test_live_flow_saknad_sol_och_hus_visas_som_okand():
    nodes = {n["key"]: n for n in live_flow.nodes({"net_power": 2000})["nodes"]}
    assert nodes["sol"]["w"] is None and nodes["sol"]["detail"] == "–"
    assert nodes["hus"]["w"] is None        # härleds inte ur påhittad sol/batteri
    nodes = {n["key"]: n for n in live_flow.nodes(
        {"net_power": 2000, "pv_power_w": 0, "battery_power_w": 0})["nodes"]}
    assert nodes["sol"]["w"] == 0 and nodes["hus"]["w"] == 2000


def test_live_flow_saknad_laddboxeffekt_ar_inte_laddar_inte():
    nodes = {n["key"]: n for n in live_flow.nodes(
        {"net_power": 0, "pv_power_w": 0, "laddbox_1_soc": 55})["nodes"]}
    ev = nodes["ev_laddbox_1"]
    assert ev["w"] is None and "Laddar inte" not in ev["detail"]


# --- Nedströms: okänt nät är inte 0 W ------------------------------------------

def test_gpm_okant_nat_ingen_pi_och_solgransen_orord(monkeypatch):
    import gpm
    monkeypatch.setattr(gpm.learning, "get_optimal_pi_params", lambda: (0.005, 0.0005))
    state = {"now": datetime(2026, 12, 9, 12, 0), "car_ids": [],
             "current_price": -0.05, "current_solar_limit_pct": 40,   # minuspris, men inte "betalt för att importera"
             "avg_net_w": None, "grid_net_w": None}
    mgr = gpm.GlobalPriorityManager()
    actions = mgr.evaluate(state)
    assert actions["solar_limit_pct"] == 40        # släpps inte av okänt nät
    assert any("elmätaren svarar inte" in line for line in actions["log"])
    assert mgr.avg_net_history == []               # okända minuter förorenar inte medelvärdet


def test_batteristyrning_okant_nat_lamnar_till_vaxelriktaren():
    from battery_control import decide
    cfg = {"control": "styr", "reserve_soc": 20.0, "priority_soc": 50.0,
           "max_soc": 100.0, "max_power_w": 5000.0}
    state = {"soc": 60.0, "price": 1.0, "avg_net_w": None, "meter_fresh": True,
             "fuse_state": "ok", "peak_reached": False, "prices_rest_of_day": [1.0] * 20}
    r = decide(state, cfg, frozenset({"auto", "hold", "idle", "charge", "discharge"}))
    assert r["intent"] == "auto" and r["rule"] == "stale"


def test_health_okant_nat_ger_ingen_notis():
    import health
    out = health.load_check(9000, 1000, None, (20, 20, 20))
    assert out["alert"] is False
    freeze = health.MeterFreeze()
    assert freeze.frozen(None, (None, None, None), 0.0) is False
    assert freeze.frozen(None, (None, None, None), 10000.0) is False
