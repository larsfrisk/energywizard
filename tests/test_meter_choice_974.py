"""#974 variant A: förslaget till huvudmätare räknas ut, fel val stoppas.

Verkligt fall 2026-12-16 (odlan-installationen): fem Tibber Pulse-sensorer,
bara "Effekt" är husets huvudmätare.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "smartbox"))

import meter_choice  # noqa: E402
import pump_meter  # noqa: E402
import pytest  # noqa: E402

PULSE = [
    {"entity": "sensor.tibber_pulse_effekt", "name": "Tibber Pulse Effekt",
     "state": "3119", "unit": "W", "state_class": "measurement"},
    {"entity": "sensor.tibber_pulse_elproduktion", "name": "Tibber Pulse Elproduktion",
     "state": "0", "unit": "W", "state_class": "measurement"},
    {"entity": "sensor.tibber_pulse_genomsnittlig_effekt",
     "name": "Tibber Pulse Genomsnittlig effekt", "state": "2539", "unit": "W",
     "state_class": None},
    {"entity": "sensor.tibber_pulse_max_effekt", "name": "Tibber Pulse Max effekt",
     "state": "12892", "unit": "W", "state_class": None},
    {"entity": "sensor.tibber_pulse_min_effekt", "name": "Tibber Pulse Min effekt",
     "state": "0", "unit": "W", "state_class": None},
]


def test_pulse_effekt_recommended_others_wrong():
    by = {e["entity"]: e for e in meter_choice.annotate(PULSE)}
    assert by["sensor.tibber_pulse_effekt"]["verdict"] == "recommended"
    for ent in ("elproduktion", "genomsnittlig_effekt", "max_effekt", "min_effekt"):
        row = by[f"sensor.tibber_pulse_{ent}"]
        assert row["verdict"] == "wrong", ent
        assert row["reason"], ent  # varningen ska förklara varför


def test_recommend_main_picks_pulse_effekt():
    rec = meter_choice.recommend_main(PULSE)
    assert rec and rec["entity"] == "sensor.tibber_pulse_effekt"


def test_recommend_none_when_ambiguous():
    two = [
        {"entity": "sensor.a_effekt", "name": "A Effekt", "unit": "W",
         "state_class": "measurement"},
        {"entity": "sensor.b_effekt", "name": "B Effekt", "unit": "W",
         "state_class": "measurement"},
    ]
    assert meter_choice.recommend_main(two) is None


def test_unknown_sensor_is_ok_never_stopped():
    c = meter_choice.classify("sensor.min_givare", "Min givare", None, "W")
    assert c["verdict"] == "ok"


def test_energy_counter_is_wrong():
    c = meter_choice.classify("sensor.hus_energi", "Hus Energi", "total_increasing", "kWh")
    assert c["verdict"] == "wrong"


def test_same_meter_for_house_and_pump_rejected():
    with pytest.raises(pump_meter.MeterError, match="samma mätare"):
        pump_meter.normalize({
            "pump": {"mode": "total", "entities": ["sensor.tibber_pulse_effekt"]},
            "main": {"entities": ["sensor.tibber_pulse_effekt"]},
            "others": [],
        })


def test_empty_pump_meter_is_fine():
    cfg = pump_meter.normalize({
        "pump": {"mode": "total", "entities": []},
        "main": {"entities": ["sensor.tibber_pulse_effekt"]},
        "others": [],
    })
    assert cfg["pump"]["entities"] == []
    assert cfg["main"]["entities"] == ["sensor.tibber_pulse_effekt"]
