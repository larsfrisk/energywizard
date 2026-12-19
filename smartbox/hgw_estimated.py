"""Beräknad HGW för Husdata (#587) - EnergyWizards egen kod, inte vendored driver.

Husdata saknar HGW-register; signaturen verifierades mot pumpdisplayen hos Emil
2026-12-19. Märks alltid beräknad i UI:t.
"""
import time

POST_VV_GRACE_S = 600.0      # 10 min karenstid efter hotwater_valve == 1 (undvik eftervärme)
MAX_GAP_S = 300.0            # glapp > 5 min återställer pågående husvärmepass
WINDOW_S = 3600.0            # 60 min rullande fönster för >= 2 °C-stigningen
MIN_RISE_C = 2.0             # minsta ökning i tanktoppen (1 °C falsktriggade på avrundning)
MIN_HOT_GAS_C = 65.0        # hetgasen måste vara varm nog för HGW-växlaren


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
        self._active = False

    def update(self, compressor_running, hotwater_valve, water_temp, hot_gas_temp=None, now_ts=None, aux_heat=False):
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
            self._active = False
            return 0

        if aux_heat:
            # Tillsats i fönstret: stigningen kan komma från elpatronen, inte HGW.
            self._pts.clear()
            self._active = False
            return 0

        if not comp:
            self._pts.clear()
            self._active = False
            return 0

        if w is None:
            return None

        if self._last_vv_ts is not None and (ts - self._last_vv_ts) < POST_VV_GRACE_S:
            self._pts.clear()
            self._active = False
            return 0

        if self._pts and (ts - self._pts[-1][0]) > MAX_GAP_S:
            self._pts.clear()
            self._active = False

        cutoff = ts - WINDOW_S
        self._pts = [(t, wt) for (t, wt) in self._pts if t >= cutoff]
        min_w = min((wt for _, wt in self._pts), default=w)

        if not self._active:
            hg_ok = hg is not None and hg >= MIN_HOT_GAS_C
            if hg_ok and w >= min_w + MIN_RISE_C and len(self._pts) >= 2:
                self._active = True

        self._pts.append((ts, w))
        return 1 if self._active else 0


