"""Evidence-only command tracking. No retries, fallback writes or device authority."""
import json
import math
import os
from pathlib import Path
from queue import Queue
import sqlite3
import threading
import time
import uuid

_QUEUE = Queue(maxsize=64)
_LOCK = threading.Lock()
_WORKER = None
MAX_EVENTS = 5000
MAX_AGE_S = 30*86400

# Code-owned labels only: never persist configured hosts, entities or credentials.
_DRIVER_KINDS = {
    ('drivers.battery_generic', 'GenericBatteryDriver'): 'generic_ha',
    ('drivers.battery_ferroamp', 'FerroampBatteryDriver'): 'ferroamp_modbus',
    ('drivers.battery_huawei', 'HuaweiBatteryDriver'): 'huawei',
    ('drivers.ftw_device', 'FtwBatteryDriver'): 'ftw',
    ('drivers.battery', 'NullBatteryDriver'): 'none',
}

# Stage A observation policy per documented driver subset (#256). These are
# observation defaults, NOT hardware-calibrated recovery settings: they only
# decide when measured evidence is called consistent/failed/unconfirmed.
# evidence: which proof levels the transport can actually produce.
#   ack       = protocol completion acknowledgement from the device
#   readback  = reference/setpoint read back after the write
#   measured  = fresh measured power can confirm physical response
# Drivers outside this subset stay 'unknown' with the conservative defaults
# and never gain invented freshness evidence.
DRIVER_POLICIES = {
    # Generic HA service call: transport acceptance only; no device ack and
    # no setpoint readback. Freshness = oldest contributing source timestamp.
    'generic_ha':      {'settle_s': 120, 'fresh_s': 90, 'tolerance_w': 150, 'fraction': .2,
                        'evidence': ('measured',)},
    # Ferroamp EnergyHub local Modbus: reference readback after write;
    # power timestamped on successful read.
    'ferroamp_modbus': {'settle_s': 60, 'fresh_s': 60, 'tolerance_w': 150, 'fraction': .2,
                        'evidence': ('readback', 'measured')},
    # Ferroamp via MQTT: device completion ack; power freshness = host
    # receipt time of oldest contributing ESO payload (not device clock).
    'ferroamp_mqtt':   {'settle_s': 90, 'fresh_s': 90, 'tolerance_w': 150, 'fraction': .2,
                        'evidence': ('ack', 'measured')},
    # FTW: MQTT receipt-time freshness like ferroamp_mqtt, no ack/readback
    # claimed; control allowlist unchanged by tracking.
    'ftw':             {'settle_s': 90, 'fresh_s': 90, 'tolerance_w': 150, 'fraction': .2,
                        'evidence': ('measured',)},
    # Huawei: transport acceptance only until readback is hardware-proven.
    'huawei':          {'settle_s': 120, 'fresh_s': 90, 'tolerance_w': 150, 'fraction': .2,
                        'evidence': ('measured',)},
}


