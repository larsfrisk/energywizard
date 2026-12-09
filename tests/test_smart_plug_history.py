"""#217 historical smart-plug savings ledger: deltas, aggregation, card.

The ledger books deltas of the process-local avoided-energy counters into a
daily table. It must never lose a delta to a database failure, never book
negative energy, and never invent history from before it first ran.
"""
import os
import shutil
import subprocess
from contextlib import contextmanager
from datetime import date, timezone
from pathlib import Path

import pytest

import smart_plug_history as H

T = 1794528000.  # fixed epoch; day attribution is injected as UTC in tests


def report(at, kwh, money, held=True, reason='price', entity='switch.tv'):
    return {'schema': 1, 'reported_at': at, 'shadow': False, 'devices': [
        {'entity': entity, 'state': 'off' if held else 'on', 'held_off': held,
         'reason': reason if held else None, 'avoided_kwh': kwh,
         'avoided_money': money}]}


def test_first_report_books_cumulative_then_only_deltas():
    ledger = H.Ledger()
    rows, state = ledger.plan(report(T, 0.10, 0.30))
    assert rows == [{'entity': 'switch.tv', 'reason': 'price', 'avoided_kwh': 0.10,
                     'avoided_money': 0.30, 'held_off_minutes': 0.0}]
    ledger.commit(state)
    rows, state = ledger.plan(report(T + 60, 0.11, 0.33))
    (row,) = rows
    assert row['avoided_kwh'] == pytest.approx(0.01)
    assert row['avoided_money'] == pytest.approx(0.03)
    assert row['held_off_minutes'] == pytest.approx(1.0)  # sampled, both reports held off
    ledger.commit(state)
    rows, _ = ledger.plan(report(T + 120, 0.11, 0.33, held=False))
    assert rows == []  # restored, nothing accrued, no held-off sample


def test_reason_attribution_and_other_fallback():
    ledger = H.Ledger()
    _, state = ledger.plan(report(T, 0.10, 0.30, reason='standby'))
    ledger.commit(state)
    # Restored between reports: the last delta still belongs to standby.
    rows, state = ledger.plan(report(T + 60, 0.12, 0.36, held=False))
    assert [(r['reason'], round(r['avoided_kwh'], 4)) for r in rows] == [('standby', 0.02)]
    ledger.commit(state)
    # Accrual with no held-off reason on either side is 'other', never guessed.
    rows, _ = ledger.plan(report(T + 120, 0.13, 0.39, held=False))
    assert [(r['reason'], round(r['avoided_kwh'], 4)) for r in rows] == [('other', 0.01)]


def test_counter_reset_books_new_value_and_negative_price_money():
    ledger = H.Ledger()
    _, state = ledger.plan(report(T, 0.50, 1.50))
    ledger.commit(state)
    rows, state = ledger.plan(report(T + 60, 0.01, -0.02))  # restart semantics
    assert rows[0]['avoided_kwh'] == pytest.approx(0.01)
    assert rows[0]['avoided_money'] == pytest.approx(-0.02)
    ledger.commit(state)
    # Negative price while held off: energy grows, money shrinks. Both book.
    rows, _ = ledger.plan(report(T + 120, 0.02, -0.05))
    assert rows[0]['avoided_kwh'] == pytest.approx(0.01)
    assert rows[0]['avoided_money'] == pytest.approx(-0.03)


def test_held_off_minutes_capped_and_gap_not_sampled():
    ledger = H.Ledger()
    _, state = ledger.plan(report(T, 0.0, 0.0))
    ledger.commit(state)
    rows, state = ledger.plan(report(T + 180, 0.0, 0.0))
    assert rows[0]['held_off_minutes'] == pytest.approx(3.0)
    ledger.commit(state)
    rows, _ = ledger.plan(report(T + 180 + 3600, 0.0, 0.0))  # engine was down
    assert rows == []


def test_malformed_rows_are_dropped():
    ledger = H.Ledger()
    bad = {'reported_at': T, 'devices': [
        {'entity': 'switch.tv; DROP TABLE x', 'held_off': True, 'reason': 'price',
         'avoided_kwh': 1.0, 'avoided_money': 1.0},
        {'entity': 'switch.ok', 'held_off': True, 'reason': 'manual',
         'avoided_kwh': float('nan'), 'avoided_money': 1.0},
        {'entity': 'switch.neg', 'held_off': True, 'reason': 'price',
         'avoided_kwh': -1.0, 'avoided_money': 1.0}]}
    rows, _ = ledger.plan(bad)
    assert rows == []
    assert ledger.plan({'reported_at': 'soon', 'devices': []})[0] == []


