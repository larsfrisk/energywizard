"""Read-only smart-plug status and savings estimate for the owner UI (#217).

The price/standby/presence policy (smart_plugs.py) keeps its state in the
engine process. This module publishes a bounded, sanitized snapshot of that
state through the shared ``overrides`` table, the same way hot_water_status
does, so the web dashboard can show it. Nothing here reads or writes a plug:
publication failure can never change control, and a missing or stale report
decodes as unknown, never as healthy.

Avoided energy/money are the policy's own estimate (last watts read while the
plug was on, accrued while EnergyWizard itself holds the plug off). They are
process-local and reset on engine restart, like the log lines they mirror.
"""
import json
import math
import re
import threading
import time
from queue import Empty, Full, Queue

DEVICE = 'smart_plug_status'
SCHEMA = 1
MAX_AGE_S = 180  # the engine ticks once a minute; three missed ticks is stale
MAX_DEVICES = 32
STATES = {'on', 'off', 'paused', 'unseen'}
REASONS = {'price', 'standby', 'presence'}
_ENTITY = re.compile(r'switch\.[a-z0-9_]+')


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _number(value, low, high):
    return value if _finite(value) and low <= value <= high else None


def _unknown():
    return {'state': 'unknown', 'fresh': False, 'shadow': False, 'devices': [],
            'totals': {'devices': 0, 'held_off': 0, 'paused': 0,
                       'avoided_kwh': 0.0, 'avoided_money': 0.0}}


def snapshot(controller, cut=(), now=None, shadow=False):
    """Sanitized report from the live controller, or None when nothing is enrolled."""
    now = time.time() if now is None else now
    devices = getattr(controller, 'devices', None) or []
    if not devices or not _finite(now):
        return None
    cutting = set(cut or ())
    rows = []
    for device in devices[:MAX_DEVICES]:
        entity = device.get('entity')
        if not isinstance(entity, str) or not _ENTITY.fullmatch(entity):
            continue
        state = controller.state.get(entity) or {}
        identity = state.get('identity')
        if state.get('paused'):
            shown = 'paused'
        elif isinstance(identity, tuple) and identity and identity[0] in ('on', 'off'):
            shown = identity[0]
        else:
            shown = 'unseen'
        held_off = shown == 'off' and state.get('owned') is True
        reason = state.get('reason') if held_off and state.get('reason') in REASONS else None
        slot = controller.avoided.get(entity) or {}
        standby = controller.standby.get(entity) or {}
        rows.append({
            'entity': entity,
            'state': shown,
            'held_off': held_off,
            'reason': reason,
            'since': _number(state.get('since'), 0, now + 5),
            'presence_cut': entity in cutting,
            'standby_off': device.get('standby_off') is True,
            'has_power': bool(device.get('power')),
            'standby_since': _number(standby.get('since'), 0, now + 5) if shown == 'on' else None,
            'last_w': _number(slot.get('last_w'), 0, 100000),
            'avoided_kwh': _number(slot.get('kwh'), 0, 1e9) or 0.0,
            'avoided_money': _number(slot.get('money'), -1e9, 1e9) or 0.0,
            'off_above': _number(device.get('high'), -1e6, 1e6),
            'restore_below': _number(device.get('low'), -1e6, 1e6),
        })
    if not rows:
        return None
    report = {'schema': SCHEMA, 'reported_at': now, 'shadow': shadow is True, 'devices': rows}
    # Validate and strip everything else before storing, including raw reasons.
    safe = decode(json.dumps(report, allow_nan=False), now)
    if not safe['fresh']:
        return None
    safe.pop('fresh')
    safe.pop('totals')  # recomputed by the reader from the device rows
    return safe


