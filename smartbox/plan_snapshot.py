"""Local, bounded planner evidence. No network, database or device dependencies."""
import hashlib
from functools import lru_cache
import json
import math
import os
from pathlib import Path
from queue import Queue, Full
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone

SCHEMA = 2          # 2: valfri input_quality (#389). Version 1 spelas fortfarande upp.
REPLAYABLE = (1, 2)
QUALITY_KEYS = {'prices': ('source', 'coverage', 'missing', 'horizon_h'), 'solar': ('source', 'coverage'),
                'load': ('source', 'coverage'), 'soc': ('source', 'known', 'age_s'),
                'hot_water': ('source', 'power_kw', 'background_kw'),
                'pv_model': ('source', 'state', 'coverage', 'fetched_at', 'timestamp_basis'),
                'learning': ('source', 'state', 'age_s'),
                'battery_model': ('source',),
                'electricity_support': ('estimated_credit_kr_per_kwh',),
                'tariff_model': ('source', 'currency', 'spot_includes_vat', 'buy_spot_factor', 'buy_extra',
                                 'sell_positive_spot_factor', 'sell_negative_spot_factor', 'sell_extra')}
MAX_BYTES = 2_000_000
MAX_FILES = 96
MAX_AGE_S = 7 * 86400
MAX_SLOTS = 192
PARAMS = {
    'soc0_kwh', 'capacity_kwh', 'reserve_kwh', 'max_kwh', 'charge_kw', 'discharge_kw',
    'eff', 'step_kwh', 'switch_cost', 'cycle_cost', 'terminal_pct', 'allow_export',
    'charge_wear_cost_sek_per_kwh', 'discharge_wear_cost_sek_per_kwh',
    'reversal_cost_sek', 'ev_mode', 'allowed',
    'balance_target_kwh', 'balance_hold_slots', 'balance_deadline_slots', 'balance_standby',
    'charge_efficiency', 'discharge_efficiency', 'standby_kw', 'grid_limit_kw',
    'wear_ore_per_kwh', 'peak_penalty_sek_per_kwh', 'early_bias', 'terminal_next_charge_buy',
    'charge_taper_kw',
}
SLOT_NUMBERS = ('buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw')
_queue = Queue(maxsize=1)
_lock = threading.Lock()
_worker = None
_stats_lock = threading.Lock()
_stats = {'session': str(uuid.uuid4()), 'failed': 0, 'dropped': 0,
          'last_saved_at': None, 'last_failure_at': None, 'saving': False}


def status():
    """Process-local counters only; no storage, database or device access."""
    with _stats_lock:
        result = dict(_stats)
    pending = _queue.qsize()
    enabled = os.environ.get('EW_PLAN_SNAPSHOTS', '1') != '0'
    state = ('disabled' if not enabled else 'saving' if result['saving'] else 'queued' if pending
             else 'failed' if (result['last_failure_at'] or 0) > (result['last_saved_at'] or 0)
             else 'saved' if result['last_saved_at'] else 'waiting')
    return {'schema': 1, **result, 'pending': pending, 'state': state}


def _problem(counter):
    with _stats_lock:
        _stats[counter] += 1
        _stats['last_failure_at'] = time.time()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


@lru_cache(maxsize=1)
def planner_hash():
    digest = hashlib.sha256()
    for name in ('battery_plan.py', 'battery_efficiency.py'):
        data = Path(__file__).with_name(name).read_bytes()
        digest.update(name.encode() + b'\0' + len(data).to_bytes(8, 'big') + data)
    return digest.hexdigest()


def timestamp(value):
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError('Planner timestamps must include a UTC offset')
    return value.isoformat()


