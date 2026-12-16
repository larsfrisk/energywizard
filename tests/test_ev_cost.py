"""ev_cost.py: laddat idag/veckan/månaden och vad det kostade (FTW 0.162-idé)."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import ev_cost  # noqa: E402


def test_perioder_i_svensk_tid():
    now = datetime(2026, 11, 8, 0, 30, tzinfo=ev_cost.SWE)        # söndag strax efter midnatt
    b = ev_cost.bounds(now)
    assert b["today"].isoformat().startswith("2026-11-08T00:00")
    assert b["week"].isoformat().startswith("2026-11-02T00:00")   # måndag
    assert b["month"].isoformat().startswith("2026-11-01T00:00")


class Conn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *a, **k):
        rows = self.rows

        class R:
            def all(self_inner):
                return rows
        return R()

    def rollback(self):
        pass


def test_luckor_ger_delvis():
    now = datetime(2026, 11, 8, 12, 0, tzinfo=ev_cost.SWE)
    # idag: 12 h förflutet men bara 6 h loggat -> delvis; veckan: helt loggad
    rows = [("today", 6.0, 10.0, 0.0, 25.0), ("week", 6 * 24 + 12, 100.0, 20.0, 200.0), ("month", 7 * 24 + 12, 120.0, 20.0, 240.0)]
    s = ev_cost.summary(Conn(rows), now)
    assert s["today"]["partial"] is True and s["today"]["kr"] == 25
    assert s["week"]["partial"] is False and s["week"]["solar_kwh"] == 20.0


# --- #578: laddbox utan effektgivare, bara sessionsmätare ---

def _pg_engine():
    import os
    import pytest
    from sqlalchemy import create_engine, text
    host = os.environ.get("TEST_DB_HOST", "localhost")
    url = (f"postgresql+psycopg://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}@{host}/"
           f"{os.environ['POSTGRES_DB']}")
    try:
        eng = create_engine(url)
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("ingen testdatabas")
    return eng


def _summary_from_rows(monkeypatch, db, rows, now):
    """Kör den riktiga SQL:en mot en egen sensor_log i ett eget schema. Pris = köpkostnad, för enkla siffror."""
    from sqlalchemy import text
    import nordpool
    monkeypatch.setattr(nordpool, "sql_buy_cost_expr", lambda p, t: p)
    monkeypatch.setattr(nordpool, "sql_sell_income_expr", lambda p, tcol=None: f"({p} * 0.5)")
    eng = _pg_engine()
    with eng.connect() as c:
        c.execute(text("DROP SCHEMA IF EXISTS ev578 CASCADE; CREATE SCHEMA ev578; SET search_path TO ev578;"
                       "CREATE TABLE sensor_log (timestamp TIMESTAMPTZ, net_power NUMERIC, pv_power_w NUMERIC, price NUMERIC,"
                       " ev_power_kw NUMERIC, ev_carport_power_kw NUMERIC, ev_session_kwh NUMERIC)"))
        for r in rows:
            c.execute(text("INSERT INTO sensor_log VALUES (:t, :net, 0, :price, :p, NULL, :ses)"), r)
        out = ev_cost.summary(c, now)
        c.execute(text("SET search_path TO public; DROP SCHEMA ev578 CASCADE"))
        c.commit()
    return out


def test_sessionsmatare_utan_effekt_ger_kwh_och_kronor(monkeypatch, db):
    from datetime import timedelta
    now = datetime(2026, 11, 8, 12, 0, tzinfo=ev_cost.SWE)
    t0 = now.replace(hour=1)
    rows = []
    # 60 minuter, sessionsmätaren går i steg om 1 kWh var 5:e minut (Easee), ingen effektgivare: 12 kWh
    for m in range(61):
        rows.append({"t": t0 + timedelta(minutes=m), "net": 11000, "price": 1.0, "p": None, "ses": float(m // 5)})
    s = _summary_from_rows(monkeypatch, db, rows, now)
    assert s["today"]["kwh"] == 12.0 and s["today"]["kr"] == 12


def test_ny_session_och_effektgivare_gar_fore(monkeypatch, db):
    from datetime import timedelta
    now = datetime(2026, 11, 8, 12, 0, tzinfo=ev_cost.SWE)
    t0 = now.replace(hour=1)
    # sessionsmätaren nollställs (ny session): ingen negativ energi
    rows = [{"t": t0 + timedelta(minutes=m), "net": 0, "price": 1.0, "p": None, "ses": v}
            for m, v in enumerate([20.0, 20.0, 0.0, 0.0])]
    assert _summary_from_rows(monkeypatch, db, rows, now)["today"]["kwh"] == 0.0
    # finns en effektgivare räknas den, inte sessionsmätaren
    rows = [{"t": t0 + timedelta(minutes=m), "net": 6000, "price": 1.0, "p": 6.0, "ses": float(m)} for m in range(61)]
    assert 6.0 <= _summary_from_rows(monkeypatch, db, rows, now)["today"]["kwh"] < 7.0      # inte sessionsmätarens 60 kWh