def decode(raw, now=None):
    """Allowlist bounded device rows; reject missing/stale/future reports."""
    now = time.time() if now is None else now
    try:
        if not isinstance(raw, str) or len(raw) > 16384 or not _finite(now):
            return _unknown()
        report = json.loads(raw)
        stamp = report['reported_at']
        rows = report['devices']
        if (type(report.get('schema')) is not int or report['schema'] != SCHEMA
                or type(report.get('shadow')) is not bool
                or not _finite(stamp) or not 0 <= now - stamp <= MAX_AGE_S
                or not isinstance(rows, list) or not 1 <= len(rows) <= MAX_DEVICES):
            return _unknown()
        devices = []
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                return _unknown()
            entity = row.get('entity')
            if (not isinstance(entity, str) or not _ENTITY.fullmatch(entity) or entity in seen
                    or row.get('state') not in STATES
                    or type(row.get('held_off')) is not bool
                    or type(row.get('presence_cut')) is not bool
                    or type(row.get('standby_off')) is not bool
                    or type(row.get('has_power')) is not bool
                    or row.get('reason') not in REASONS | {None}
                    or (row['held_off'] and row['state'] != 'off')
                    or (row['reason'] is not None and not row['held_off'])):
                return _unknown()
            seen.add(entity)
            cleaned = {'entity': entity, 'state': row['state'], 'held_off': row['held_off'],
                       'reason': row['reason'], 'presence_cut': row['presence_cut'],
                       'standby_off': row['standby_off'], 'has_power': row['has_power']}
            for key, low, high in (('since', 0, now + 5), ('standby_since', 0, now + 5),
                                   ('last_w', 0, 100000), ('off_above', -1e6, 1e6),
                                   ('restore_below', -1e6, 1e6)):
                value = row.get(key)
                if value is not None and _number(value, low, high) is None:
                    return _unknown()
                cleaned[key] = value
            for key, low in (('avoided_kwh', 0), ('avoided_money', -1e9)):
                value = _number(row.get(key), low, 1e9)
                if value is None:
                    return _unknown()
                cleaned[key] = value
            devices.append(cleaned)
        totals = {'devices': len(devices),
                  'held_off': sum(1 for d in devices if d['held_off']),
                  'paused': sum(1 for d in devices if d['state'] == 'paused'),
                  'avoided_kwh': round(sum(d['avoided_kwh'] for d in devices), 4),
                  'avoided_money': round(sum(d['avoided_money'] for d in devices), 4)}
        return {'schema': SCHEMA, 'reported_at': stamp, 'fresh': True,
                'shadow': report['shadow'], 'devices': devices, 'totals': totals}
    except (ValueError, KeyError, TypeError, AttributeError):
        return _unknown()


def publish(report):
    import logger
    safe = decode(json.dumps(report, allow_nan=False), report['reported_at'])
    if not safe['fresh']:
        return
    safe.pop('fresh')
    safe.pop('totals')
    with logger.get_db() as conn, conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '2s'")
        cur.execute('INSERT INTO overrides(device,mode,updated_at) VALUES (%s,%s,NOW()) '
                    'ON CONFLICT(device) DO UPDATE SET mode=EXCLUDED.mode,updated_at=NOW()',
                    (DEVICE, json.dumps(safe, allow_nan=False)))
    # #217 history: book this report's savings delta into the daily ledger
    # (smart_plug_history.py). Separate transaction, failure swallowed there:
    # the ledger can never block or undo the status snapshot above.
    try:
        import smart_plug_history
        smart_plug_history.publish(safe)
    except Exception:
        pass


class Publisher:
    """One waiting report; database failure/latency never blocks the engine."""

    def __init__(self, writer=publish):
        self.writer = writer
        self.queue = Queue(maxsize=1)
        self.thread = None

    def _run(self):
        while True:
            report = self.queue.get()
            try:
                self.writer(report)
            except Exception:
                pass
            finally:
                self.queue.task_done()

    def submit(self, controller, cut=(), now=None, shadow=False):
        try:
            report = snapshot(controller, cut, now, shadow)
            if report is None:
                return False
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name='smart-plug-status', daemon=True)
                self.thread.start()
            try:
                self.queue.put_nowait(report)
            except Full:
                try:
                    self.queue.get_nowait()
                    self.queue.task_done()
                except Empty:
                    pass
                self.queue.put_nowait(report)
            return True
        except Exception:
            return False


def read(connection, now=None):
    from sqlalchemy import text
    row = connection.execute(text('SELECT mode FROM overrides WHERE device=:device'),
                             {'device': DEVICE}).first()
    return decode(row[0] if row else None, time.time() if now is None else now)
