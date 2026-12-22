"""#1020: historik dag 1 ur Home Assistants timstatistik.

Sensorn tas ur energipanelen, enheten ur statistikens metadata, nollställning
och pågående dygn räknas inte, och resultatet är märkt som importerat.
"""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import history_import

TZ = ZoneInfo("Europe/Stockholm")
TODAY = date(2026, 12, 18)
ROOT = Path(__file__).resolve().parents[1]


def _hours(days, kwh_per_hour, start_day=TODAY - timedelta(days=5)):
    rows = []
    for d in range(days):
        for h in range(24):
            local = datetime(start_day.year, start_day.month, start_day.day, h, tzinfo=TZ) + timedelta(days=d)
            ms = int(local.astimezone(timezone.utc).timestamp() * 1000)
            rows.append({"start": ms, "change": kwh_per_hour(h)})
    return rows


def test_id_ur_energipanelen_bade_gammalt_och_nytt_format():
    prefs = {"energy_sources": [
        {"type": "grid", "flow_from": [{"stat_energy_from": "sensor.dag"}, {"stat_energy_from": "sensor.natt"}]},
        {"type": "grid", "stat_energy_from": "sensor.ny"},
        {"type": "solar", "stat_energy_from": "sensor.sol"},
    ]}
    assert history_import.grid_import_ids(prefs) == ["sensor.dag", "sensor.natt", "sensor.ny"]
    assert history_import.grid_import_ids(None) == []


def test_dygn_och_timprofil():
    rows = _hours(6, lambda h: 3.0 if 17 <= h <= 20 else 1.0)
    out = history_import.summarize({"sensor.m": rows}, {"sensor.m": "kWh"}, TZ, TODAY)
    assert out["ok"] and out["imported"] and out["source"] == "home_assistant_statistics"
    assert out["days"] == 5  # dagens dygn räknas inte
    assert out["avg_kwh_day"] == 32.0
    assert out["peak_hours"] == [17, 18, 19, 20]
    assert out["peak_share_pct"] == round(100 * 12 / 32)


def test_wh_och_nollstallning_och_tariffer_summeras():
    a = _hours(4, lambda h: 500.0)
    a[3]["change"] = -9999  # nollställning
    b = _hours(4, lambda h: 0.5)
    out = history_import.summarize({"sensor.a": a, "sensor.b": b}, {"sensor.a": "Wh", "sensor.b": "kWh"}, TZ, TODAY)
    assert out["ok"]
    assert out["daily"][0]["kwh"] == round(23 * 0.5 + 24 * 0.5, 2)
    assert out["daily"][1]["kwh"] == 24.0


def test_for_lite_och_okand_enhet_ger_ingen_siffra():
    rows = _hours(2, lambda h: 1.0)
    assert history_import.summarize({"s": rows}, {"s": "kWh"}, TZ, TODAY) == {"ok": False, "why": "too_little", "days": 2}
    assert history_import.summarize({"s": _hours(6, lambda h: 1.0)}, {"s": "W"}, TZ, TODAY)["ok"] is False
    gappy = [r for i, r in enumerate(_hours(6, lambda h: 1.0)) if i % 24 >= 6]  # 18 h per dygn
    assert history_import.summarize({"s": gappy}, {"s": "kWh"}, TZ, TODAY)["ok"] is False


class _WS:
    def __init__(self, rows):
        self.sent, self.rows = [], rows
        self.queue = [{"type": "auth_required"}, {"type": "auth_ok"}]

    def recv(self):
        return json.dumps(self.queue.pop(0))

    def send(self, raw):
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("type") == "recorder/list_statistic_ids":
            self.queue.append({"id": 1, "type": "result", "success": True, "result": [
                {"statistic_id": "sensor.m", "unit_of_measurement": "kWh", "has_sum": True, "source": "recorder"}]})
        elif msg.get("type") == "recorder/statistics_during_period":
            self.queue.append({"id": 2, "type": "result", "success": True, "result": {"sensor.m": self.rows}})

    def close(self):
        pass


def test_fetch_laser_timstatistik_och_token_stannar_i_auth():
    ws = _WS(_hours(6, lambda h: 1.0))
    out = history_import.fetch(url="ws://ha/api/websocket", token="hemlig", connect=lambda u: ws, tz=TZ, today=TODAY,
                               prefs_reader=lambda: {"energy_sources": [{"type": "grid", "flow_from": [{"stat_energy_from": "sensor.m"}]}]})
    assert out["ok"] and out["statistic_ids"] == ["sensor.m"]
    period = [m for m in ws.sent if m.get("type") == "recorder/statistics_during_period"][0]
    assert period["period"] == "hour" and period["types"] == ["change"]
    assert sum("hemlig" in json.dumps(m) for m in ws.sent) == 1


def test_utan_energipanel_ingen_gissning():
    out = history_import.fetch(url="ws://x", token="t", connect=lambda u: None, tz=TZ, today=TODAY, prefs_reader=lambda: {})
    assert out == {"ok": False, "why": "no_grid_in_energy_panel"}


def test_kortet_ar_markt_som_importerat_och_flyttas_i_wd2():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="historyslot"' in js and "api/history-import" in js
    assert "Importerad historik ur Home Assistant" in js
    ordning = (ROOT / "webdashboard/static/wd2/ordning.js").read_text(encoding="utf-8")
    assert "#historyslot" in ordning
