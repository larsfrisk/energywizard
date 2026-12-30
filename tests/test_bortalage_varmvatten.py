"""Varmvattnet i bortaläget: stängs av i pumpen, värms till hemkomsten och pumpens egna värden kommer tillbaka."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import away_hot_water as awh
import nibe_water_profiles
from test_heatpump_nibe_local import PRODUCT, binding, driver, heater, point  # noqa: F401  (heater är en fixture)

OWN = {58: 530, 59: 480, 60: 450, 62: 550, 63: 510, 64: 480}
DAY = 86400


@pytest.fixture
def pump(heater):
    heater.points = {str(100 + r): point(100 + r, r, raw, writable=True) for r, raw in OWN.items()}
    return heater


def house(**hp):
    return {"heat_pump": {"enabled": True, "driver": "nibe_local", "control_enabled": True,
                          "connection": {"expected_product": PRODUCT}, **hp}}


def profiles(**hp):
    return nibe_water_profiles.build(house(**hp))


def values(pump):
    return {p["metadata"]["modbusRegisterID"]: p["value"]["integerValue"] for p in pump.points.values()}


def step(ctl, drv, now, off=True, **kw):
    args = dict(away=off, want_off=off, allowed=True, shadow=False, water_temp=50.0)
    return ctl.tick(drv, now=now, **{**args, **kw})


@pytest.fixture
def ctl(tmp_path):
    return awh.AwayHotWater(str(tmp_path / "away.json"))


def test_av_och_tillbaka_efter_kort_resa(pump, ctl):
    d = profiles()
    assert "avstängt" in step(ctl, d, 0) and ctl.report == "off"
    assert values(pump) == {58: 50, 59: 50, 60: 50, 62: 100, 63: 100, 64: 100}
    n = len(pump.requests)
    assert step(ctl, d, 60) is None and len(pump.requests) == n      # bekräftat: ingen mer trafik
    assert "återställda" in step(ctl, d, 3600, off=False)
    assert values(pump) == OWN and ctl.state == {} and ctl.report is None


def test_lång_resa_värmer_till_60_innan_värdena_återställs(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    step(ctl, d, 5 * DAY, off=False, water_temp=30.0)
    assert values(pump) == {58: 550, 59: 550, 60: 550, 62: 600, 63: 600, 64: 600} and ctl.report == "warming"
    assert step(ctl, d, 5 * DAY + 3600, off=False, water_temp=55.0) is None
    step(ctl, d, 5 * DAY + 7200, off=False, water_temp=60.5)
    assert values(pump) == OWN and ctl.state == {}


def test_når_aldrig_60_lämnar_ändå_tillbaka_pumpen(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    step(ctl, d, 5 * DAY, off=False, water_temp=30.0)
    line = step(ctl, d, 5 * DAY + awh.HYGIENE_MAX_S, off=False, water_temp=56.0)
    assert "nådde inte" in line and values(pump) == OWN


def test_pågående_bortaläge_från_äldre_version_får_stoppet_sänkt(pump, ctl):
    """Före rättningen sänktes bara starten, och pumpen laddade ändå tanken till stoppet."""
    for reg in (58, 59, 60):
        pump.points[str(100 + reg)]["value"]["integerValue"] = 50
    saved = {"start": {"high": 53.0, "normal": 48.0, "low": 45.0}, "stop": {"high": 55.0, "normal": 51.0, "low": 48.0}}
    with open(ctl.path, "w") as f:
        json.dump({"phase": "off", "since": 0, "confirmed": True, "saved": saved}, f)
    step(ctl, profiles(), DAY)
    assert values(pump) == {58: 50, 59: 50, 60: 50, 62: 100, 63: 100, 64: 100} and ctl.state["since"] == 0
    step(ctl, profiles(), DAY + 60, off=False)
    assert values(pump) == OWN


def test_start_ligger_aldrig_över_stopp(pump, ctl):
    d = profiles()
    write = d.set_water_profile

    def checked(kind, level, value):
        ok, now = write(kind, level, value), d.read_water_profiles()
        assert all(now["start"][x] < now["stop"][x] for x in awh.LEVELS), (kind, level, value)
        return ok
    d.set_water_profile = checked
    step(ctl, d, 0)
    step(ctl, d, 3600, off=False)
    step(ctl, d, 7200)
    step(ctl, d, 5 * DAY, off=False, water_temp=30.0)
    step(ctl, d, 5 * DAY + 600)
    step(ctl, d, 9 * DAY, off=False, water_temp=30.0)
    step(ctl, d, 9 * DAY + 7200, off=False, water_temp=61.0)
    assert values(pump) == OWN


def test_omstart_tappar_inte_pumpens_egna_värden(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    again = awh.AwayHotWater(ctl.path)
    step(again, profiles(), 100, off=False)
    assert values(pump) == OWN


def test_ändring_i_pumpen_under_tiden_får_stå_kvar(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    pump.points["159"]["value"]["integerValue"] = 500
    step(ctl, d, 5 * DAY, off=False, water_temp=30.0)
    assert values(pump) == {**OWN, 59: 500}


def test_borta_igen_under_uppvärmningen_behåller_originalen(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    step(ctl, d, 5 * DAY, off=False, water_temp=30.0)
    step(ctl, d, 5 * DAY + 600)
    assert ctl.report == "off" and values(pump)[59] == 50
    step(ctl, d, 5 * DAY + 1200, off=False)
    assert values(pump) == OWN


def test_obekräftad_skrivning_säger_inte_av_och_spärrar_inte_rumsvärmen(pump, ctl):
    pump.points["206"] = point(206, 206, 200, writable=True)
    room, d = driver(control_enabled=True, points={"room_target": binding(206)}), profiles()
    pump.apply = False
    assert "bekräftade inte" in step(ctl, d, 0) and ctl.report == "on"
    assert step(ctl, d, 60) is None                                  # väntar fem minuter
    pump.apply = True
    assert room.set_room_temp(15.0) is True
    step(ctl, d, 400)
    assert ctl.report == "off"
    step(ctl, d, 500, off=False)
    assert values(pump) == {**OWN, 206: 150}


def test_larm_när_vattnet_inte_går_att_slå_på(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    pump.apply = False
    alarms = 0
    for t in range(1000, 1000 + 3 * 3600, 60):
        step(ctl, d, t, off=False)
        alarms += ctl.alarm(t)
    assert alarms == 1


def test_skuggläge_och_manuellt_skriver_inget(pump, ctl):
    d = profiles()
    step(ctl, d, 0, shadow=True)
    step(ctl, d, 0, allowed=False)
    assert not pump.writes and ctl.state == {}


def test_manuellt_under_resan_lämnar_tillbaka_pumpen(pump, ctl):
    d = profiles()
    step(ctl, d, 0)
    step(ctl, d, 5 * DAY, allowed=False, water_temp=30.0)
    assert values(pump) == OWN


@pytest.fixture
def aux(pump):
    for reg in (2740, 2741):
        pump.points[str(reg)] = point(reg, reg, 0, divisor=1, unit="", writable=True)
    return pump


OWN_AUX = {**OWN, 2740: 0, 2741: 0}


def test_pumpens_spärr_slås_på_och_hävs(aux, ctl):
    step(ctl, profiles(), 0)
    assert ctl.report == "off" and (values(aux)[2740], values(aux)[2741]) == (34, 1)
    assert [w[0]["variableId"] for w in aux.writes][-2:] == [2740, 2741]          # funktionen väljs före av/på
    again = awh.AwayHotWater(ctl.path)                                            # omstart av appen
    step(again, profiles(), 100, off=False)
    assert values(aux) == OWN_AUX and again.state == {}


def test_spärren_hävs_före_uppvärmningen(aux, ctl):
    d = profiles()
    step(ctl, d, 0)
    step(ctl, d, 5 * DAY, off=False, water_temp=20.0)
    assert values(aux)[2741] == 0 and values(aux)[62] == 600 and ctl.report == "warming"
    step(ctl, d, 5 * DAY + 600)
    assert ctl.report == "off" and values(aux)[2741] == 1                         # Borta igen
    step(ctl, d, 9 * DAY, off=False, water_temp=20.0)
    step(ctl, d, 9 * DAY + 7200, off=False, water_temp=60.5)
    assert values(aux) == OWN_AUX


def test_pågående_bortaläge_från_2026_12_31_får_spärren(aux, ctl):
    d = profiles()
    step(ctl, d, 0)
    state = {k: v for k, v in ctl.state.items() if k != "block"}
    d.block_hot_water(False)
    with open(ctl.path, "w") as f:
        json.dump({**state, "stops": True}, f)
    again = awh.AwayHotWater(ctl.path)
    step(again, d, DAY)
    assert again.report == "off" and values(aux)[2741] == 1 and again.state["saved"] == ctl.state["saved"]


def test_tappad_spärr_slås_på_igen_inom_en_timme(aux, ctl):
    d = profiles()
    step(ctl, d, 0)
    aux.points["2741"]["value"]["integerValue"] = 0
    n = len(aux.requests)
    step(ctl, d, 60)
    assert len(aux.requests) == n
    step(ctl, d, awh.RECHECK_S)
    assert values(aux)[2741] == 1 and ctl.report == "off"


def test_obekräftad_spärr_säger_inte_av_och_hävs_ändå(aux, ctl):
    d = profiles()
    block = d.block_hot_water
    d.block_hot_water = lambda on: block(on) and False
    step(ctl, d, 0)
    assert ctl.report == "on"
    d.block_hot_water = block
    step(ctl, d, 400, off=False)
    assert values(aux) == OWN_AUX and ctl.state == {}


def test_pump_som_själv_nollar_valet_får_ändå_tillbaka_varmvattnet(aux, ctl, monkeypatch):
    d = profiles()
    request = nibe_water_profiles.nibe._request

    def clearing(*a, **kw):
        out = request(*a, **kw)
        aux.points["2740"]["value"]["integerValue"] = 0
        return out
    monkeypatch.setattr(nibe_water_profiles.nibe, "_request", clearing)
    step(ctl, d, 0)
    assert ctl.report == "on"
    step(ctl, d, 400, off=False)
    assert values(aux) == OWN_AUX and ctl.state == {}


def test_aux_som_används_till_annat_rörs_inte(aux, ctl):
    aux.points["2740"]["value"]["integerValue"] = 6
    step(ctl, profiles(), 0)
    step(ctl, profiles(), 100, off=False)
    assert values(aux) == {**OWN, 2740: 6, 2741: 0}


def test_redan_spärrat_av_någon_annan_lämnas_spärrat(aux, ctl):
    d = profiles()
    d.block_hot_water(True)
    step(ctl, d, 0)
    step(ctl, d, 100, off=False)
    assert values(aux) == {**OWN, 2740: 34, 2741: 1}


@pytest.mark.parametrize("change", ["read_only", "unit", "missing"])
def test_avvikande_register_rörs_inte(pump, ctl, change):
    if change == "read_only":
        pump.points["160"]["metadata"]["isWritable"] = False
    elif change == "unit":
        pump.points["160"]["metadata"]["unit"] = ""
    else:
        del pump.points["160"]
    step(ctl, profiles(), 0)
    assert not pump.writes and ctl.report == "on"


@pytest.mark.parametrize("hp", [
    {"points": {"water_stop": binding(63)}}, {"control_enabled": False}, {"enabled": False}, {"driver": "myuplink"},
    {"connection": {"expected_product": "NIBE S735"}}, {"connection": {}}])
def test_andra_installationer_berörs_inte(pump, ctl, hp):
    assert profiles(**hp) is None
    step(ctl, None, 0)
    assert ctl.report is None and not pump.requests


def test_trasig_sparfil_skriver_inget(pump, ctl):
    with open(ctl.path, "w") as f:
        f.write("{trasig")
    assert "går inte att läsa" in step(ctl, profiles(), 0)
    assert not pump.writes


def test_när_vattnet_ska_vara_av():
    now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
    assert awh.wanted(True, None, now)
    assert awh.wanted(True, now + timedelta(hours=7), now)
    assert not awh.wanted(True, now + timedelta(hours=5), now)
    assert not awh.wanted(True, None, now, override="on")
    assert not awh.wanted(False, None, now)


def test_beslutsraden_säger_bara_av_när_det_stämmer():
    row = "✈️ Prio 5.5 (BORTA): Bortaläge aktivt. Huset frostskyddas (15°C). Spabad i dvala, varmvatten AV."
    assert awh.explain([row], "off") == [row] and awh.explain([row], None) == [row]
    out = awh.explain([row, "annat"], "on")
    assert "varmvatten AV" not in out[0] and out[1] == "annat" and "inte avstängt" in out[2]
    assert awh.explain(["annat"], "warming") == ["annat"]
    import decision_summary
    items = decision_summary.summarize(out, {})["items"]
    assert any("inte avstängt" in str(i) for i in items)
