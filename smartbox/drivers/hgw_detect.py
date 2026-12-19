"""hgw_detect.py - detektera HGW (hetgasvarmvatten) på Thermia-värmepumpar (#587).

Thermia Diplomat Optimum G3 (m.fl.) har ingen digital "hgw_on"-utgång på styrkortet:
HGW-växlaren värmer varmvatten hydrauliskt ur hetgasen medan kompressorn värmer huset.

- ThermIQ exponerar temperaturgivaren `hgw_water_t` (och `opt_hgw_installed`), så där
  syns HGW direkt när kompressorn kör husvärme och `hgw_water_t > water_temp + 2 °C`.
- Husdata H66 exponerar inte `hgw_water_t`, bara 39 standardregister. På H66 syns HGW
  tydligt som stigande varmvattentemperatur (`water_temp_top`) under pågående husvärme
  (`compressor_running == 1`, `hotwater_valve == 0`) medan `hot_gas_temp > water_temp + 5 °C`,
  med 10 minuters karenstid efter avslutad vanlig varmvattenkörning.
"""
import time

POST_VV_GRACE_S = 600.0      # 10 min karenstid efter hotwater_valve == 1 (undvik eftervärme)
MAX_GAP_S = 300.0            # glapp > 5 min återställer pågående husvärmepass
WINDOW_S = 2100.0            # 35 min rullande fönster (H66 rapporterar hela grader)
HOLD_S = 1200.0              # 20 min hålltid efter senaste +1 °C-steg utan tappning
MIN_RISE_C = 1.0             # minsta temperaturökning i tanken för att bekräfta HGW
MIN_HOT_GAS_MARGIN_C = 5.0   # hetgas måste vara minst 5 °C varmare än varmvattnet
THERMIQ_HGW_MARGIN_C = 2.0   # hgw_water_t måste vara minst 2 °C över boiler_t


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


class HgwDetector:
    """Tillståndsfull HGW-detektor för Husdata H66 (helt ren logik, ingen I/O)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._last_vv_ts = None
        self._pts = []
        self._active_until = None
        self._last_active_water = None

    def update(self, compressor_running, hotwater_valve, water_temp, hot_gas_temp=None, now_ts=None):
        """Returnerar 1 (HGW aktiv), 0 (ej aktiv) eller None (saknad grunddata)."""
        if compressor_running is None:
            return None
        ts = float(time.time() if now_ts is None else now_ts)
        comp = bool(compressor_running)
        vv = bool(hotwater_valve) if hotwater_valve is not None else False
        w = _num(water_temp)
        hg = _num(hot_gas_temp)

        if vv:
            self._last_vv_ts = ts
            self._pts.clear()
            self._active_until = None
            self._last_active_water = None
            return 0

        if not comp:
            self._pts.clear()
            self._active_until = None
            self._last_active_water = None
            return 0

        if w is None:
            return None

        if self._last_vv_ts is not None and (ts - self._last_vv_ts) < POST_VV_GRACE_S:
            self._pts.clear()
            self._active_until = None
            self._last_active_water = None
            return 0

        if self._pts and (ts - self._pts[-1][0]) > MAX_GAP_S:
            self._pts.clear()
            self._active_until = None
            self._last_active_water = None

        hg_ok = (hg is None) or (hg > w + MIN_HOT_GAS_MARGIN_C)

        cutoff = ts - WINDOW_S
        self._pts = [(t, wt) for (t, wt) in self._pts if t >= cutoff]
        prev_w = self._pts[-1][1] if self._pts else None
        min_w = min((wt for _, wt in self._pts), default=w)

        active = False
        if hg_ok:
            if prev_w is not None and w > prev_w and w >= min_w + MIN_RISE_C:
                self._active_until = ts + HOLD_S
                self._last_active_water = w
                active = True
            elif self._active_until is not None and ts <= self._active_until:
                if w >= (self._last_active_water if self._last_active_water is not None else w):
                    if self._last_active_water is not None and w > self._last_active_water:
                        self._active_until = ts + HOLD_S
                        self._last_active_water = w
                    active = True
                else:
                    self._active_until = None
                    self._last_active_water = None
        else:
            self._active_until = None
            self._last_active_water = None

        self._pts.append((ts, w))
        return 1 if active else 0


def detect_thermiq_hgw(compressor_on, hotwater_on, hgw_installed, hgw_water_t, water_temp):
    """Direkt HGW-detektion för ThermIQ (via hgw_water_t). Returnerar 1, 0 eller None."""
    if hgw_installed is not None and not bool(hgw_installed):
        return 0
    if compressor_on is None:
        return None
    if not bool(compressor_on) or bool(hotwater_on):
        return 0
    hgw_t = _num(hgw_water_t)
    w = _num(water_temp)
    if hgw_t is None or w is None:
        return None
    return 1 if hgw_t > w + THERMIQ_HGW_MARGIN_C else 0
