"""FTW-lärdomar punkt 7+8 (Emil 2026-12-21: "kör alla").

7. Inlärning nollställs inte av drivrutins-/imageuppdatering: den nycklas på mätningens
   betydelse (battery_learning.MEASUREMENT_REVISION), sista goda modellen sparas och
   återställs, tunn ny historik fylls i från förra modellen med loggad orsak, och en
   gammal sol-/baslastprofil tjänar vidare i stället för att kastas till {}.
8. Batteriets slutvärde vid horisontens slut = nästa laddnings kostnad (stilens percentil
   av senaste veckans köppriser), inte de kvarvarande timmarnas pris - annars hamstrar
   batteriet hela kvällen när morgondagens priser ännu inte publicerats (~13:00).
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import battery_learning
import battery_plan
import learning


def _evening_slots():
    """18:00-24:00, bara dyra timmar kända (morgondagens priser ej publicerade)."""
    t = datetime(2026, 12, 21, 18)
    return [{"t": t + timedelta(minutes=15 * i), "buy": 3.0, "sell": 2.0,
             "load_kw": 0.3, "solar_kw": 0.0, "ev_kw": 0.0} for i in range(24)]


def test_kvallshorisont_hamstrar_utan_nasta_laddnings_kostnad():
    # Före: slutvärdet = 25:e percentilen av kvarvarande (dyra) timmar -> hamstra.
    r = battery_plan.optimize(_evening_slots(), 8.0, 10.0, 1.0, 10.0, 5.0, 5.0)
    assert r["terminal_value_source"] == "horizon_percentile"
    assert r["rows"][23]["soc_kwh"] > 5.0
    assert r["saving_kr"] == 0.0


def test_slutvarde_nasta_laddning_laddar_ur_pa_dyr_kvall():
    # Efter: kvarvarande energi värderas till nästa billiga laddning (1,0 kr/kWh).
    r = battery_plan.optimize(_evening_slots(), 8.0, 10.0, 1.0, 10.0, 5.0, 5.0,
                              terminal_next_charge_buy=1.0)
    assert r["terminal_value_source"] == "next_charge_history"
    assert r["terminal_value_sek_per_kwh"] < 1.0
    assert r["rows"][23]["soc_kwh"] == 1.0          # urladdat till reserven vid midnatt
    assert r["saving_kr"] > 4.0                      # samma slutvärde båda sidor: ärlig jämförelse


def test_nasta_laddnings_kostnad_ur_prishistorik():
    start = datetime(2026, 12, 14, tzinfo=timezone.utc)
    hist = [(start + timedelta(minutes=15 * i), 0.2 if i % 96 < 48 else 2.0)
            for i in range(7 * 96)]
    cheap = battery_plan._next_charge_buy(hist, 25, timezone.utc)
    assert cheap is not None and cheap < 1.5         # billiga nattimmar, inte kvällstoppen
    assert battery_plan._next_charge_buy(hist[:50], 25, timezone.utc) is None   # för tunn historik
    assert battery_plan._next_charge_buy([], 25, timezone.utc) is None


def _model(use, revision=battery_learning.MEASUREMENT_REVISION):
    return {"learned": {}, "use": use, "measurement_revision": revision}


def test_tunn_ny_inlarning_behaller_forra_modellen_med_orsak():
    previous = _model({"efficiency": 0.91, "capacity_kwh": 9.5, "solar_factor": {12: 0.8}})
    new = _model({"solar_factor": {12: 0.85}})       # historiken räckte bara till solrättningen
    merged, reason = battery_learning.merge_previous(previous, new)
    assert merged["use"]["efficiency"] == 0.91       # inte nollställd till config
    assert merged["use"]["capacity_kwh"] == 9.5
    assert merged["use"]["solar_factor"] == {12: 0.85}   # ny data vinner per nyckel
    assert merged["kept_from_previous"] == ["capacity_kwh", "efficiency"]
    assert reason and "behåller förra modellens värden" in reason


def test_andrad_matbetydelse_anvander_inte_forra_modellen():
    previous = _model({"efficiency": 0.91}, revision="gammal-betydelse-v0")
    new = _model({})
    merged, reason = battery_learning.merge_previous(previous, new)
    assert merged["use"] == {}
    assert reason and "mätbetydelse ändrad" in reason


def test_komplett_ny_inlarning_ingen_loggrad():
    previous = _model({"efficiency": 0.91})
    new = _model({"efficiency": 0.92, "capacity_kwh": 9.4})
    merged, reason = battery_learning.merge_previous(previous, new)
    assert merged is new and reason is None


def test_modell_sparas_och_aterstalls_over_omstart():
    model = _model({"efficiency": 0.91, "solar_factor": {12: 0.8},
                    "load_profile": {(0, 18): 1.4, (6, 7): 0.9}})
    data = battery_learning.model_to_dict(model, now=datetime(2026, 12, 21, 12, 0))
    back = battery_learning.model_from_dict(data, now=datetime(2026, 12, 22, 12, 0))
    assert back["use"]["efficiency"] == 0.91
    assert back["use"]["solar_factor"] == {12: 0.8}
    assert back["use"]["load_profile"] == {(0, 18): 1.4, (6, 7): 0.9}
    # För gammal eller annan mätbetydelse återställs aldrig tyst.
    assert battery_learning.model_from_dict(data, now=datetime(2027, 2, 1)) is None
    data["measurement_revision"] = "annan-v9"
    assert battery_learning.model_from_dict(data, now=datetime(2026, 12, 22)) is None
    assert battery_learning.model_from_dict(None) is None
    assert battery_learning.model_to_dict(_model({})) is None


def test_gammal_solprofil_tjanar_vidare_i_stallet_for_tom():
    learning._cached_solar_profile = None
    learning._cached_solar_time = None
    stored = {(6, 12): 8000.0}
    with patch.object(learning, "_too_little_data_recently", return_value=True), \
            patch.object(learning, "_stored_profile", return_value=(stored, 72.0)):
        assert learning.get_solar_profile() == stored


def test_gammal_baslastprofil_tjanar_vidare_i_stallet_for_tom():
    learning._cached_base_load_profile = None
    learning._cached_base_load_time = None
    stored = {(0, 18): 2.1}
    with patch.object(learning, "_too_little_data_recently", return_value=True), \
            patch.object(learning, "_stored_profile", return_value=(stored, 72.0)):
        assert learning.get_base_load_profile() == stored
