"""Sungrow AC007/AC011E/AC22E via TCzerny/ha-modbus-manager: discovery + the generic charger driver.

Entity names come from the template custom_components/modbus_manager/device_templates/
sungrow_ac011e_wallbox.yaml (MIT). Start/stop order follows evcc's charger/sungrow.go.
"""
from unittest.mock import patch

import pytest
import yaml

import discovery
from drivers import charger_generic
from drivers.charger_generic import normalize_status
from house_config import build_charger_drivers
from test_solax_modbus_battery import _builder


def wallbox(model='AC011E-01'):
    head = {'d': 'dev_wb', 'dn': 'Sungrow AC011E Wallbox', 'm': 'Sungrow', 'mo': model, 'a': 'Garage'}
    def e(domain, suffix, name, unit=None, state='0'):
        return {**head, 'e': f'{domain}.wb_{suffix}', 'n': 'WB ' + name, 'u': unit, 'st': state}
    return [
        e('sensor', 'device_type_code', 'Device Type Code', state=model),
        e('sensor', 'offline_charging_current', 'Offline Charging Current', 'A'),
        e('number', 'mileage_per_kwh_set', 'Mileage per kWh', 'km/kWh'),
        e('switch', 'charger_enable', 'Charger Enable', state='on'),
        e('number', 'output_current', 'Output Current', 'A', '16'),
        e('button', 'start_charging', 'Start Charging'),
        e('button', 'stop_charging', 'Stop Charging'),
        e('sensor', 'charging_status', 'Charging Status', state='Standby'),
        e('sensor', 'charging_power', 'Charging Power', 'W'),
        e('sensor', 'phase_a_charging_current', 'Phase A Charging Current', 'A'),
    ]


def inverter():
    head = {'d': 'dev_inv', 'dn': 'Sungrow SH10RT', 'm': 'Sungrow', 'mo': 'SH10RT', 'a': 'Teknik'}
    return [{**head, 'e': 'sensor.sh10rt_running_state', 'n': 'Running State', 'st': 'Run'},
            {**head, 'e': 'sensor.sh10rt_battery_level', 'n': 'Battery Level', 'u': '%', 'dc': 'battery', 'st': '50'},
            {**head, 'e': 'switch.sh10rt_export_power_limit', 'n': 'Export Power Limit', 'st': 'off'}]


EXPECTED = {'status': 'sensor.wb_charging_status', 'current_limit': 'number.wb_output_current',
            'start_button': 'button.wb_start_charging', 'stop_button': 'button.wb_stop_charging',
            'switch': 'switch.wb_charger_enable', 'power': 'sensor.wb_charging_power',
            'current_import': 'sensor.wb_phase_a_charging_current'}


@pytest.fixture(autouse=True)
def no_device_fallback(monkeypatch):
    monkeypatch.setattr(discovery, '_check_configured_heat_pump', lambda: None)


@pytest.mark.parametrize('model', ['AC011E-01', 'AC22E-01', 'AC007-00'])
def test_wallbox_is_found_with_full_contract_in_any_order(model):
    for data in (wallbox(model), list(reversed(wallbox(model)))):
        chargers = discovery.discover_house(data + inverter())['chargers']
        assert len(chargers) == 1
        assert chargers[0]['generic_suggestion'] == {'driver': 'generic', 'entities': EXPECTED}
        assert 'skuggläge' in chargers[0]['note']


def test_inverter_alone_is_not_a_charger():
    assert discovery.discover_house(inverter())['chargers'] == []


@pytest.mark.parametrize('missing', ['charging_status', 'output_current', 'start_charging', 'stop_charging'])
def test_incomplete_contract_is_not_guessed(missing):
    data = [x for x in wallbox() if not x['e'].endswith('_' + missing)]
    assert discovery.discover_house(data)['chargers'] == []


@pytest.mark.parametrize('raw, expected', [
    ('Idle', 'disconnected'), ('Standby', 'awaiting_start'), ('Charging', 'charging'),
    ('Charging suspended (pile)', 'paused'), ('Charging is suspended (pile side)', 'paused'),
    ('Charging suspended (vehicle)', 'completed'), ('Charging completed', 'completed'),
    ('Reserved', 'awaiting_start'), ('Disabled', 'offline'), ('Fault', 'offline'),
])
def test_status_words_are_usable_by_engine(raw, expected):
    assert normalize_status(raw) == expected


def _driver():
    choice = discovery.discover_house(wallbox())['chargers'][0]
    charger = {**choice, **choice['generic_suggestion']}
    cfg = yaml.safe_load(_builder()({'cars': [{'id': 'ev', 'driver': 'generic_ev', 'charger': charger}]}))
    return build_charger_drivers(cfg)['ev']


def test_start_makes_available_then_presses_start_and_stop_keeps_available():
    driver = _driver()
    with patch('drivers.charger_generic.homeassistant') as ha:
        ha.set_number.return_value = True
        ha.press_button.return_value = True
        driver.turn_on()
        assert driver.set_limit_a(10)
        driver.turn_off()
        ha.set_switch.assert_called_once_with('switch.wb_charger_enable', True)
        assert [c.args[0] for c in ha.press_button.call_args_list] == [
            'button.wb_start_charging', 'button.wb_stop_charging']
        ha.set_number.assert_called_once_with('number.wb_output_current', 10)


def test_zero_amps_every_loop_presses_stop_once(monkeypatch):
    driver = _driver()
    now = [1000.0]
    monkeypatch.setattr(charger_generic.time, 'time', lambda: now[0])
    with patch('drivers.charger_generic.homeassistant') as ha:
        ha.press_button.return_value = True
        for _ in range(5):
            driver.set_limit_a(0)
            now[0] += 30
        assert ha.press_button.call_count == 1
        now[0] += charger_generic.BUTTON_REPEAT_S
        driver.set_limit_a(0)
        assert ha.press_button.call_count == 2
        ha.set_switch.assert_not_called()
