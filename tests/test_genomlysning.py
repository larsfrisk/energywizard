"""Genomlysningen som automatiskt test (Emil 2026-12-16): syntetiska
husprofiler från kvällens verkliga fel hos Emil + Anton. Fäller bygget
när gränssnittet ljuger."""
import genomlysning
import house_config

ANTON = {  # odlan: Atria/Husdata, Growatt utan klämma, Balboa, Kia utan SOC, inget batteri
    "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
    "spa": {"enabled": True, "driver": "balboa", "entities": {"current_temp": "climate.bp6013g1"}},
    "solar": {"enabled": True, "driver": "generic_number",
              "entities": {"pv_power_w": "sensor.solceller_total_effekt"}},
    "evs": [{"id": "kia_optima", "driver": "generic_ev", "battery_kwh": 11.26,
             "name": "Kia Optima SW PHEV 2019"}],
}
EMIL = {  # nucen: pump, sol, bilar, spa, inget husbatteri
    "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
    "solar": {"enabled": True, "driver": "solaredge"},
    "evs": [{"id": "leaf", "driver": "nissan", "battery_kwh": 40, "name": "Leaf"}],
}
TOM = {}
NIBE = {"heat_pump": {"enabled": True, "driver": "nibe_f370"}}


def test_profiler_utan_logner():
    for cfg in (ANTON, EMIL, TOM, NIBE):
        assert genomlysning.check(cfg, registered=True, lamp_entitled=True) == []


def test_tomt_batteriskal_falls():
    cfg = {**ANTON, "battery": {"enabled": True}}
    # Skalet städas av battery_settings-regeln; UI:t får inte visa styrning.
    assert house_config.battery_settings(cfg)["control"] == "av"
    assert genomlysning.check(cfg) == []


def test_skanning_skriver_aldrig_over_bil():
    gen = {"evs": [{"id": "generic_ev", "driver": "generic_ev", "battery_kwh": 60}]}
    car = house_config.merge_setup_config(ANTON, gen)["evs"][0]
    assert car["id"] == "kia_optima" and car["battery_kwh"] == 11.26


def test_lampor_registrerad():
    assert genomlysning.check(ANTON, registered=True, lamp_entitled=False)


def test_anonym_rapport_innehaller_inget_personligt():
    p = genomlysning.report_payload(ANTON, [{"code": "x", "equipment": "spa"}], "1.2.3", "SE3")
    text = str(p)
    assert "bp6013" not in text and "kia" not in text.lower()
    assert p["equipment"] == ["ev", "heat_pump", "solar", "spa"]
