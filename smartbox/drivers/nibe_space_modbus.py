"""Direct, scoped Modbus TCP transport for NIBE S-series space heating."""

from contextlib import closing

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


OFFSET = 30
DEGREE_MINUTES = 11


def _offset(word):
    return int.from_bytes(word.to_bytes(2, 'big'), 'big', signed=True)


def _degree_minutes(low, high):
    return int.from_bytes(high.to_bytes(2, 'big') + low.to_bytes(2, 'big'), 'big', signed=True) / 10


class SpaceModbus:
    def __init__(self, config, *, client_factory=ModbusTcpClient):
        c = config if isinstance(config, dict) else {}
        self.host = c.get('host')
        self.port = c.get('port', 502)
        self.unit = c.get('unit_id', 1)
        self.additional_heat_only_verified = c.get('additional_heat_only_verified') is True
        self.client_factory = client_factory

    @property
    def valid(self):
        return (isinstance(self.host, str) and bool(self.host.strip())
                and type(self.port) is int and 1 <= self.port <= 65535
                and type(self.unit) is int and 0 <= self.unit <= 247)

    def _connect(self):
        return closing(self.client_factory(self.host, port=self.port, timeout=1.5, retries=0))

    def _read(self, call, register, count=1):
        response = call(register, count=count, device_id=self.unit)
        if response.isError() or len(response.registers) != count:
            raise ValueError('Invalid Modbus response')
        return response.registers

    def read(self, profile):
        try:
            with self._connect() as bus:
                holding, inputs = bus.read_holding_registers, bus.read_input_registers
                mode, = self._read(holding, 237)
                manual_heat, = self._read(holding, 181)
                alarm, valve = self._read(inputs, 2195, 2)
                priority, steps = self._read(inputs, 1028, 2)
                if profile == 'compressor':
                    activity, = self._read(inputs, 1100)
                    if activity not in (0, 1):
                        return {}
                else:
                    activity = steps
                offset, = self._read(holding, OFFSET)
                low, high = self._read(holding, DEGREE_MINUTES, 2)
        except (OSError, ModbusException, ValueError):
            return {}

        permitted = alarm == 0 and (mode == 1 and manual_heat == 1
            or mode == 2 and profile == 'immersion_only' and self.additional_heat_only_verified)
        # Idle with a heating valve position is only usable when all heating
        # activity is off. Other priorities never grant space-heating authority.
        heat_route = valve == 0 and (priority == 30 or (priority == 10 and activity == steps == 0))
        offset, dm = _offset(offset), _degree_minutes(low, high)
        if not -10 <= offset <= 10 or not -3000 <= dm <= 3000 or not 0 <= steps < 255:
            return {}
        return {'routing': 'heating' if heat_route else 'blocked', 'activity': activity,
                'permission': 'on' if permitted else 'off', 'offset': offset, 'degree_minutes': dm}

    def readback(self, actuator):
        try:
            with self._connect() as bus:
                if actuator == 'degree_minutes':
                    return _degree_minutes(*self._read(bus.read_holding_registers, DEGREE_MINUTES, 2))
                if actuator == 'offset':
                    return _offset(*self._read(bus.read_holding_registers, OFFSET))
        except (OSError, ModbusException, ValueError):
            return None
        return None

    def write(self, actuator, value):
        if type(value) is not int:
            return False
        if actuator == 'offset' and -10 <= value <= 10:
            register, words = OFFSET, [value & 0xffff]
        elif actuator == 'degree_minutes' and (value in (0, 100) or -500 <= value <= -30):
            # S-series TCP reads low word first and writes high word first.
            raw = value * 10 & 0xffffffff
            register, words = DEGREE_MINUTES, [raw >> 16, raw & 0xffff]
        else:
            return False
        try:
            with self._connect() as bus:
                return not bus.write_registers(register, words, device_id=self.unit).isError()
        except (OSError, ModbusException):
            return False