def number(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError('Planner numbers must be finite')
    return value


def normalize_inputs(slots, params):
    if not 1 <= len(slots) <= MAX_SLOTS or set(params) - PARAMS:
        raise ValueError('Unsupported planner inputs')
    from battery_plan import ACTIONS
    out = []
    previous = None
    for slot in slots:
        t = timestamp(slot['t'])
        dt = datetime.fromisoformat(t).astimezone(timezone.utc)
        if previous is not None and (dt - previous).total_seconds() != 900:
            raise ValueError('Planner slots must be consecutive physical quarters')
        previous = dt
        out.append({'t': t, **{k: number(slot.get(k, 0.0)) for k in SLOT_NUMBERS}})
        for key in ('hot_water_kw', 'background_load_kw'):
            if key in slot:
                out[-1][key] = number(slot[key])
        if 'peak_limit_kw' in slot:      # effekttariff-gräns per kvart (#781), bara när tariffen är på
            out[-1]['peak_limit_kw'] = number(slot['peak_limit_kw'])
        # Optional evidence only; the optimizer uses full buy/sell tariffs.
        # Preserve old snapshots exactly when the recorded spot is absent.
        if 'spot' in slot:
            out[-1]['spot'] = number(slot['spot'])
    clean = {}
    for k, v in params.items():
        if k == 'allowed':
            if not set(v) <= set(ACTIONS) | {'standby'}:
                raise ValueError('Unsupported actions')
            clean[k] = sorted(set(v))
        elif k == 'ev_mode':
            if v not in ('block', 'offload', 'free'):
                raise ValueError('Unsupported EV policy')
            clean[k] = v
        elif k == 'charge_taper_kw':
            if v is None:
                clean[k] = None
            elif isinstance(v, dict) and v:
                clean[k] = {str(int(band)): number(kw) for band, kw in v.items()}
            else:
                raise ValueError('charge_taper_kw must be a non-empty mapping or None')
        elif k in ('allow_export','balance_standby'):
            if not isinstance(v, bool):
                raise ValueError(f'{k} must be boolean')
            clean[k] = v
        else:
            clean[k] = None if k in ('step_kwh', 'charge_efficiency', 'discharge_efficiency', 'grid_limit_kw', 'terminal_next_charge_buy') and v is None else number(v)
    # Bind all defaults, so future changes cannot silently change captured semantics.
    import inspect
    from battery_plan import optimize
    bound = inspect.signature(optimize).bind(slots=out, **clean)
    bound.apply_defaults()
    if 'standby' not in bound.arguments['allowed']:
        bound.arguments.pop('standby_kw', None)  # Irrelevant new option must not rewrite old capture identities.
    if bound.arguments.get('balance_standby') is False:
        bound.arguments.pop('balance_standby', None)
    if bound.arguments.get('grid_limit_kw') is None:
        bound.arguments.pop('grid_limit_kw', None)    # ingen säkringsgräns känd: som före alternativet fanns, så äldre fångster behåller sin identitet
    if not bound.arguments.get('wear_ore_per_kwh'):
        bound.arguments.pop('wear_ore_per_kwh', None)    # slitage av (#801): äldre fångster behåller sin identitet
    if not any('peak_limit_kw' in slot for slot in out):
        bound.arguments.pop('peak_penalty_sek_per_kwh', None)    # ingen effekttariff (#781): straffet styr ingenting
    if bound.arguments.get('terminal_next_charge_buy') is None:
        bound.arguments.pop('terminal_next_charge_buy', None)   # ingen prishistorik: slutvärde som före alternativet fanns
    if not bound.arguments.get('early_bias'):
        bound.arguments.pop('early_bias', None)       # utan tidig-start-bias: som före alternativet fanns, äldre fångster behåller sin identitet
    if not bound.arguments.get('charge_taper_kw'):
        bound.arguments.pop('charge_taper_kw', None)  # ingen uppmätt laddkurva: som före alternativet fanns
    from battery_efficiency import resolve
    resolve(bound.arguments['eff'], bound.arguments['charge_efficiency'], bound.arguments['discharge_efficiency'])
    clean = {k: (sorted(v) if k == 'allowed' else v) for k, v in bound.arguments.items() if k != 'slots'}
    return {'slots': out, 'params': clean}


def normalized_result(result):
    rows = [{'t': timestamp(r['t']), 'action': r['action'],
             **{k: r[k] for k in ('soc_kwh', 'battery_kw', 'grid_kw', 'cost', 'buy',
                                  'wear_cost_sek', 'direction_reversal')}} for r in result['rows']]
    return {'rows': rows, **{k: result[k] for k in ('cost', 'baseline_cost', 'saving_kr',
                                                   'wear_cost_sek', 'reversal_cost_sek')}}


def normalize_quality(quality):
    """#389: bara kända fält, ändliga tal, korta texter - aldrig rå konfiguration."""
    out = {}
    for group, keys in QUALITY_KEYS.items():
        g = (quality or {}).get(group)
        if not isinstance(g, dict):
            continue
        clean = {}
        for k in keys:
            v = g.get(k)
            if isinstance(v, bool) or v is None:
                clean[k] = v
            elif isinstance(v, (int, float)):
                clean[k] = number(v) if math.isfinite(float(v)) else None
            else:
                clean[k] = str(v)[:40]
        out[group] = clean
    return out


def build(slots, params, result, made_at, quality=None, *, purpose=None):
    payload = {'schema_version': SCHEMA, 'planner_hash': planner_hash(),
               'made_at': timestamp(made_at), 'inputs': normalize_inputs(slots, params),
               'output': normalized_result(result)}
    if quality:
        payload['input_quality'] = normalize_quality(quality)
    if purpose is not None:
        if purpose != 'cooperative_shadow':
            raise ValueError('Unsupported snapshot purpose')
        payload['purpose'] = purpose
    # No environment/config dump: source hash identifies exact planning code.
    payload['plan_id'] = hashlib.sha256(canonical(payload).encode()).hexdigest()
    if len(canonical(payload).encode()) > MAX_BYTES:
        raise ValueError('Snapshot exceeds size limit')
    return payload


def replay(payload):
    from battery_plan import optimize
    if payload.get('schema_version') not in REPLAYABLE or payload.get('planner_hash') != planner_hash():
        raise ValueError('Snapshot schema/planner version does not match')
    content = {k: v for k, v in payload.items() if k != 'plan_id'}
    if hashlib.sha256(canonical(content).encode()).hexdigest() != payload.get('plan_id'):
        raise ValueError('Snapshot identity does not match content')
    inputs = normalize_inputs(**payload['inputs'])
    result = normalized_result(optimize(inputs['slots'], **inputs['params']))
    # Same code and normalized floats: exact action/numeric replay, deterministic action order.
    return {'plan_id': payload['plan_id'], 'matches': result == payload['output'], 'output': result}


def store(payload, directory):
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = canonical(payload).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError('Snapshot exceeds size limit')
    # Atomic owner-only files. Retention is count- and age-bounded (<=192 MB).
    now = datetime.now(timezone.utc).timestamp()
    files = sorted(folder.glob('*.json'), key=lambda f: f.stat().st_mtime, reverse=True)
    for i, f in enumerate(files):
        if i >= MAX_FILES - 1 or now - f.stat().st_mtime > MAX_AGE_S:
            f.unlink()
    fd, name = tempfile.mkstemp(prefix='.plan-', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
        os.replace(name, folder / (payload['plan_id'] + '.json'))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _run():
    while True:
        item = _queue.get()
        with _stats_lock:
            _stats['saving'] = True
        try:
            store(*item)
            with _stats_lock:
                _stats['last_saved_at'] = time.time()
        except Exception:
            _problem('failed')  # Never expose raw configuration or storage errors.
        finally:
            with _stats_lock:
                _stats['saving'] = False
            _queue.task_done()


def capture(slots, params, result, made_at, quality=None, *, purpose=None):
    """Best-effort capture: never wait for disk, queue space or a stuck writer."""
    global _worker
    try:
        if os.environ.get('EW_PLAN_SNAPSHOTS', '1') == '0':
            return None
        payload = build(slots, params, result, made_at, quality, purpose=purpose)
        with _lock:
            if _worker is None:
                _worker = threading.Thread(target=_run, name='plan-snapshots', daemon=True)
                _worker.start()
        directory = os.environ.get('EW_PLAN_SNAPSHOT_DIR', '/data/planning-snapshots')
        if purpose == 'cooperative_shadow':
            directory = str(Path(directory) / 'cooperative-shadow')
        _queue.put_nowait((payload, directory))
        return payload['plan_id']
    except Full:
        _problem('dropped')
        return None
    except Exception:
        _problem('failed')
        return None
