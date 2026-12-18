"""#1041: HA:s inbyggda Nord Pool/Tibber har inga prislistor i attributen - priserna hämtas via tjänsten."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import nordpool

DAY = datetime(2026, 12, 18, tzinfo=nordpool.SWE_TZ)
NP_STATE = {"entity_id": "sensor.nord_pool_se3_aktuellt_pris", "state": "1.23",
            "attributes": {"unit_of_measurement": "SEK/kWh", "friendly_name": "SE3 Aktuellt pris"}}
TIBBER_STATE = {"entity_id": "sensor.electricity_price_hemma", "state": "0.9",
                "attributes": {"unit_of_measurement": "SEK/kWh", "friendly_name": "Electricity price Hemma",
                               "price_level": "NORMAL", "avg_price": 0.8, "max_price": 1.2}}


def _resp(json=None, text=""):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = json
    r.text = text
    r.raise_for_status.return_value = None
    return r


def test_kanns_igen_som_prissensor():
    assert nordpool.recognize_price_entity(NP_STATE) == nordpool.CORE_NORDPOOL
    assert nordpool.recognize_price_entity(TIBBER_STATE) == nordpool.CORE_TIBBER
    # Andra Nord Pool-sensorer (t.ex. lägsta pris) och vanliga sensorer är inga prissensorer.
    assert nordpool.recognize_price_entity({"entity_id": "sensor.nord_pool_se3_lagsta_pris",
                                            "attributes": {"unit_of_measurement": "SEK/kWh"}}) is None
    assert nordpool.recognize_price_entity({"entity_id": "sensor.temp", "attributes": {"unit_of_measurement": "°C"}}) is None


def test_nordpool_tjansten_ger_kronor_per_kwh_for_ratt_omrade():
    service = {"service_response": {
        "SE4": [{"start": "2026-12-17T23:00:00+00:00", "end": "2026-12-17T23:15:00+00:00", "price": 9999.0}],
        "SE3": [{"start": "2026-12-17T23:00:00+00:00", "end": "2026-12-17T23:15:00+00:00", "price": 1234.0}]}}
    calls = []

    def post(url, **kw):
        calls.append((url, kw.get("json")))
        return _resp(text="abc123") if url.endswith("/template") else _resp(json=service)

    with patch("nordpool.requests.post", side_effect=post):
        rows = nordpool.core_service_prices(NP_STATE["entity_id"], nordpool.CORE_NORDPOOL, DAY)
    assert [round(r[2], 3) for r in rows] == [1.234]
    assert calls[1][0].endswith("services/nordpool/get_prices_for_date?return_response")
    assert calls[1][1] == {"config_entry": "abc123", "date": "2026-12-18"}


def test_tibber_tjansten():
    service = {"service_response": {"prices": {"Hemma": [
        {"start_time": "2026-12-18T00:00:00+01:00", "price": 0.5},
        {"start_time": "2026-12-18T01:00:00+01:00", "price": 0.6}]}}}
    with patch("nordpool.requests.post", return_value=_resp(json=service)):
        rows = nordpool.core_service_prices(TIBBER_STATE["entity_id"], nordpool.CORE_TIBBER, DAY,
                                            TIBBER_STATE["attributes"])
    assert [r[2] for r in rows] == [0.5, 0.6]


def test_hamtning_sparar_tjanstens_priser():
    service = {"service_response": {"SE3": [
        {"start": "2026-12-18T00:00:00+01:00", "end": "2026-12-18T00:15:00+01:00", "price": 500.0}]}}

    def post(url, **kw):
        return _resp(text="abc") if url.endswith("/template") else _resp(json=service)

    get = _resp(json=NP_STATE)
    with patch("nordpool._price_entities", return_value=[NP_STATE["entity_id"]]), \
         patch("nordpool.requests.get", return_value=get), \
         patch("nordpool.requests.post", side_effect=post), \
         patch("nordpool.price_final_mode", return_value="true"), \
         patch("nordpool.get_db") as db:
        cur = db.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        assert nordpool.fetch_ha_nordpool_and_save(DAY) is True
    rows = cur.executemany.call_args[0][1]
    assert rows == [("2026-12-18T00:00:00+01:00", "2026-12-18T00:15:00+01:00", 0.5)]
