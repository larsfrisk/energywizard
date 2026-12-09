"""Historical smart-plug savings ledger (#217), read-only toward the plugs.

The policy's avoided-energy estimate is a process-local cumulative counter per
plug (smart_plugs.py) and the status snapshot (smart_plug_status.py) is
overwritten every minute, so until now nothing survived an engine restart and
no day/week/month view was possible. This module books the *delta* between
successive published snapshots into ``smart_plug_savings_daily``, one row per
local day, plug and reason (price/standby/presence, or ``other`` when the
accrual cannot be attributed). The web card aggregates those rows; nothing
here reads or writes a plug, and a ledger failure can never change control or
block the status publication.

Attribution is an estimate like the counter itself: a delta is booked on the
local day of the report that first shows it, under the reason the plug was
held off for in the previous report (else the current one). Held-off minutes
are sampled from the reports, capped at three minutes per report like the
accrual gap cap. History starts when this code first runs; savings from
before that were never stored and are not reconstructed.
"""
import math
import re
from datetime import date, datetime, timedelta, timezone

REASONS = ('price', 'standby', 'presence', 'other')
MAX_SAMPLE_MINUTES = 3.0  # mirrors smart_plugs.AVOID_GAP_S
_ENTITY = re.compile(r'switch\.[a-z0-9_]+')

_SCHEMA = """CREATE TABLE IF NOT EXISTS smart_plug_savings_daily (
    day DATE NOT NULL, entity TEXT NOT NULL, reason TEXT NOT NULL,
    avoided_kwh DOUBLE PRECISION NOT NULL DEFAULT 0,
    avoided_money DOUBLE PRECISION NOT NULL DEFAULT 0,
    held_off_minutes DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (day, entity, reason))"""

_UPSERT = """INSERT INTO smart_plug_savings_daily
    (day, entity, reason, avoided_kwh, avoided_money, held_off_minutes)
    VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (day, entity, reason) DO UPDATE SET
        avoided_kwh = smart_plug_savings_daily.avoided_kwh + EXCLUDED.avoided_kwh,
        avoided_money = smart_plug_savings_daily.avoided_money + EXCLUDED.avoided_money,
        held_off_minutes = smart_plug_savings_daily.held_off_minutes + EXCLUDED.held_off_minutes,
        updated_at = now()"""


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class Ledger:
    """Delta state between published snapshots; advanced only after a write."""

    def __init__(self):
        self.previous = {}  # entity -> {kwh, money, held_off, reason, at}

    def plan(self, report):
        """(rows, next_state) for one validated status report.

        The first report seen for a plug books its whole cumulative counter:
        the counter starts at zero when the engine starts, and this ledger
        lives in the same process, so that amount accrued since engine start
        and has not been booked yet. A counter that goes backwards (restart
        semantics leaking into one process) books the new value, never a
        negative amount of energy; money may still move either way with
        negative prices.
        """
        at = report.get('reported_at')
        if not _finite(at):
            return [], self.previous
        merged = {}
        next_state = dict(self.previous)
        for row in report.get('devices') or []:
            entity = row.get('entity')
            if not isinstance(entity, str) or not _ENTITY.fullmatch(entity):
                continue
            kwh, money = row.get('avoided_kwh'), row.get('avoided_money')
            if not _finite(kwh) or not _finite(money) or kwh < 0:
                continue
            held = row.get('held_off') is True
            reason = row.get('reason') if held and row.get('reason') in REASONS[:3] else None
            prev = self.previous.get(entity)
            if prev is None or kwh < prev['kwh']:
                delta_kwh, delta_money = kwh, money
            else:
                delta_kwh, delta_money = kwh - prev['kwh'], money - prev['money']
            minutes = 0.0
            if held and prev is not None and prev['held_off']:
                elapsed = at - prev['at']
                if 0 < elapsed <= MAX_SAMPLE_MINUTES * 60:
                    minutes = elapsed / 60.0
            booked_reason = (prev['reason'] if prev and prev['held_off'] and prev['reason']
                             else reason) or 'other'
            if delta_kwh > 0 or delta_money != 0:
                slot = merged.setdefault((entity, booked_reason), [0.0, 0.0, 0.0])
                slot[0] += delta_kwh
                slot[1] += delta_money
            if minutes > 0:
                slot = merged.setdefault((entity, reason or 'other'), [0.0, 0.0, 0.0])
                slot[2] += minutes
            next_state[entity] = {'kwh': kwh, 'money': money, 'held_off': held,
                                  'reason': reason, 'at': at}
        rows = [{'entity': entity, 'reason': reason, 'avoided_kwh': values[0],
                 'avoided_money': values[1], 'held_off_minutes': values[2]}
                for (entity, reason), values in sorted(merged.items())]
        return rows, next_state

    def commit(self, next_state):
        self.previous = next_state


_LEDGER = Ledger()


def _day_of(reported_at, tz=None):
    if tz is None:
        try:
            from local_sql import installation_timezone
            tz = installation_timezone()
        except Exception:
            tz = timezone.utc
    return datetime.fromtimestamp(reported_at, tz).date()


def publish(report, get_db=None, ledger=None, tz=None):
    """Book one report's deltas. Returns True when booked (or nothing to book).

    Runs in its own transaction after the status snapshot is stored, so a
    ledger failure loses at most the booking attempt: the delta state is not
    advanced and the next report books the full amount. Never raises.
    """
    ledger = _LEDGER if ledger is None else ledger
    try:
        rows, next_state = ledger.plan(report)
        if rows:
            if get_db is None:
                import logger
                get_db = logger.get_db
            day = _day_of(report['reported_at'], tz)
            with get_db() as conn, conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '2s'")
                cur.execute(_SCHEMA)
                cur.executemany(_UPSERT, [(day, r['entity'], r['reason'], r['avoided_kwh'],
                                           r['avoided_money'], r['held_off_minutes'])
                                          for r in rows])
        ledger.commit(next_state)
        return True
    except Exception:
        return False