class FakeCursor:
    def __init__(self, sink):
        self.sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sink.append(('execute', sql))

    def executemany(self, sql, rows):
        self.sink.append(('executemany', sql, list(rows)))


class FakeConn:
    def __init__(self, sink):
        self.sink = sink

    def cursor(self):
        return FakeCursor(self.sink)


def fake_db(sink, fail=False):
    @contextmanager
    def get_db():
        if fail:
            raise OSError('database down')
        yield FakeConn(sink)
    return get_db


def test_publish_failure_does_not_advance_delta_state():
    ledger = H.Ledger()
    sink = []
    assert H.publish(report(T, 0.10, 0.30), get_db=fake_db(sink, fail=True),
                     ledger=ledger, tz=timezone.utc) is False
    assert ledger.previous == {} and sink == []
    # Next report books the full amount, including the missed delta.
    assert H.publish(report(T + 60, 0.12, 0.36), get_db=fake_db(sink),
                     ledger=ledger, tz=timezone.utc) is True
    upserts = [entry for entry in sink if entry[0] == 'executemany']
    assert len(upserts) == 1
    (day, entity, reason, kwh, money, minutes), = upserts[0][2]
    assert entity == 'switch.tv' and reason == 'price'
    assert kwh == pytest.approx(0.12) and money == pytest.approx(0.36)
    assert day == H._day_of(T + 60, timezone.utc)
    assert ledger.previous['switch.tv']['kwh'] == 0.12
    # Nothing new to book: no database write, state still advances.
    sink.clear()
    assert H.publish(report(T + 120, 0.12, 0.36, held=False), get_db=fake_db(sink),
                     ledger=ledger, tz=timezone.utc) is True
    assert sink == []


def test_aggregate_periods_devices_reasons_and_series():
    today = date(2026, 12, 8)  # a Tuesday; ISO week starts Mon 2026-12-07
    daily = [(date(2026, 11, 30), 1.0, 3.0, 60),   # previous month
             (date(2026, 12, 1), 2.0, 6.0, 120),   # this month, previous week
             (date(2026, 12, 7), 0.5, 1.5, 30),    # this week
             (today, 0.25, 0.75, 15),
             (date(2026, 12, 9), 9.0, 9.0, 9)]     # future row never counts
    devices = [('switch.tv', 3.0, 9.0, 180), ('switch.amp', 0.75, 2.25, 45),
               ('switch.bad; DROP', 5.0, 5.0, 5), ('switch.nan', float('nan'), 1, 1)]
    reasons = [('price', 2.5, 7.5, 150), ('standby', 1.25, 3.75, 75),
               ('manual', 5.0, 5.0, 5)]
    out = H.aggregate(daily, devices, reasons, today,
                      first_day=date(2026, 11, 30), last_day=today)
    assert out['available'] is True
    assert out['today'] == {'avoided_kwh': 0.25, 'avoided_money': 0.75,
                            'held_off_minutes': 15.0}
    assert out['week']['avoided_kwh'] == pytest.approx(0.75)
    assert out['month']['avoided_kwh'] == pytest.approx(2.75)
    assert out['total']['avoided_kwh'] == pytest.approx(3.75)  # bad rows dropped
    assert [d['entity'] for d in out['devices']] == ['switch.tv', 'switch.amp']
    assert [r['reason'] for r in out['reasons']] == ['price', 'standby']
    assert len(out['days']) == 14 and out['days'][-1]['day'] == '2026-12-08'
    assert out['days'][-1]['avoided_kwh'] == pytest.approx(0.25)
    assert out['days'][0]['avoided_kwh'] == 0.0  # zero-filled
    assert out['first_day'] == '2026-11-30' and out['last_day'] == '2026-12-08'


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeConnection:
    def __init__(self, fail=False):
        self.fail = fail
        self.rolled_back = False

    def execute(self, query, params=None):
        if self.fail:
            raise RuntimeError('relation "smart_plug_savings_daily" does not exist')
        sql = str(query)
        if 'GROUP BY day' in sql:
            return FakeResult([(date(2026, 12, 8), 0.25, 0.75, 15)])
        if 'GROUP BY entity' in sql:
            return FakeResult([('switch.tv', 0.25, 0.75, 15)])
        if 'GROUP BY reason' in sql:
            return FakeResult([('price', 0.25, 0.75, 15)])
        return FakeResult([(date(2026, 12, 8), date(2026, 12, 8))])

    def rollback(self):
        self.rolled_back = True


def test_read_aggregates_and_missing_table_is_empty_not_error():
    out = H.read(FakeConnection(), today=date(2026, 12, 8))
    assert out['available'] is True and out['total']['avoided_kwh'] == 0.25
    conn = FakeConnection(fail=True)
    out = H.read(conn, today=date(2026, 12, 8))
    assert out == H.empty() and conn.rolled_back


