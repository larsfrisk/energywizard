from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

import ew_settings
import nordpool


def test_price_readers_recover_when_an_existing_table_lacks_interval_ends(db, monkeypatch):
    schema = f"prices_{uuid4().hex}"
    db.execute(f"CREATE SCHEMA {schema}")
    db.execute(f"SET search_path TO {schema}")

    @contextmanager
    def connection():
        yield db

    now = datetime(2026, 12, 2, 12, 5, tzinfo=timezone.utc)
    start = now.replace(minute=0)
    end = now.replace(minute=15)
    earlier = start.replace(hour=10)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(nordpool, "get_db", connection)
    monkeypatch.setattr(nordpool, "datetime", FrozenDateTime)
    monkeypatch.setattr(nordpool, "price_timezone", lambda: timezone.utc)
    monkeypatch.setattr(nordpool, "price_source", lambda: "elprisetjustnu")
    monkeypatch.setattr(nordpool, "cost_settings", lambda: {
        "country": "SE", "area": "SE3", "buy_mode": "spot", "symbol": "kr",
    })
    monkeypatch.setattr(ew_settings, "get", lambda key: "elprisetjustnu:SE:SE3")

    class PriceResponse:
        status_code = 200

        def json(self):
            return [{"time_start": start.isoformat(), "time_end": end.isoformat(), "SEK_per_kWh": 1.25}]

    monkeypatch.setattr(nordpool.requests, "get", lambda *args, **kwargs: PriceResponse())
    try:
        db.execute("CREATE TABLE elpriser (time_start TIMESTAMPTZ PRIMARY KEY, sek_per_kwh NUMERIC)")
        db.execute("INSERT INTO elpriser VALUES (%s, 9.5), (%s, 1.0)", (start, earlier))

        nordpool.init_db()
        assert nordpool.get_price_at(now) is None
        assert nordpool.get_price_info()[0] == 1.25
        assert nordpool.get_price_at(now) == 1.25
        assert nordpool.get_price_at(end) is None
        assert db.execute("SELECT time_end FROM elpriser WHERE time_start = %s", (earlier,)).fetchone() == (None,)
        assert nordpool.get_price_at(earlier) is None
    finally:
        db.execute("SET search_path TO public")
        db.execute(f"DROP SCHEMA {schema} CASCADE")
