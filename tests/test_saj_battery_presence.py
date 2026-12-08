"""saj.lua: batteriet hittas även när BMS-blocket (0xA000) bara svarar nollor.

Sett på en riktig H2: BatNum = BatOnline = Bat1SOC = 0, men växelriktaren själv mäter
451,7 V, -1,29 A och 10,2 % och batteriet laddar med 528 W. Då sände drivrutinen inget
batteri alls och översikten visade inget batteri.
"""
import os

import pytest

pytest.importorskip("lupa")
from lua_host import FTW_DIR, LuaDriver  # noqa: E402

PATH = os.path.join(FTW_DIR, "saj.lua")

REG_POWER, REG_STRINGS, REG_BAT_INV, REG_BMS = 0x40A5, 0x406E, 0x4069, 0xA000


def _u16(v):
    return int(v) & 0xFFFF


def _power(bat_w_vendor=0, pv_w=0, grid_w=0):
    """0x40A5..0x40AD: PV, batteri (urladdning positiv), ..., nät."""
    regs = [0] * 9
    regs[0] = _u16(pv_w)
    regs[1] = _u16(bat_w_vendor)
    regs[8] = _u16(grid_w)
    return regs


def _strings(bat_temp_dc=120, energy_pct_raw=1020):
    regs = [0] * 15
    regs[0] = _u16(bat_temp_dc)      # 0x406E batteritemperatur, 0,1 °C
    regs[1] = _u16(energy_pct_raw)   # 0x406F BatEnergyPercent, 0,01 %
    return regs


def _bms_zero():
    return [0] * 18


def _bms_pack(soc_raw=8500):
    regs = [0] * 18
    regs[0] = 1        # BatNum
    regs[1] = 100      # kapacitet
    regs[11] = 1       # BatOnline
    regs[12] = soc_raw
    regs[14] = 4800    # 480,0 V
    regs[15] = _u16(-150)
    regs[16] = 150
    return regs


def _driver(monkeypatch, blocks):
    monkeypatch.setattr("lua_host.time.sleep", lambda *_a, **_k: None)

    def fake(self, addr, count, kind="holding"):
        regs = blocks.get(int(addr))
        if regs is None:
            return None, "modbus fel"
        return self.L.table_from(regs[:int(count)])

    monkeypatch.setattr(LuaDriver, "_modbus_read", fake)
    return LuaDriver(PATH, host="192.0.2.1", port=502, log=lambda *_: None)


def test_batteri_hittas_via_vaxelriktaren_nar_bms_blocket_ar_noll(monkeypatch):
    d = _driver(monkeypatch, {
        REG_POWER: _power(bat_w_vendor=-528),                 # laddar 528 W
        REG_STRINGS: _strings(energy_pct_raw=1020),
        REG_BAT_INV: [4517, _u16(-129)],                     # 451,7 V, -1,29 A (urladdning positiv)
        REG_BMS: _bms_zero(),
    })
    em, _ = d.poll()
    bat = em["battery"]
    assert bat["W"] == 528                                   # laddning positiv
    assert bat["SoC_nom_fract"] == pytest.approx(0.102)
    assert bat["V"] == pytest.approx(451.7)
    assert bat["A"] == pytest.approx(1.29)
    assert bat["temperature_C"] == pytest.approx(12.0)


def test_ingen_batterispanning_ger_inget_batteri(monkeypatch):
    """Solcellsanläggning utan batteri (AS2 eller H2 utan batteri): 0 V och tyst batteriström."""
    d = _driver(monkeypatch, {
        REG_POWER: _power(pv_w=3000),
        REG_STRINGS: _strings(energy_pct_raw=0),
        REG_BAT_INV: [0, 0],
        REG_BMS: _bms_zero(),
    })
    em, _ = d.poll()
    assert "battery" not in em


def test_lag_spanning_raknas_inte_som_batteri(monkeypatch):
    d = _driver(monkeypatch, {
        REG_POWER: _power(),
        REG_STRINGS: _strings(),
        REG_BAT_INV: [120, 0],                               # 12 V: inget batteripaket
        REG_BMS: _bms_zero(),
    })
    em, _ = d.poll()
    assert "battery" not in em


def test_bms_blocket_galler_fortfarande_nar_det_svarar(monkeypatch):
    d = _driver(monkeypatch, {
        REG_POWER: _power(bat_w_vendor=1000),                # laddar ur 1000 W
        REG_STRINGS: _strings(energy_pct_raw=1020),
        REG_BAT_INV: [4517, 0],
        REG_BMS: _bms_pack(soc_raw=8500),
    })
    em, _ = d.poll()
    bat = em["battery"]
    assert bat["W"] == -1000
    assert bat["SoC_nom_fract"] == pytest.approx(0.85)       # från BMS, inte 0x406F
    assert bat["V"] == pytest.approx(480.0)


def test_bms_blocket_svarar_inte_men_vaxelriktaren_mater_batteri(monkeypatch):
    d = _driver(monkeypatch, {
        REG_POWER: _power(bat_w_vendor=200),
        REG_STRINGS: _strings(energy_pct_raw=5000),
        REG_BAT_INV: [4800, 0],
    })
    em, _ = d.poll()
    assert em["battery"]["W"] == -200
    assert em["battery"]["SoC_nom_fract"] == pytest.approx(0.5)
