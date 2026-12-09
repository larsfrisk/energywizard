"""'Vad görs nu och varför' per enhet (smartbox/decision_summary.py)."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from decision_summary import summarize

LOG = [
    "🔴 Grundläge: Dyr el (1.20 kr >= 0.90 kr). Värmepump styrs ner till sparläge.",
    "🚗 Prio 3 (EV Plan): Laddar enligt schema. Husets säkring tillåter 14A. Sätter Nissan: 0A, Tesla: 14A.",
    "🛁 Prio 4 (SPA): Bilen laddas. Pausar badets uppvärmning under laddfönstret så att mer ström finns kvar till bilen.",
    "🛑 Prio 5 (HUS): För varmt inne (22.6°C >= 22.5°C). Mjukt kompressor-stopp aktiverat (-3.5°C).",
    "💡 Prio 10 (PEAK): Peak Shaving är inaktiverat av användaren. Skyddar ej effekttak.",
]


def test_native_hot_water_schedule_overrides_legacy_failsafe_message():
    tz = ZoneInfo("Europe/Stockholm")
    now = datetime(2026, 11, 26, 19, tzinfo=tz)
    start = datetime(2026, 11, 27, 0, tzinfo=tz).timestamp()
    logs = ["💧 Prio 6 (VV-FAILSAFE): Tvingar varmvatten!"]
    assert summarize(logs)["items"][0]["text"] == "Tvingar varmvatten!"
    state = {"state": "planned", "start": start}
    assert summarize(logs, hot_water=state, now=now)["items"][0]["text"] == "Varmvatten planerat till 27/11 kl 00:00."
    assert summarize(logs, hot_water={"state": "start_pending"}, now=now)["items"][0]["text"] == "Varmvatten väntar på bekräftad start."
    assert summarize(logs, hot_water={}, now=now)["items"][0]["text"] == "Ingen starttid bekräftad för varmvatten."


def test_en_rad_per_enhet_och_brus_bort():
    s = summarize(LOG)
    keys = [i["key"] for i in s["items"]]
    assert keys == ["elbil", "varmepump", "spabad"]           # ingen 'effekt' - bara brus
    assert not any("inaktiverat" in i["text"] for i in s["items"])


def test_sista_raden_per_enhet_vinner():
    """Grundläget sa 'dyr el', men Prio 5 (som körs senare) bestämde - det är den som visas."""
    pump = next(i for i in summarize(LOG)["items"] if i["key"] == "varmepump")
    assert pump["text"].startswith("För varmt inne")


def test_text_utan_emoji_och_prio_prefix():
    spa = next(i for i in summarize(LOG)["items"] if i["key"] == "spabad")
    assert spa["text"] == "Bilen laddas. Pausar badets uppvärmning under laddfönstret så att mer ström finns kvar till bilen."
    assert spa["label"] == "Spabad" and spa["icon"] == "🛁"


def test_rubriken_ar_inte_peak_shaving_brus():
    s = summarize(LOG, {"ev": {"tesla": {"limit_a": 14}}})
    assert s["headline"].startswith("Elbil: Laddar enligt schema")
    s2 = summarize(LOG, {"ev": {"tesla": {"limit_a": 0}}})
    assert s2["headline"].startswith("Värmepump: För varmt inne")


def test_effekttaket_leder_nar_det_faktiskt_stryper():
    log = LOG[:-1] + ["🚨 Prio 10 (PEAK): Energibudget nådd! (4.10/4.00 kWh). STRYPER VÄRMEPUMP, Varmvatten och EV & Spa!"]
    s = summarize(log, {"ev": {"tesla": {"limit_a": 0}}})
    assert s["headline"].startswith("Effekttak: Energibudget nådd")


def test_pilar_blir_tankstreck():
    s = summarize(["🛁 Prio 4 (SPA): Minuspris -> Värmer bad till max för termisk lagring."])
    assert s["items"][0]["text"] == "Minuspris – Värmer bad till max för termisk lagring."


def test_tom_logg():
    assert summarize([]) == {"headline": "Utvärderar…", "items": []}


def test_riktig_gpm_utvardering_ger_inte_peak_shaving_som_rubrik():
    """Kör motorn på riktigt (peak shaving avstängd) - rubriken ska handla om huset, inte om brus."""
    from gpm import GlobalPriorityManager
    g = GlobalPriorityManager()
    actions = g.evaluate({"now": datetime(2026, 11, 2, 18, 0), "current_price": 2.0, "all_prices": [0.3] * 32 + [2.0] * 64,
                          "dynamic_limit": 0.3, "hysteresis": 0.2, "car_ids": [], "peak_shaving_enabled": False,
                          "indoor_temp": 21.0, "indoor_min": 19.0, "indoor_max": 22.5, "outdoor_avg_5d": 0.0})
    assert any("inaktiverat" in l for l in actions["log"])     # motorn loggar fortfarande bruset...
    s = summarize(actions["log"], actions)
    assert "inaktiverat" not in s["headline"]                   # ...men det visas inte som beslut
    assert any(i["key"] == "varmepump" for i in s["items"])


def test_prio_5b_rumsaterkoppling_vinner_over_grundlaget():
    """2026-11-20: 'Prio 5b' kändes inte igen, så sammanfattningen sa 'Dyr el, styrs ner till sparläge' medan
    rumsåterkopplingen beställde 21,5 °C och pumpen gick."""
    log = [
        "🔴 Grundläge: Dyr el (2.79 kr >= 1.85 kr). Värmepump styrs ner till sparläge.",
        "  🌡️ Prio 5b (HUS): Rumsåterkoppling sätter börvärdet till 21.5 °C. Nära golvet, de två kallaste rummen 20.6 °C.",
    ]
    pump = next(i for i in summarize(log)["items"] if i["key"] == "varmepump")
    assert "21.5" in pump["text"] and "sparläge" not in pump["text"]


def test_kompressorlaset_doljer_inte_bestallt_borvarde():
    """#517: låset loggas efter rumsåterkopplingen. Beslutet är börvärdet, inte sparläget och inte låsraden."""
    log = [
        "🔴 Grundläge: Dyr el (2.43 kr >= 2.19 kr). Värmepump styrs ner till sparläge.",
        "🌡️ Prio 5b (HUS): Rumsåterkoppling sätter börvärdet till 17.5 °C. ML: lägsta börvärde som håller golvet.",
        "⚙️ Prio 8 (KOMPRESSOR): Anti-Short-Cycle -> Låst i läge EXPENSIVE till 15:03.",
    ]
    pump = next(i for i in summarize(log)["items"] if i["key"] == "varmepump")
    assert pump["text"].startswith("Rumsåterkoppling sätter börvärdet till 17.5")
    assert "sparläge" not in pump["text"] and "Låst" not in pump["text"]
    assert summarize(log)["headline"].startswith("Värmepump: Rumsåterkoppling")


def test_kompressorlaset_visar_borvardet_nar_det_andrar_det():
    log = [
        "🌡️ Prio 5b (HUS): Rumsåterkoppling sätter börvärdet till 22.0 °C. Billigt.",
        "⚙️ Prio 8 (KOMPRESSOR): Anti-Short-Cycle -> Låst i läge EXPENSIVE till 15:03, börvärde 20.0 °C.",
    ]
    pump = next(i for i in summarize(log)["items"] if i["key"] == "varmepump")
    assert "20.0" in pump["text"] and "börvärde" in pump["text"]
    assert "22.0" not in pump["text"]


def test_skuggraden_ar_inget_beslut():
    log = [
        "🔴 Grundläge: Dyr el (2.79 kr >= 1.85 kr). Värmepump styrs ner till sparläge.",
        "🧪 Prio 5b (HUS): Rumsåterkoppling i skugga skulle sätta 21.5 °C, nu 18.0 °C. Nära golvet.",
    ]
    pump = next(i for i in summarize(log)["items"] if i["key"] == "varmepump")
    assert "sparläge" in pump["text"]
