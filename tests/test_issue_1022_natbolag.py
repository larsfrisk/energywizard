"""#1022: nätbolag bekräftas, inte öre/kWh.

Databasen har bara bolag med läst prislista hos bolaget självt (källa +
gäller-från-datum på varje period). Bekräftelsen skriver elområde, moms och
avgifter vid köp (överföring + energiskatt); påslag och nätnytta rörs inte.
Avgiftsändring efter bekräftelse föreslås i stället för att gamla värden
lever vidare. Saknas bolaget sägs det rakt ut och manuell väg finns kvar.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import grid_operators as go


def test_minst_tre_bolag_alla_med_kalla_och_datum():
    assert len(go.OPERATORS) >= 3
    for op in go.OPERATORS:
        assert op["area"] in ("SE1", "SE2", "SE3", "SE4")
        for period in op["periods"]:
            assert period["source_url"].startswith("https://")
            assert len(period["from"]) == 10
            assert period["transfer_ore"] > 0
            assert set(period["fixed_kr_year"]) == set(go.FUSES)
    for tax in go.ENERGY_TAX:
        assert tax["source_url"].startswith("https://www.skatteverket.se/")


def test_forslag_ur_postnummer_och_ort():
    assert go.suggest(postal="443 30") == "lerum-energi"
    assert go.suggest(ort="Lerum") == "lerum-energi"
    assert go.suggest(postal="771 31") == "vasterbergslagens-elnat"
    assert go.suggest(ort="Östersund") == "jamtkraft-elnat"
    assert go.suggest(postal="111 45") == "ellevio"
    # Okänd ort/postnummer: inget förslag, aldrig en gissning.
    assert go.suggest(postal="999 99", ort="Okändort") is None
    assert go.suggest() is None


def test_forslag_avgifter_med_skatt_och_kalla():
    p = go.proposal("ellevio", 20, "2026-12-21")
    assert p["area"] == "SE3" and p["transfer_ore"] == 26.0
    assert p["tax_ore"] == 45.0                      # 36,0 exkl. moms 2026
    assert p["buy_extra_ore"] == 71.0
    assert p["fixed_kr_year"] == 7080                # 590 kr/mån i prislistan
    assert p["effect_kr_kw_month"] is None
    assert p["valid_from"] == "2026-06-01" and "ellevio.se" in p["source_url"]


def test_effektavgift_och_norrskatt():
    p = go.proposal("lerum-energi", 25, "2026-12-21")
    assert p["effect_kr_kw_month"] == 47.50 and p["transfer_ore"] == 6.75
    assert p["buy_extra_ore"] == 51.75
    n = go.proposal("jamtkraft-elnat", 16, "2026-12-21")
    assert n["area"] == "SE2" and n["tax_ore"] == 33.0   # 26,4 exkl. moms med avdrag
    assert n["buy_extra_ore"] == 40.5


def test_datumstyrd_period_och_nasta_andring():
    p = go.proposal("vasterbergslagens-elnat", 20, "2026-12-21")
    assert p["valid_from"] == "2026-01-01" and p["transfer_ore"] == 43.0
    assert p["next_change"]["from"] == "2027-01-01"
    assert p["next_change"]["buy_extra_ore"] == 46.5 + 45.25   # ny energiskatt 2027
    p27 = go.proposal("vasterbergslagens-elnat", 20, "2027-01-15")
    assert p27["valid_from"] == "2027-01-01" and p27["buy_extra_ore"] == 91.75
    assert p27["next_change"] is None


def test_bekraftelse_skriver_bara_det_den_ska():
    upd = go.confirm_settings("ellevio", 20, "2026-12-21")
    assert upd["price_country"] == "SE" and upd["price_area"] == "SE3"
    assert upd["price_vat_pct"] == 25.0 and upd["price_buy_extra"] == 0.71
    assert upd["grid_operator"]["operator_id"] == "ellevio"
    # Nätnytta, tidstariff och effektvakt rörs aldrig av bekräftelsen.
    for key in ("price_sell_extra", "price_tou_extra", "capacity_tariff"):
        assert key not in upd
    assert go.confirm_settings("okant-bolag", 20) is None
    assert go.confirm_settings("ellevio", 13) is None


def test_avgiftsandring_foreslas_efter_bekraftelse():
    confirmed = go.confirm_settings("vasterbergslagens-elnat", 20, "2026-12-21")["grid_operator"]
    assert go.update_available(confirmed, "2026-12-21") is None
    upd = go.update_available(confirmed, "2027-01-15")
    assert upd is not None and upd["valid_from"] == "2027-01-01"
    # Ny energiskatt utan ny prisperiod är också en ändring värd att föreslå.
    confirmed_ellevio = go.confirm_settings("ellevio", 20, "2026-12-21")["grid_operator"]
    upd2 = go.update_available(confirmed_ellevio, "2027-01-15")
    assert upd2 is not None and upd2["buy_extra_ore"] == 26.0 + 45.25
    assert go.update_available(None) is None


def test_wd_kort_och_endpoints_finns():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    assert '@app.get("/api/grid-operators")' in app
    assert '@app.post("/api/grid-operators/confirm")' in app
    assert '"Bara ägaren kan ändra elpris och avgifter"' in app
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    for text in ("Nätbolag och nätavgift", "Bekräfta nätbolag och avgifter",
                 "Ditt nätbolag finns inte i databasen ännu",
                 "Avgiften har ändrats sedan du bekräftade",
                 "api/grid-operators/confirm"):
        assert text in js
