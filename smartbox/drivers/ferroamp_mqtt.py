"""Explicit Ferroamp command channel. One publish, matching response AND result.

Unfinished transactions block power commands until acknowledged or released.
The watchdog can request auto, but never replays an uncertain power command.
"""
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid


_LOG = logging.getLogger(__name__)


class CommandClient:
    TOPICS = ('extapi/control/response', 'extapi/control/result')
    DEFAULT_WATCHDOG_TIMEOUT_S = 120
    DEFAULT_WATCHDOG_RETRY_S = 300
    EXECUTION_RESULT_TIMEOUT_S = 15

    def __init__(self, config, *, client_factory=None, journal_factory=None, identity=None,
                 execution_result_only=False):
        self.config = dict(config or {})
        self.host = self.config.get('host')
        self.port = self.config.get('port', 1883)
        self.timeout = self.config.get('timeout_s', 5)
        self.watchdog_timeout_s = self.config.get('watchdog_timeout_s', self.DEFAULT_WATCHDOG_TIMEOUT_S)
        self.watchdog_retry_s = self.config.get('watchdog_retry_s', self.DEFAULT_WATCHDOG_RETRY_S)
        if (not isinstance(self.host, str) or not self.host.strip() or type(self.port) is not int
                or not 1 <= self.port <= 65535 or type(self.timeout) not in (int, float)
                or not math.isfinite(self.timeout) or not .1 <= self.timeout <= 10):
            raise ValueError('Explicit MQTT broker and bounded timeout required')
        for delay in (self.watchdog_timeout_s, self.watchdog_retry_s):
            if type(delay) not in (int, float) or not math.isfinite(delay) or delay <= 0:
                raise ValueError('MQTT watchdog intervals must be positive seconds')
        for key in ('username_env', 'password_env'):
            if self.config.get(key) and (not isinstance(self.config[key], str)
                    or not re.fullmatch(r'[A-Z_][A-Z0-9_]*', self.config[key])):
                raise ValueError('Explicit credential environment name required')
        if self.config.get('password_env') and not self.config.get('username_env'):
            raise ValueError('Password requires a username environment name')
        if 'tls' in self.config and type(self.config['tls']) is not bool:
            raise ValueError('TLS must be boolean')
        from drivers.host import ew_settings
        self.path = self.config.get('journal_path') or str(Path(ew_settings.PATH).with_name('ferroamp-mqtt-command.json'))
        self.context = hashlib.sha256(json.dumps({'identity': identity, 'broker': {k: self.config.get(k) for k in
            ('host', 'port', 'username_env', 'password_env', 'tls', 'tls_ca')}}, sort_keys=True).encode()).hexdigest()
        self.factory, self.journal_factory = client_factory, journal_factory
        self.client = self.journal = self.pending = None
        self.ready = self.closed = self.blocked = False
        self.subscription = None
        self.watchdog_at = 0.0
        self.warned_transaction = None
        self.condition = threading.Condition()
        self.serial = threading.Lock()
        self.protocol_acknowledged = False
        self.execution_result_only = execution_result_only
        self._maintenance_at = 0.0

    def maintenance_active(self):
        age = time.time() - self._maintenance_at
        return self._maintenance_at > 0 and 0 <= age <= self.watchdog_retry_s * 2 + 60

    def _journal(self):
        if self.journal is not None:
            return not self.blocked
        try:
            if self.journal_factory is None:
                from drivers.host import Journal
                self.journal = Journal(self.path)
            else:
                self.journal = self.journal_factory(self.path)
            saved = self.journal.load()
            if saved:
                if (saved.get('schema') != 1 or saved.get('context') != self.context
                        or saved.get('phase') not in ('pending', 'complete')):
                    raise ValueError('Invalid MQTT journal context or phase')
                if saved['phase'] == 'pending':
                    reported = saved.get('maintenance_at')
                    if type(reported) in (int, float) and math.isfinite(reported):
                        self._maintenance_at = reported
                    at = saved.get('at')
                    if type(at) not in (int, float) or not math.isfinite(at) or at <= 0:
                        raise ValueError('Invalid pending MQTT timestamp')
                    tx_id = saved['transaction_id']
                    original = saved.get('blocked_transaction_id', tx_id)
                    uuid.UUID(tx_id)
                    uuid.UUID(original)
                    self.pending = {'id': tx_id, 'command': None, 'restored': True,
                                    'blocked_transaction_id': original}
                    age = max(0.0, time.time() - at)
                    delay = self.watchdog_retry_s if 'blocked_transaction_id' in saved else self.watchdog_timeout_s
                    self.watchdog_at = time.monotonic() + max(0.0, delay - age)
        except Exception:
            self.blocked = True
        return not self.blocked

    def _save(self, phase):
        try:
            state = {'schema': 1, 'context': self.context, 'phase': phase,
                     'transaction_id': self.pending['id'], 'at': time.time()}
            if 'blocked_transaction_id' in self.pending:
                state['blocked_transaction_id'] = self.pending['blocked_transaction_id']
            if phase == 'pending' and self.maintenance_active():
                state['maintenance_at'] = self._maintenance_at
            self.journal.save(state)
            if phase == 'complete':
                self._maintenance_at = 0.0
            return True
        except Exception:
            self.blocked = True
            return False

    def start(self):
        """Connect/subscribe only. Does not open a journal or publish a command."""
        if self.client is not None or self.closed:
            return
        client = None
        try:
            if self.factory is None:
                import paho.mqtt.client as mqtt
                client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='', protocol=mqtt.MQTTv311)
            else:
                client = self.factory()
            user = os.environ.get(self.config.get('username_env', ''))
            password = os.environ.get(self.config.get('password_env', ''))
            if ((self.config.get('username_env') and not user)
                    or (self.config.get('password_env') and not password)):
                raise ValueError('Configured credential unavailable')
            if user:
                client.username_pw_set(user, password)
            if self.config.get('tls') is True:
                client.tls_set(ca_certs=self.config.get('tls_ca'))
            client.on_connect = self._connect
            client.on_disconnect = self._disconnect
            client.on_subscribe = self._subscribed
            client.on_message = self._message
            self.client = client
            client.connect_async(self.host, self.port, 30)
            client.loop_start()
        except Exception:
            self.blocked = True
            if client:
                try:
                    client.disconnect()
                except Exception:
                    pass
                try:
                    client.loop_stop()
                except Exception:
                    pass

    def _connect(self, client, userdata, flags, reason, properties=None):
        with self.condition:
            self.ready = False
            self.subscription = None
            if reason == 0 and not self.closed:
                result, mid = client.subscribe([(topic, 0) for topic in self.TOPICS])
                if result == 0:
                    self.subscription = mid
            self.condition.notify_all()

    def _subscribed(self, client, userdata, mid, codes, properties=None):
        with self.condition:
            self.ready = (not self.closed and mid == self.subscription and len(codes) == 2
                          and all(not getattr(code, 'is_failure', False)
                                  and getattr(code, 'value', code) in (0, 1, 2) for code in codes))
            self.condition.notify_all()

    def _disconnect(self, *args):
        with self.condition:
            self.ready = False
            self.condition.notify_all()

    def _message(self, client, userdata, message):
        if message.topic not in self.TOPICS or message.retain or message.dup or len(message.payload) > 16384:
            return
        try:
            data = json.loads(message.payload)
            with self.condition:
                if (not self.ready or not self.pending or self.pending.get('restored')
                        or data.get('transId') != self.pending['id']
                        or data.get('status') not in ('ack', 'nak')):
                    return
                if data['status'] == 'nak':
                    reason = str(data.get('msg', '')).lower()
                    if (self.execution_result_only
                            and message.topic == self.TOPICS[0]
                            and 'transaction in progress' in reason):
                        return  # A later matching execution result can complete this release.
                    self.pending['rejected'] = True
                    if re.search(r'battery-maintenance-(?:regular|critical)(?: \([^()]+\))?: ongoing["\']? taint present', reason):
                        self._maintenance_at = time.time()
                        self._save('pending')
                else:
                    self.pending[message.topic] = True
                self.condition.notify_all()
        except (ValueError, TypeError, AttributeError):
            return

    def _done(self):
        if not self.pending:
            return False
        if self.execution_result_only:
            return self.pending.get('rejected') or self.pending.get(self.TOPICS[1])
        return self.pending.get('rejected') or all(self.pending.get(t) for t in self.TOPICS)

    @staticmethod
    def _is_release(pending):
        return pending.get('command') == {'name': 'auto'}

    def _publish(self, command, blocked_transaction_id=None):
        """Called under the condition lock after subscriptions are ready."""
        self.pending = {'id': str(uuid.uuid4()), 'command': command}
        if blocked_transaction_id is not None:
            self.pending['blocked_transaction_id'] = blocked_transaction_id
        delay = self.watchdog_timeout_s if blocked_transaction_id is None else self.watchdog_retry_s
        self.watchdog_at = time.monotonic() + delay
        if not self._save('pending'):
            return False
        try:
            sent = self.client.publish('extapi/control/request', json.dumps(
                {'transId': self.pending['id'], 'cmd': command}), qos=0, retain=False)
            return sent.rc == 0
        except Exception:
            return False  # Keep the journal even when delivery is uncertain.

    def watchdog(self):
        """Poll from the control loop. Return True once a watchdog release is confirmed."""
        if not self.serial.acquire(blocking=False):
            return False
        try:
            if self.closed or self.blocked or not self._journal():
                return False
            with self.condition:
                if not self.pending:
                    return False
                original = self.pending.get('blocked_transaction_id')
                if self._done() and not self.pending.get('rejected'):
                    if (original is None and not (self.execution_result_only and self._is_release(self.pending))
                            or not self._save('complete')):
                        return False
                    self.pending = None
                    _LOG.warning('Ferroamp MQTT watchdog confirmed release; battery control can resume')
                    return True
                if time.monotonic() < self.watchdog_at:
                    return False
                tx_id = self.pending['id']
                if tx_id != self.warned_transaction:
                    self.warned_transaction = tx_id
                    _LOG.warning('Ferroamp MQTT command still unresolved; watchdog will request release when connected')
            self.start()
            with self.condition:
                if (self.ready and not self.closed and not self.blocked
                        and (not self._done() or self.pending.get('rejected'))):
                    self._publish({'name': 'auto'}, original or tx_id)
            return False
        finally:
            self.serial.release()

    def request(self, name, watts=None):
        self.protocol_acknowledged = False
        if name not in ('auto', 'charge', 'discharge'):
            return False
        if name == 'auto':
            if watts is not None:
                return False
            command = {'name': name}
        else:
            if type(watts) not in (int, float) or not math.isfinite(watts) or watts <= 0:
                return False
            command = {'name': name, 'arg': format(watts, '.12g')}
        if not self.serial.acquire(blocking=False):
            return False
        try:
            if self.closed or self.blocked or not self._journal():
                return False
            with self.condition:
                if self.pending:
                    if 'blocked_transaction_id' in self.pending or not self._done():
                        return False  # The watchdog owns release reconciliation.
                    same = self.pending['command'] == command
                    if self.pending.get('rejected'):
                        if name != 'auto' or same:
                            return False  # Only a fresh release can clear a rejected power command.
                    else:
                        if not self._save('complete'):
                            return False
                        self.pending = None
                        if same:
                            self.protocol_acknowledged = True
                            return True
            self.start()
            deadline = time.monotonic()+self.timeout
            with self.condition:
                while not self.ready and not self.closed and not self.blocked:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        return False
                    self.condition.wait(remaining)
                if not self.ready or self.closed or self.blocked:
                    return False
                if not self._publish(command):
                    return False
                if self.execution_result_only:
                    # The execution result can arrive after the initial request timeout.
                    deadline = time.monotonic() + self.EXECUTION_RESULT_TIMEOUT_S
                while not self._done() and self.ready and not self.closed:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        return False
                    self.condition.wait(remaining)
                if not self._done() or self.pending.get('rejected'):
                    return False
                if not self._save('complete'):
                    return False
                self.pending = None
                self.protocol_acknowledged = True
                return True
        finally:
            self.serial.release()

    def close(self):
        with self.condition:
            self.closed = True
            self.ready = False
            self.condition.notify_all()
        if self.client:
            try:
                self.client.disconnect()
            finally:
                self.client.loop_stop()
        if self.journal is not None:
            self.journal.lock.close()
