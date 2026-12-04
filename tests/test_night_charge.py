"""#645 GARO och andra boxar som bara kan på eller av: de billigaste timmarna under natten.

Fönstret får gå över midnatt. En saknad kvart stoppar hela natten. Utanför fönstret
slås boxen av även utan priser. Säkringen kräver 6 A, och en box som redan är på
räknas inte som sin egen belastning.
"""
from datetime import datetime, timedelta
import zoneinfo

import night_charge as n

SWE = zoneinfo.ZoneInfo("Europe/Stockholm")
NIGHT = datetime(2026, 12, 3, 22, 0, tzinfo=SWE)   # torsdag, inte sommartid

PRICES = {22: 2.00, 23: 1.00, 0: 0.80, 1: 0.50, 2: 0.20, 3: 0.20, 4: 0.40, 5: 0.90}


def price_at(t):
    return PRICES.get(t.hour)


def box(**kw):
    base = {
        "name": "GARO", "entity": "sensor.garo_garo", "service": "garo_wallbox.set_mode",
        "on": "ALWAYS_ON", "off": "ALWAYS_OFF", "hours": 3, "start": "22:00", "end": "06:00",
        "amps": 16, "phases": 3,
    }
    base.update(kw)
    return {"enabled": True, "control": False, "boxes": [base]}


def at(hour, minute=30):
    # Natten som börjar 3 dec 22:00. Timmarna efter midnatt är 4 dec.
    return datetime(2026, 12, 3 if hour >= 22 else 4, hour, minute, tzinfo=SWE)


def test_tre_billigaste_och_tidigare_timme_vid_lika_pris():
    cfg = n.boxes(box())[0]
    hours = n.night_hours(at(2), 22, 6)
    assert [h.hour for h in hours] == [22, 23, 0, 1, 2, 3, 4, 5]
    prices = {h: n.hour_price(h, price_at) for h in hours}
    assert {h.hour for h in n.choose(hours, prices, 3)} == {2, 3, 4}
    mode, why, price = n.decision(at(2), cfg, price_at, 20, False, 16)
    assert (mode, why) == ("on", "en av de billigaste") and price == 0.20
    assert n.decision(at(3), cfg, price_at, 20, False, 16)[0] == "on"
    assert n.decision(at(23), cfg, price_at, 20, False, 16)[0] == "off"
    assert n.decision(at(5), cfg, price_at, 20, False, 16)[1] == "inte en av de billigaste"
    assert n.decision(at(22, 0), cfg, price_at, 20, False, 16)[1] == "inte en av de billigaste"
    end = datetime(2026, 12, 4, 6, 0, tzinfo=SWE)
    assert n.decision(end, cfg, price_at, 20, False, 16)[1] == "utanför natten"
    whole = n.boxes(box(hours=8))[0]
    assert n.decision(at(22, 0), whole, price_at, 20, False, 16)[0] == "on"


def test_utanfor_natten_av_aven_nar_pris_saknas():
    cfg = n.boxes(box())[0]
    mode, why, _ = n.decision(at(10), cfg, lambda t: None, None, False, 16)
    assert (mode, why) == ("off", "utanför natten")
    assert n.decision(NIGHT, cfg, lambda t: None, 20, False, 16)[1] == "pris saknas"


def test_saknad_kvart_gor_hela_natten_okand():
    cfg = n.boxes(box())[0]

    def broken(t):
        if t.hour == 4 and t.minute == 30:
            return None
        return price_at(t)

    assert n.decision(at(2), cfg, broken, 20, False, 16)[0] is None


def test_sakringen_stanger_av_men_boxens_egen_strom_raknas_inte_dubbelt():
    cfg = n.boxes(box())[0]
    now = at(2)
    assert n.decision(now, cfg, price_at, 5, False, 16)[1] == "säkringen har inte utrymme"
    assert n.decision(now, cfg, price_at, 5, True, 16)[0] == "on"
    assert n.decision(now, cfg, price_at, 5, True, 0)[0] == "off"
    assert n.decision(now, cfg, price_at, None, False, 16)[1] == "elmätaren svarar inte"


def test_ogiltig_box_hoppas_over_och_styrning_ar_av_tills_control():
    assert n.boxes({"enabled": False, "boxes": [box()["boxes"][0]]}) == []
    assert n.boxes(box(entity="light.garo", hours=0, on="ALWAYS_ON", off="ALWAYS_ON")) == []
    assert n.boxes(box(start="22:30", hours=True)) == []
    cfg = box()
    assert n.Controller(cfg).control is False
    cfg["control"] = True
    assert n.Controller(cfg).control is True
    assert n.boxes(box(hours=8))[0]["hours"] == 8


def test_skugga_skriver_inte_och_styrning_skriver_ratt_tjanst_en_gang():
    state = {"sensor.garo_garo": "ALWAYS_OFF"}
    written, recorded = [], []

    def read(entity):
        return state.get(entity)

    def write(domain, service, data):
        written.append((domain, service, data))
        return True

    shadow = n.Controller(box())
    now = at(2)
    notes = shadow.tick(now, price_at, 20, read, write, lambda w, d: recorded.append((w, d)), False)
    assert written == [] and recorded and recorded[0][0] == "Nattladdning"
    assert "ALWAYS_ON" in notes[0]

    state["sensor.garo_garo"] = "SCHEMA"
    raw = box()
    raw["control"] = True
    live = n.Controller(raw)
    notes = live.tick(now, price_at, 20, read, write, lambda w, d: recorded.append((w, d)), False)
    assert written == [("garo_wallbox", "set_mode", {"entity_id": "sensor.garo_garo", "mode": "ALWAYS_ON"})]
    assert "ALWAYS_ON" in notes[0] and len(recorded) == 1
    notes = live.tick(now, price_at, 20, read, write, lambda *a: None, False)
    assert len(written) == 1 and notes == []
    state["sensor.garo_garo"] = "ALWAYS_ON"
    assert live.tick(now + timedelta(minutes=1), price_at, 20, read, write, lambda *a: None, False) == []


def test_effektgivare_anvands_nar_boxen_redan_ar_pa():
    state = {"sensor.garo_garo": "ALWAYS_ON", "sensor.garo_effekt": 0}
    written = []
    raw = box(power="sensor.garo_effekt")
    raw["control"] = True
    live = n.Controller(raw)
    now = at(2)
    notes = live.tick(now, price_at, 5, lambda e: state.get(e) if e.startswith("sensor.garo_garo") else None,
                      lambda *a: written.append(a) or True, lambda *a: None, False,
                      read_power=lambda e: state.get(e))
    assert written and written[0][2]["mode"] == "ALWAYS_OFF" and "säkringen" in notes[0]
