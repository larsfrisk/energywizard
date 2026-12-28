"""Pumpen visar det gamla börvärdet strax efter en skrivning (Lars S1255, 2026-12-26): inget falskt larm, inget glömt värde."""
from copy import deepcopy

import pump_confirm
import pump_write_guard
from test_heatpump_nibe_local import binding, driver, heater, point  # noqa: F401


def room(heater, lag, apply=True):
    """S1255 vars läsningar visar det gamla värdet `lag` gånger efter en skrivning."""
    heater.points["32341"] = point(32341, 2505, 200, writable=True)
    heater.apply = apply
    answer, old = heater.request, {"n": 0, "points": None}

    def request(host, port, pin, method, path, timeout, payload=None):
        if method == "PATCH":
            old.update(n=lag, points=deepcopy(heater.points))
        elif path.endswith("/points") and old["n"] > 0:
            old["n"] -= 1
            answer(host, port, pin, method, path, timeout, payload)
            return deepcopy(old["points"])
        return answer(host, port, pin, method, path, timeout, payload)

    import drivers.heatpump_nibe_local as nibe
    nibe._request = request          # återställs av fixturen heater (monkeypatch)
    return driver(control_enabled=True, points={"room_target": binding(2505, variable_id=32341, limits=[12, 22])})


def test_pumpen_visar_gammalt_varde_forst(heater):
    d = room(heater, lag=1)
    assert d.set_room_temp(19.4) is False                  # så såg felet ut: värdet har landat men räknas som misslyckat
    assert heater.points["32341"]["value"]["integerValue"] == 194
    waits = []
    d = room(heater, lag=2)
    assert pump_confirm.set_room_temp(d, 19.6, sleep=waits.append) is True
    assert len(waits) == 2
    assert [w[0]["integerValue"] for w in heater.writes] == [194, 196]      # aldrig skickat två gånger


def test_direkt_svar_vantar_inte(heater):
    waits = []
    assert pump_confirm.set_room_temp(room(heater, lag=0), 19.6, sleep=waits.append) is True
    assert waits == []


def test_pump_som_inte_tar_vardet_ar_fortfarande_ett_fel(heater):
    waits = []
    assert pump_confirm.set_room_temp(room(heater, lag=0, apply=False), 19.6, sleep=waits.append) is False
    assert sum(waits) <= pump_confirm.MAX_S and len(heater.writes) == 1


def test_langsam_pump_haller_inte_kvar_huvudslingan(heater):
    ticks = iter(range(0, 1000, 5))                         # varje försök tar fem sekunder
    waits = []
    assert pump_confirm.set_room_temp(room(heater, lag=0, apply=False), 19.6, sleep=waits.append, clock=lambda: next(ticks)) is False
    assert len(waits) == 1


def test_andra_pumpar_fragas_en_gang():
    class Other:
        calls = 0

        def set_room_temp(self, target_c):
            self.calls += 1
            return False

    other = Other()
    assert pump_confirm.set_room_temp(other, 20.0, sleep=None) is False
    assert other.calls == 1


def test_tillbaka_till_tidigare_varde_skickas():
    # 26 dec: 19,9 bekräftat 03:30, 19,8 obekräftat 03:32, målet 19,9 igen 03:45. Pumpen låg kvar på 19,8.
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    g.record(199, True, 0.0)
    g.record(198, False, 120.0)
    assert g.should_attempt(199, 180.0, has_pump=True) is True


def test_forlorad_skrivning_sparrar_inte_nasta_varde(heater):
    d = room(heater, lag=0, apply=False)                    # skrivningen går förlorad och landar aldrig
    assert pump_confirm.set_room_temp(d, 19.6, sleep=lambda s: None) is False
    heater.apply = True                                     # pumpen svarar igen
    assert pump_confirm.set_room_temp(d, 20.4, sleep=lambda s: None) is True
    assert [w[0]["integerValue"] for w in heater.writes] == [196, 204]


def test_obekraftad_start_av_extra_varmvatten_slapps_inte(heater):
    d = room(heater, lag=0)
    d._bindings["hot_water_boost"] = {"variable_id": 1}
    d._pending = ({"variable_id": 1}, 1)
    pump_confirm._forget(d)
    assert d._pending == ({"variable_id": 1}, 1)
    d._pending = ({"variable_id": 2}, 1)                    # en annan skrivning, till exempel driftläget
    pump_confirm._forget(d)
    assert d._pending is None
