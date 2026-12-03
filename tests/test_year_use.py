"""#603: årsförbrukning. En saknad månad är inte noll, och prognosen är ett spann."""
from datetime import datetime

from year_use import SWE, assemble, forecast_span, parse_history_csv, winters


def _year(year, values):
    return {(year, month): value for month, value in enumerate(values, start=1)}


def test_prognosen_ar_spannet_mellan_tidigare_ar():
    monthly = {}
    monthly.update(_year(2024, [50] * 6 + [50] + [80] * 5))
    monthly.update(_year(2025, [100] * 12))
    monthly.update(_year(2026, [200] * 6 + [50]))
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2400.0, "high": 3000.0, "years": 2}


def test_saknad_manad_hoppar_over_aret_och_blir_inte_noll():
    monthly = _year(2025, [100] * 12)
    monthly.update(_year(2026, [200] * 6 + [50]))
    broken = _year(2024, [50] * 12)
    del broken[(2024, 3)]
    monthly.update(broken)
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2400.0, "high": 2400.0, "years": 1}


def test_aret_behover_inte_borja_i_januari():
    monthly = _year(2025, [100] * 12)
    monthly.update({(2026, month): 200 for month in range(2, 7)})
    monthly[(2026, 7)] = 50
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2200.0, "high": 2200.0, "years": 1}


def test_ingen_prognos_utan_tidigare_ar_eller_i_januari():
    monthly = _year(2026, [200] * 6 + [50])
    now = datetime(2026, 7, 15, tzinfo=SWE)
    assert forecast_span(monthly, 2026, now) is None
    assert forecast_span(_year(2026, [10] * 12), 2026, datetime(2026, 1, 20, tzinfo=SWE)) is None


def test_tom_manad_ar_null_och_uppmatt_noll_finns_kvar():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 4.0), (datetime(2026, 3, 1, tzinfo=SWE), 0.0, None)]
    parts = [(datetime(2026, 1, 1, tzinfo=SWE), 2.0, None, 0.0, 1.0)]
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE))
    january, february, march = out["months"][:3]
    assert january["used_kwh"] == 10.0 and january["bought_kwh"] == 4.0
    assert january["ev_kwh"] == 2.0 and january["spa_kwh"] == 0.0 and january["pump_kwh"] is None
    assert january["source"] == "measured" and january["hot_water_kwh"] is None
    assert february["used_kwh"] is None and february["ev_kwh"] is None and february["source"] is None
    assert march["used_kwh"] == 0.0 and march["bought_kwh"] is None
    assert out["used_kwh"] == 10.0 and out["parts"]["spa_kwh"] == 0.0 and out["parts"]["pump_kwh"] is None


def test_vintern_visar_saknade_manader_som_null():
    monthly = {(2025, 11): 100.0, (2025, 12): 110.0, (2026, 1): 120.0}
    rows = winters(monthly, 2026)
    assert rows[0]["label"] == "2025/26"
    assert [item["used_kwh"] for item in rows[0]["months"]] == [100.0, 110.0, 120.0, None, None]


_HEAD = "manad;anvant_kwh;kopt_kwh;elbil_kwh;varmepump_kwh;varmvatten_kwh;spabad_kwh;ovrigt_kwh"


def test_csv_med_semikolon_decimalkomma_och_tom_cell_ar_inte_noll():
    rows, errors = parse_history_csv("\ufeff" + _HEAD + "\n2024-01;1 820,5;1 640;210;;140;0;\n")
    assert errors == []
    assert rows == [{"manad": "2024-01", "anvant_kwh": 1820.5, "kopt_kwh": 1640.0, "elbil_kwh": 210.0,
                     "varmvatten_kwh": 140.0, "spabad_kwh": 0.0}]
    short, short_errors = parse_history_csv("manad;anvant_kwh;kopt_kwh\n2023-12;10;9\n")
    assert short_errors == [] and short == [{"manad": "2023-12", "anvant_kwh": 10.0, "kopt_kwh": 9.0}]


def test_csv_rubrikerna_avgor_ordningen_och_sista_dubbletten_galler():
    text = "Köpt_kWh\tMånad\tanvant_kwh\n8\t2024-03\t10\n9\t2024-03\t11\n"
    rows, errors = parse_history_csv(text)
    assert rows == [{"manad": "2024-03", "anvant_kwh": 11.0, "kopt_kwh": 9.0}]
    assert "finns två gånger" in errors[0]


def test_csv_felaktiga_rader_tas_inte_med():
    text = _HEAD + "\n2024-13;1;1;;;;;\n2024-02;10;10;20;;;;\n2024-03;;;;;;\n"
    rows, errors = parse_history_csv(text)
    assert rows == []
    assert any("2024-13" in err for err in errors)
    assert any("mer än" in err for err in errors)
    assert any("minst ett tal" in err for err in errors)
    assert parse_history_csv("")[1] == ["Filen är tom"]
    assert "Saknar kolumn" in parse_history_csv("a;b\n1;2\n")[1][0]


def test_inskrivet_skriver_over_faltet_och_lamnar_resten():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 4.0)]
    parts = [(datetime(2026, 1, 1, tzinfo=SWE), 2.0, 3.0, None, 1.0)]
    history = [{"manad": "2026-01", "anvant_kwh": 12.5, "varmvatten_kwh": 1.5},
               {"manad": "2025-11", "anvant_kwh": 80}]
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE), history)
    january = out["months"][0]
    assert january["used_kwh"] == 12.5 and january["bought_kwh"] == 4.0
    assert january["ev_kwh"] == 2.0 and january["pump_kwh"] == 3.0 and january["hot_water_kwh"] == 1.5
    assert january["source"] == "mixed"
    assert out["used_kwh"] == 12.5 and out["parts"]["hot_water_kwh"] == 1.5
    assert out["years"] == [2025, 2026]
    winter = out["winters"][0]["months"][0]
    assert winter["used_kwh"] == 80.0 and winter["source"] == "entered"


def test_inskrivet_tidigare_ar_bar_prognosen_och_noll_ar_ett_tal():
    history = [{"manad": f"2025-{month:02d}", "anvant_kwh": 100} for month in range(1, 13)]
    history += [{"manad": f"2026-{month:02d}", "anvant_kwh": 200} for month in range(1, 7)]
    history.append({"manad": "2026-07", "kopt_kwh": 0, "anvant_kwh": 50, "spabad_kwh": 0})
    out = assemble([], [], 2026, datetime(2026, 7, 15, tzinfo=SWE), history)
    assert out["forecast"] == {"low": 2400.0, "high": 2400.0, "years": 1}
    july = out["months"][6]
    assert july["bought_kwh"] == 0.0 and july["spa_kwh"] == 0.0 and july["source"] == "entered"
    assert out["months"][7]["source"] is None
    assert out["used_kwh"] == 1250.0
