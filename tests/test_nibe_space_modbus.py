from types import SimpleNamespace

import pytest

from drivers.nibe_space_modbus import SpaceModbus


class Bus:
    def __init__(self):
        self.holding = {237: [2], 181: [1], 30: [65529], 11: [61840, 65535]}
        self.inputs = {2195: [0, 0], 1028: [10, 0]}
        self.writes = []
        self.closed = 0

    @staticmethod
    def response(words):
        return SimpleNamespace(isError=lambda: words is None, registers=words)

    def read_holding_registers(self, address, *, count, device_id):
        return self.response(self.holding.get(address))

    def read_input_registers(self, address, *, count, device_id):
        return self.response(self.inputs.get(address))

    def write_registers(self, address, words, *, device_id):
        self.writes.append((address, words, device_id))
        return self.response([])

    def close(self):
        self.closed += 1


def transport(bus, **config):
    def connect(host, **options):
        assert host == 'pump.local'
        assert options['retries'] == 0
        return bus

    return SpaceModbus({'host': 'pump.local', **config}, client_factory=connect)


def test_s_series_registers_decode_and_encode_with_asymmetric_word_order():
    bus = Bus()
    driver = transport(bus, unit_id=0, additional_heat_only_verified=True)
    assert driver.valid
    assert driver.read('immersion_only') == {'routing': 'heating', 'activity': 0,
        'permission': 'on', 'offset': -7, 'degree_minutes': -369.6}
    assert driver.write('offset', -6)
    assert driver.readback('degree_minutes') == -369.6
    assert driver.write('degree_minutes', -400)
    assert driver.write('degree_minutes', 0)
    assert driver.write('degree_minutes', 100)
    assert bus.writes == [(30, [65530], 0), (11, [65535, 61536], 0), (11, [0, 0], 0), (11, [0, 1000], 0)]
    assert bus.closed == 6


@pytest.mark.parametrize('change', ['unqualified', 'alarm', 'hot_water', 'read_error'])
def test_missing_or_incompatible_device_feedback_cannot_grant_authority(change):
    bus = Bus()
    driver = transport(bus, additional_heat_only_verified=change != 'unqualified')
    if change == 'alarm':
        bus.inputs[2195] = [1, 0]
    elif change == 'hot_water':
        bus.inputs[1028] = [20, 1]
    elif change == 'read_error':
        del bus.holding[11]
    values = driver.read('immersion_only')
    assert (values.get('routing'), values.get('permission')) != ('heating', 'on')
    assert bus.writes == []


def test_transport_limits_writes_to_supported_actuators_and_values():
    bus = Bus()
    driver = transport(bus)
    assert not driver.write('curve', 1)
    assert not driver.write('degree_minutes', -3000)
    assert not driver.write('degree_minutes', 101)
    assert not driver.write('offset', 11)
    assert bus.writes == []


def test_ambiguous_write_is_attempted_once_and_the_socket_is_closed():
    bus = Bus()
    attempts = []

    def timeout(*args, **kwargs):
        attempts.append(args)
        raise TimeoutError

    bus.write_registers = timeout
    assert not transport(bus).write('offset', -6)
    assert attempts == [(30, [65530])]
    assert bus.closed == 1
