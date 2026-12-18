"""Larm när bil/laddbox/sol/elmätare tystnar (robusthetsgenomgången 2026-12-18, Tesla 82 h utan larm)."""
from datetime import datetime, timedelta

import contact_watch as cw

CFG = {"power_meter": {"driver": "generic", "entities": {"power_w": "sensor.meter"}},
       "solar": {"enabled": True, "entities": {"pv_power_w": "sensor.pv"}},
       "evs": [{"id": "tesla", "name": "Tesla", "entities": {"soc": "sensor.tesla_soc", "plugged": "binary_sensor.tesla_plug"},
                "charger": {"id": "carport", "entities": {"status": "sensor.carport_status"}}}]}
T0 = datetime(2026, 12, 10, 12, 0)


def _states(**dead):
    base = {"sensor.meter": "1200", "sensor.pv": "0", "sensor.tesla_soc": "80", "binary_sensor.tesla_plug": "off",
            "sensor.carport_status": "idle"}
    base.update(dead)
    return {e: {"entity_id": e, "state": s} for e, s in base.items()}


def test_bil_larmar_efter_sex_timmar_och_bara_en_gang():
    w = cw.ContactWatch()
    dead = _states(**{"sensor.tesla_soc": "unavailable", "binary_sensor.tesla_plug": "unavailable"})
    assert w.update(CFG, dead, T0) == []
    assert w.update(CFG, dead, T0 + timedelta(hours=5)) == []
    out = w.update(CFG, dead, T0 + timedelta(hours=6, minutes=1))
    assert len(out) == 1 and "Tesla svarar inte" in out[0][0] and out[0][2] == "elbil"
    assert w.update(CFG, dead, T0 + timedelta(hours=30)) == []
    back = w.update(CFG, _states(), T0 + timedelta(hours=31))
    assert back and "svarar igen" in back[0][0]


def test_en_levande_entitet_racker():
    w = cw.ContactWatch()
    half = _states(**{"sensor.tesla_soc": "unavailable"})
    assert w.update(CFG, half, T0) == [] and w.update(CFG, half, T0 + timedelta(days=2)) == []


def test_elmatare_larmar_efter_30_min_sol_forst_efter_ett_dygn():
    w = cw.ContactWatch()
    dead = _states(**{"sensor.meter": "unavailable", "sensor.pv": "unavailable"})
    w.update(CFG, dead, T0)
    out = w.update(CFG, dead, T0 + timedelta(minutes=31))
    assert [o[0] for o in out] == ["📡 Elmätaren svarar inte"] and "säkringsskyddet" in out[0][1]
    assert w.update(CFG, dead, T0 + timedelta(hours=12)) == []
    assert [o[0] for o in w.update(CFG, dead, T0 + timedelta(hours=26, minutes=1))] == ["📡 Solcellerna svarar inte"]


def test_kort_avbrott_och_ha_borta_larmar_inte():
    w = cw.ContactWatch()
    dead = _states(**{"sensor.carport_status": "unavailable"})
    w.update(CFG, dead, T0)
    assert w.update(CFG, _states(), T0 + timedelta(hours=1)) == []      # tillbaka innan gränsen: inget alls
    assert w.update(CFG, dead, T0 + timedelta(hours=2, minutes=30)) == []  # ny klocka från nytt avbrott
    assert w.update(CFG, {}, T0 + timedelta(days=3)) == []                 # inga states alls = HA borta, larmas annanstans


def test_saknad_entitet_raknas_som_tyst_och_laddbox_hittas():
    keys = [d[0] for d in cw.devices(CFG)]
    assert keys == ["meter", "solar", "car:tesla", "charger:carport"]
    assert cw.silent(["sensor.finns_inte"], {}) is True