def _clean(value, low=-1e12):
    return float(value) if _finite(value) and low <= value <= 1e12 else None


def _totals(rows):
    return {'avoided_kwh': round(sum(r['avoided_kwh'] for r in rows), 4),
            'avoided_money': round(sum(r['avoided_money'] for r in rows), 4),
            'held_off_minutes': round(sum(r['held_off_minutes'] for r in rows), 1)}


def aggregate(daily, devices, reasons, today, first_day=None, last_day=None):
    """Pure aggregation for the card: today / ISO week / month / all time.

    ``daily`` rows (day, kwh, money, minutes) cover at least the current
    month; ``devices``/``reasons`` rows are all-time groupings. Malformed
    rows are dropped, never guessed at.
    """
    days = []
    for row in daily or []:
        day, kwh, money, minutes = row
        if isinstance(day, datetime):
            day = day.date()
        kwh, money, minutes = _clean(kwh, 0), _clean(money), _clean(minutes, 0)
        if isinstance(day, date) and None not in (kwh, money, minutes):
            days.append({'day': day, 'avoided_kwh': kwh, 'avoided_money': money,
                         'held_off_minutes': minutes})
    days.sort(key=lambda r: r['day'])
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    def since(start):
        return _totals([r for r in days if start <= r['day'] <= today])

    device_rows = []
    for entity, kwh, money, minutes in devices or []:
        kwh, money, minutes = _clean(kwh, 0), _clean(money), _clean(minutes, 0)
        if (isinstance(entity, str) and _ENTITY.fullmatch(entity)
                and None not in (kwh, money, minutes)):
            device_rows.append({'entity': entity, 'avoided_kwh': kwh,
                                'avoided_money': money, 'held_off_minutes': minutes})
    device_rows.sort(key=lambda r: (-r['avoided_kwh'], r['entity']))
    reason_rows = []
    for reason, kwh, money, minutes in reasons or []:
        kwh, money, minutes = _clean(kwh, 0), _clean(money), _clean(minutes, 0)
        if reason in REASONS and None not in (kwh, money, minutes):
            reason_rows.append({'reason': reason, 'avoided_kwh': kwh,
                                'avoided_money': money, 'held_off_minutes': minutes})
    reason_rows.sort(key=lambda r: (-r['avoided_kwh'], r['reason']))
    by_day = {r['day']: r for r in days}
    series = []
    for back in range(13, -1, -1):
        day = today - timedelta(days=back)
        row = by_day.get(day)
        series.append({'day': day.isoformat(),
                       'avoided_kwh': round(row['avoided_kwh'], 4) if row else 0.0,
                       'avoided_money': round(row['avoided_money'], 4) if row else 0.0,
                       'held_off_minutes': round(row['held_off_minutes'], 1) if row else 0.0})
    return {'available': True,
            'today': since(today), 'week': since(week_start), 'month': since(month_start),
            'total': _totals(device_rows),
            'devices': [{**r, 'avoided_kwh': round(r['avoided_kwh'], 4),
                         'avoided_money': round(r['avoided_money'], 4),
                         'held_off_minutes': round(r['held_off_minutes'], 1)}
                        for r in device_rows],
            'reasons': [{**r, 'avoided_kwh': round(r['avoided_kwh'], 4),
                         'avoided_money': round(r['avoided_money'], 4),
                         'held_off_minutes': round(r['held_off_minutes'], 1)}
                        for r in reason_rows],
            'days': series,
            'first_day': first_day.isoformat() if isinstance(first_day, date) else None,
            'last_day': last_day.isoformat() if isinstance(last_day, date) else None}


def empty():
    zero = {'avoided_kwh': 0.0, 'avoided_money': 0.0, 'held_off_minutes': 0.0}
    return {'available': False, 'today': dict(zero), 'week': dict(zero),
            'month': dict(zero), 'total': dict(zero), 'devices': [], 'reasons': [],
            'days': [], 'first_day': None, 'last_day': None}


def read(connection, today=None):
    """Aggregated history via a SQLAlchemy connection (web), or empty()."""
    from sqlalchemy import text
    if today is None:
        today = _day_of(datetime.now(timezone.utc).timestamp())
    try:
        daily = connection.execute(text(
            'SELECT day, sum(avoided_kwh), sum(avoided_money), sum(held_off_minutes) '
            'FROM smart_plug_savings_daily WHERE day >= :start GROUP BY day ORDER BY day'),
            {'start': today - timedelta(days=62)}).all()
        devices = connection.execute(text(
            'SELECT entity, sum(avoided_kwh), sum(avoided_money), sum(held_off_minutes) '
            'FROM smart_plug_savings_daily GROUP BY entity')).all()
        reasons = connection.execute(text(
            'SELECT reason, sum(avoided_kwh), sum(avoided_money), sum(held_off_minutes) '
            'FROM smart_plug_savings_daily GROUP BY reason')).all()
        bounds = connection.execute(text(
            'SELECT min(day), max(day) FROM smart_plug_savings_daily')).first()
    except Exception:
        try:
            connection.rollback()
        except Exception:
            pass
        return empty()
    return aggregate([tuple(r) for r in daily], [tuple(r) for r in devices],
                     [tuple(r) for r in reasons], today,
                     bounds[0] if bounds else None, bounds[1] if bounds else None)
