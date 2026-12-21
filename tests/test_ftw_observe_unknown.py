"""FTW-lärdomarna 3+4 (2026-12-21): observe-only/skuggläge skriver aldrig,
och okänt är inte senaste värdet.

3. Det schemalagda nattliga batteriprovet gick via shadow.bypass() och
   skrev ladda/ladda ur + pausade elbilar även i skuggläge - alltså kunde
   ett hus som lämnat styrningen till ett annat system ändå få batteriet
   rört varje natt. Bara ägarens eget tryck får gå igenom skuggläget.
4. Summor över flera växelriktare/batteribankar räknade bort den som inte
   svarade och presenterade delsumman som total (Antons Growatt-väg).
   En tyst del gör totalen okänd (None), aldrig delsumma, aldrig 0.
"""
import battery_power_test as bpt
import homeassistant
from drivers.battery_generic import GenericBatteryDriver
from drivers.solar_generic import GenericNumberSolarDriver


class _Shadow:
    def __init__(self, on):
        self.on = on

    def active(self):
        return self.on

    class bypass:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False


class _Settings:
    def __init__(self):
        self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **kw):
        self.data.update(kw)


def _ctx(applied):
    class Drv:
        def supported_intents(self):
            return {"charge", "discharge", "auto"}

        def read_state(self):
            return {"soc_pct": 60, "power_w": 0}

    return {"driver": Drv(), "cfg": {"max_power_w": 5000, "control": "styr"},
            "apply": lambda intent, w: applied.append(intent) or True,
            "cap": lambda intent, w, assumed=None: 20000,
            "pause_ev": lambda s: False, "resume_ev": lambda: None}


def test_schemalagt_batteriprov_skriver_aldrig_i_skugglage():
    applied = []
    ok, why = bpt.start(_ctx(applied), _Settings(), lambda *a: None,
                        _Shadow(on=True), scheduled=True)
    assert ok is False and "Skuggläge" in why
    assert applied == []          # ingenting skickades, inte ens auto


def test_manuellt_batteriprov_i_skugglage_ar_agarens_tryck(monkeypatch):
    # Knappen "Starta batteriprov nu" är ägarens uttryckliga tryck, som
    # systemtestet: den får gå igenom. Schemat får det inte (testet ovan).
    import system_test
    monkeypatch.setattr(system_test, "acquire", lambda: True)
    monkeypatch.setattr(system_test, "release", lambda: None)
    monkeypatch.setattr(bpt, "run_all", lambda *a, **kw: [])
    applied = []
    ok, _why = bpt.start(_ctx(applied), _Settings(), lambda *a: None,
                         _Shadow(on=True), scheduled=False,
                         sleep=lambda s: None)
    assert ok is True
    for _ in range(100):          # tråden är daemon; vänta in återställningen
        if applied:
            break
        import time
        time.sleep(0.05)
    assert applied == ["auto"]


def _vals(monkeypatch, vals):
    monkeypatch.setattr(homeassistant, "_get_numeric_state",
                        lambda e: vals.get(e))
    monkeypatch.setattr(homeassistant, "get_power_w",
                        lambda e: vals.get(e))
    monkeypatch.setattr(homeassistant, "_states_cache", {})


def test_sol_summa_okand_om_en_vaxelriktare_tyst(monkeypatch):
    _vals(monkeypatch, {"sensor.vr1": 3000.0, "sensor.vr2": None,
                        "sensor.vr1_today": 10.0, "sensor.vr2_today": None})
    d = GenericNumberSolarDriver(
        {"pv_power_w": ["sensor.vr1", "sensor.vr2"],
         "today_kwh": ["sensor.vr1_today", "sensor.vr2_today"],
         "sum_inverters": True})
    r = d.read_production()
    assert r["pv_power_w"] is None and r["today_kwh"] is None


def test_batteribankar_okanda_om_en_tyst(monkeypatch):
    _vals(monkeypatch, {"sensor.soc1": 80.0, "sensor.soc2": None,
                        "sensor.p1": 1000.0, "sensor.p2": None,
                        "sensor.min1": 10.0, "sensor.min2": None})
    d = GenericBatteryDriver(entities={
        "soc": ["sensor.soc1", "sensor.soc2"], "bank_kwh": [10, 10],
        "power": ["sensor.p1", "sensor.p2"],
        "min_soc": ["sensor.min1", "sensor.min2"]})
    st = d.read_state()
    assert st["soc_pct"] is None        # inte 80 % från den svarande banken
    assert st["power_w"] is None        # inte delsumman 1000 W
    assert st["min_soc_pct"] is None


def test_batteribankar_summeras_nar_alla_svarar(monkeypatch):
    _vals(monkeypatch, {"sensor.soc1": 80.0, "sensor.soc2": 40.0,
                        "sensor.p1": 1000.0, "sensor.p2": 500.0,
                        "sensor.min1": 10.0, "sensor.min2": 20.0})
    d = GenericBatteryDriver(entities={
        "soc": ["sensor.soc1", "sensor.soc2"], "bank_kwh": [10, 30],
        "power": ["sensor.p1", "sensor.p2"],
        "min_soc": ["sensor.min1", "sensor.min2"]})
    st = d.read_state()
    assert st["soc_pct"] == 50.0        # kapacitetsvägt, inte rakt medel
    assert st["power_w"] == 1500.0
    assert st["min_soc_pct"] == 20.0


def test_ladd_och_urladdningssida_tyst_ar_okand(monkeypatch):
    _vals(monkeypatch, {"sensor.soc": 50.0, "sensor.ladd": 2000.0,
                        "sensor.urladd": None})
    d = GenericBatteryDriver(entities={
        "soc": "sensor.soc", "power_charge": "sensor.ladd",
        "power_discharge": "sensor.urladd"})
    assert d.read_state()["power_w"] is None   # inte +2000 som om urladdning vore 0