def test_ledger_round_trip_in_postgres(db):
    """Real SQL: publish books deltas, read aggregates them back."""
    from sqlalchemy import create_engine
    db.execute('DROP TABLE IF EXISTS smart_plug_savings_daily')
    ledger = H.Ledger()

    @contextmanager
    def get_db():
        yield db

    try:
        assert H.publish(report(T, 0.10, 0.30), get_db=get_db, ledger=ledger,
                         tz=timezone.utc)
        assert H.publish(report(T + 60, 0.12, 0.36), get_db=get_db, ledger=ledger,
                         tz=timezone.utc)
        row = db.execute('SELECT entity, reason, avoided_kwh, avoided_money, '
                         'held_off_minutes FROM smart_plug_savings_daily').fetchone()
        assert row[0] == 'switch.tv' and row[1] == 'price'
        assert row[2] == pytest.approx(0.12) and row[3] == pytest.approx(0.36)
        assert row[4] == pytest.approx(1.0)
        url = (f"postgresql+psycopg://{os.environ['POSTGRES_USER']}:"
               f"{os.environ['POSTGRES_PASSWORD']}@"
               f"{os.environ.get('TEST_DB_HOST', 'localhost')}/"
               f"{os.environ['POSTGRES_DB']}")
        engine = create_engine(url)
        try:
            with engine.connect() as connection:
                out = H.read(connection, today=H._day_of(T + 60, timezone.utc))
        finally:
            engine.dispose()
        assert out['available'] is True
        assert out['today']['avoided_kwh'] == pytest.approx(0.12)
        assert out['total']['avoided_money'] == pytest.approx(0.36)
        assert out['devices'][0]['entity'] == 'switch.tv'
    finally:
        db.execute('DROP TABLE IF EXISTS smart_plug_savings_daily')


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js required')
def test_history_card_in_english_and_czech():
    script = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const start = source.indexOf('function smartPlugStatusHtml(');
assert(start >= 0);
const context = {Date, Number, Object, window: {}, moneyUnit: () => 'kr',
  document: {getElementById: () => null},
  setTimeout: () => 1, clearTimeout: () => {},
  esc: value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')};
Date.now = () => 1794823200000;
vm.createContext(context);
vm.runInContext(source.slice(start, source.indexOf('async function mountMqtt()', start)), context);
const status = {fresh: true, shadow: false, reported_at: Date.now()/1000,
  totals: {devices: 1, held_off: 1, paused: 0, avoided_kwh: 0.12, avoided_money: 0.36},
  devices: [{entity: 'switch.tv', state: 'off', held_off: true, reason: 'price',
    presence_cut: false, standby_off: false, has_power: true, standby_since: null,
    last_w: 40, avoided_kwh: 0.12, avoided_money: 0.36, off_above: 2, restore_below: 1}]};
const period = {avoided_kwh: 0.25, avoided_money: 0.75, held_off_minutes: 15};
const history = {available: true, first_day: '2026-12-01', last_day: '2026-12-08',
  today: period, week: period, month: period, total: period,
  devices: [{entity: 'switch.tv', ...period, held_off_minutes: 90}],
  reasons: [{reason: 'price', ...period}],
  days: [{day: '2026-12-08', ...period}, {day: '2026-12-07', avoided_kwh: 0, avoided_money: 0, held_off_minutes: 0}]};
for (const lang of ['en','cs']) {
  const dict = JSON.parse(fs.readFileSync('smartbox/i18n/'+lang+'.json', 'utf8'));
  context.I18N = {lang, tr: text => { assert(Object.hasOwn(dict, text), text); return dict[text]; }};
  context.window.I18N = context.I18N;
  const html = context.smartPlugStatusHtml(status, history);
  assert(html.includes(dict['Sparhistorik (uppskattning)']), html);
  assert(html.includes(dict['Denna vecka']) && html.includes(dict['Denna månad']), html);
  assert(html.includes('2026-12-01') && html.includes('2026-12-08'), html);
  assert(!html.includes('2026-12-07'), html);  // zero days are not listed
  // History survives a stale status report; empty history explains itself.
  const stale = context.smartPlugStatusHtml({...status, reported_at: status.reported_at - 181}, history);
  assert(stale.includes(dict['Okänd eller inaktuell status'])
    && stale.includes(dict['Sparhistorik (uppskattning)']), stale);
  const empty = context.smartPlugStatusHtml(status, null);
  assert(empty.includes(dict['Ingen sparhistorik sparad än. Den börjar samlas automatiskt när motorn rapporterar besparing.']), empty);
}
'''
    result = subprocess.run(['node', '-e', script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