def finite(value):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def persist(event, path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Open privately before SQLite touches the file. Parent is controlled by operator.
    fd=os.open(path,os.O_CREAT|os.O_WRONLY,0o600);os.close(fd)
    with sqlite3.connect(path,timeout=.2) as db:
        db.execute('CREATE TABLE IF NOT EXISTS command_events (id INTEGER PRIMARY KEY, at REAL, command_id TEXT, payload TEXT)')
        db.execute('INSERT INTO command_events(at,command_id,payload) VALUES (?,?,?)',
                   (event['at'],event['command_id'],json.dumps(event,allow_nan=False)))
        db.execute('DELETE FROM command_events WHERE at < ?', (time.time()-MAX_AGE_S,))
        db.execute('DELETE FROM command_events WHERE id NOT IN (SELECT id FROM command_events ORDER BY id DESC LIMIT ?)',(MAX_EVENTS,))


def _writer():
    while True:
        event,path=_QUEUE.get()
        try:persist(event,path)
        except Exception:pass
        finally:_QUEUE.task_done()


def enqueue(event):
    global _WORKER
    try:
        if os.environ.get('EW_BATTERY_COMMAND_TRACKING','1')=='0':return
        with _LOCK:
            if _WORKER is None:
                _WORKER=threading.Thread(target=_writer,name='battery-command-evidence',daemon=True)
                _WORKER.start()
        _QUEUE.put_nowait((dict(event),os.environ.get('EW_BATTERY_COMMAND_DB','/data/battery-commands.sqlite3')))
    except Exception:pass


class Tracker:
    def __init__(self,sink=enqueue,settle_s=120,fresh_s=90,tolerance_w=150,fraction=.2):
        self.sink=sink;self.settle_s=settle_s;self.fresh_s=fresh_s
        self.tolerance_w=tolerance_w;self.fraction=fraction
        self.current=None;self.last=None;self.last_event=None
        self._defaults={'settle_s':settle_s,'fresh_s':fresh_s,
                        'tolerance_w':tolerance_w,'fraction':fraction}
        # Each process starts without command authority. Persisted history is never resumed.
        self.session_id=str(uuid.uuid4())

    def policy(self):
        kind=(self.current or {}).get('driver_kind')
        return {**self._defaults, **{k:v for k,v in DRIVER_POLICIES.get(kind,{}).items()
                                     if k in self._defaults}}

    def _emit(self,state,reason,now,**evidence):
        if self.current is None or (state,reason)==self.last:return
        self.last=(state,reason)
        event={**self.current,'session_id':self.session_id,'state':state,'reason':reason,'at':now,**evidence}
        self.last_event=event
        try:self.sink(event)
        except Exception:pass

    def begin(self,intent,power_w,now,driver_kind='unknown'):
        if self.current:
            self._emit('superseded','new_decision',now)
        self.current={'command_id':str(uuid.uuid4()),'intent':intent,
                      'driver_kind':driver_kind if driver_kind in (*_DRIVER_KINDS.values(), 'ferroamp_mqtt') else 'unknown',
                      'requested_w':float(power_w) if finite(power_w) else None,'created_at':now}
        self.last=None
        self._emit('queued','awaiting_transport',now)
        return self.current['command_id']

    def sent(self,command_id,ok,now,reference_verified=False,protocol_acknowledged=False):
        if not self.current or command_id!=self.current['command_id']:return
        self.current['sent_at']=now
        self.current['accepted']=bool(ok)
        if not ok:self._emit('failed','transport_not_confirmed',now)
        elif protocol_acknowledged and not reference_verified:
            self._emit('protocol_acknowledged','device_completion_acknowledged',now)
        else:self._emit('reference_verified' if reference_verified else 'sent',
                        'reference_readback' if reference_verified else 'transport_accepted',now)

    def observe(self,command_id,state,now,reserve_soc=None,max_soc=None):
        if not self.current or command_id!=self.current['command_id'] or not self.current.get('accepted'):return
        sent=self.current['sent_at'];stamp=state.get('power_sample_at');actual=state.get('power_w')
        policy=self.policy()
        if not finite(stamp) or not finite(actual) or not sent < float(stamp) <= now+5 or now-float(stamp)>policy['fresh_s']:
            # Stale/missing telemetry is unconfirmed, never applied or failed.
            # Record whatever finite evidence exists so the gap is visible.
            evidence={}
            if finite(actual):evidence['actual_w']=float(actual)
            if finite(stamp):evidence['sample_at']=float(stamp)
            self._emit('unconfirmed','fresh_post_send_measurement_unavailable',now,**evidence);return
        intent=self.current['intent'];wanted=self.current['requested_w']
        soc=state.get('soc_pct')
        limited=(finite(soc) and ((intent=='charge' and finite(max_soc) and float(soc)>=float(max_soc)-1)
                                 or (intent=='discharge' and finite(reserve_soc) and float(soc)<=float(reserve_soc)+1)))
        if limited or intent=='auto':
            self._emit('unconfirmed','autonomous_or_soc_limited',now);return
        tolerance=max(policy['tolerance_w'],abs(wanted or 0)*policy['fraction'])
        if intent in ('charge','discharge'):
            if wanted is None or wanted<=0:
                self._emit('unconfirmed','target_power_unavailable',now);return
            target=wanted if intent=='charge' else -wanted
            follows=abs(float(actual)-target)<=tolerance
        elif intent=='standby':
            if wanted is None or wanted<=0:
                self._emit('unconfirmed','target_power_unavailable',now);return
            follows=abs(float(actual)+wanted)<=policy['tolerance_w']
        elif intent=='idle':follows=abs(float(actual))<=policy['tolerance_w']
        elif intent=='hold':follows=float(actual)>=-policy['tolerance_w']
        else:
            self._emit('unconfirmed','unsupported_intent',now);return
        evidence={'actual_w':float(actual),'sample_at':float(stamp),'latency_s':max(0,float(stamp)-sent)}
        if follows:self._emit('physically_applied','measured_response_consistent',now,**evidence)
        elif now-sent>=policy['settle_s']:
            self._emit('failed',self._failure_reason(intent,wanted,float(actual),tolerance),now,**evidence)
        else:self._emit('unconfirmed','settling',now,**evidence)


    @staticmethod
    def _failure_reason(intent,wanted,actual,tolerance):
        """Why fresh measured power contradicts the command after settling.

        Wrong direction and insufficient response are different evidence:
        the first suggests another controller/mode, the second a limit or
        partial application. Neither proves nothing reached the device.
        """
        if intent in ('charge','discharge') and wanted:
            target=wanted if intent=='charge' else -wanted
            if actual*target<0 and abs(actual)>tolerance:
                return 'measured_wrong_direction'
            if abs(actual)<abs(target)-tolerance:
                return 'measured_insufficient_response'
            return 'measured_excessive_response'
        return 'measured_response_outside_tolerance'


def outcome_summary(event):
    """Machine-readable latest outcome for the existing status channel.

    Deliberately text-free (state/reason codes + evidence numbers) so no
    untranslated user text is invented; wording belongs to the surface
    that renders it. Returns None without an event.
    """
    if not event:return None
    keys=('command_id','session_id','driver_kind','intent','requested_w',
          'state','reason','created_at','sent_at','at','actual_w','sample_at','latency_s')
    return {k:event[k] for k in keys if k in event}


_STATE_SV={'queued':'köat','sent':'skickat (transporten accepterade)',
           'protocol_acknowledged':'bekräftat av enheten (protokoll)',
           'reference_verified':'referensen återläst',
           'physically_applied':'uppmätt effekt följer ordern',
           'failed':'följde inte ordern','unconfirmed':'obekräftat',
           'superseded':'ersatt av nyare beslut'}
_REASON_SV={'shadow_mode_no_physical_command':'skuggläge, inget fysiskt kommando skickades',
            'fresh_post_send_measurement_unavailable':'ingen färsk mätning efter skickandet',
            'measured_wrong_direction':'uppmätt effekt åt fel håll',
            'measured_insufficient_response':'uppmätt effekt för liten',
            'measured_excessive_response':'uppmätt effekt för stor',
            'measured_response_outside_tolerance':'uppmätt effekt utanför tolerans',
            'transport_not_confirmed':'transporten bekräftade inte skrivningen',
            'settling':'väntar på att batteriet hinner reagera',
            'autonomous_or_soc_limited':'batteriet begränsas av SOC eller styr själv',
            'target_power_unavailable':'begärd effekt saknas',
            'unsupported_intent':'okänd åtgärd'}


def describe_outcome(event):
    """One honest Swedish log line for an outcome transition (log surface)."""
    if not event:return ''
    parts=[f"Batterikommando {_STATE_SV.get(event.get('state'),event.get('state'))}"]
    if event.get('intent'):parts.append(f"åtgärd {event['intent']}")
    if finite(event.get('requested_w')):parts.append(f"begärt {float(event['requested_w']):.0f} W")
    if finite(event.get('actual_w')):parts.append(f"uppmätt {float(event['actual_w']):.0f} W")
    reason=_REASON_SV.get(event.get('reason'))
    if reason:parts.append(reason)
    return ', '.join(parts)+'.'


def apply(tracker,driver,intent,power_w,now=None):
    """One existing driver call; tracking failures never change its return/exception."""
    now=time.time() if now is None else now
    try:
        cls=type(driver)
        kind=_DRIVER_KINDS.get((cls.__module__,cls.__name__),'unknown')
        transport = getattr(driver, 'command_transport', 'modbus')
        if kind == 'ferroamp_modbus' and (transport == 'mqtt' or
                                          (transport == 'modbus_mqtt_auto' and intent == 'auto')):
            kind = 'ferroamp_mqtt'
        command_id=tracker.begin(intent,power_w,now,driver_kind=kind)
    except Exception:command_id=None
    try:ok=driver.apply_intent(intent,power_w)
    except Exception:
        try:tracker.sent(command_id,False,time.time())
        except Exception:pass
        raise
    try:
        import shadow
        if shadow.active() and getattr(driver, '_live_in_shadow', False) is not True:
            tracker.current['accepted']=False
            tracker._emit('unconfirmed','shadow_mode_no_physical_command',time.time())
        else:
            tracker.sent(command_id,ok,time.time(),getattr(driver,'command_reference_verified',False) is True,
                         getattr(driver,'command_protocol_acknowledged',False) is True)
    except Exception:pass
    return ok
