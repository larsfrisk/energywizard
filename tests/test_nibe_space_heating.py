from datetime import datetime, timezone

import nibe_space_heating as heating
import pytest


NOW = 1800000000


def controller(**options):
    journal = []
    config = dict(enabled=True, degree_minutes_enabled=True, verification='immersion_only',
                  routing_entity='sensor.route', heating_route='space', activity_entity='sensor.stage',
                  permission_entity='binary_sensor.heat_allowed', degree_minutes_entity='number.dm',
                  cheap_price=1, peak_price=3, min_indoor_c=19, live_control_confirmed=True,
                  exclusive_owner_confirmed=True, degree_minutes_verified=True)
    control = heating.Control(dict(config, **options), load=lambda: journal[-1] if journal else None,
                              save=journal.append)
    return control, journal


def tick(control, calls, *, now=NOW, stage='2', dm='-40', offset='0', route='space', permission='on', stale=False, **changes):
    stamp = datetime.fromtimestamp(now - (200 if stale else 1), timezone.utc).isoformat()
    states = {key: {'state': value, 'last_reported': stamp} for key, value in {
        'sensor.route': route, 'sensor.stage': stage, 'binary_sensor.heat_allowed': permission,
        'number.dm': dm, 'number.offset': offset,
    }.items()}
    options = dict(price=4, indoor=21, target=20, shadow=False, heat_allowed=True,
                   hot_water_busy=False, start_allowed=True)
    return control.tick(states, now=now, write=lambda *args: not calls.append(args), **(options | changes))


def test_stop_tracks_readback_and_physical_delivery_separately():
    control, journal = controller()
    calls = []
    assert tick(control, calls) == 'degree_minutes_sent'
    assert journal[-1] == {'at': NOW, 'pending': True}
    assert tick(control, calls, now=NOW + 20, dm='0') == 'degree_minutes_awaiting_response'
    assert tick(control, calls, now=NOW + 30, dm='-1', stage='0') == 'degree_minutes_confirmed'
    assert journal[-1] == {'at': NOW, 'pending': False}
    assert tick(control, calls, now=NOW + 60) == 'cooldown'
    assert calls == [('number.dm', 0)]


def test_manual_off_hot_water_shadow_and_stale_feedback():
    control, _ = controller()
    calls = []
    for options in ({'heat_allowed': False}, {'permission': 'off'}, {'hot_water_busy': True},
                    {'route': 'water'}, {'stale': True}):
        assert tick(control, calls, **options) in ('heat_or_hot_water_blocked', 'inputs_unavailable')
    assert tick(control, calls, shadow=True) == 'monitor_would_write_degree_minutes=0'
    assert calls == []


def test_early_start_requires_headroom_and_unconfirmed_latches_on_restart():
    control, journal = controller(early_start_enabled=True, start_degree_minutes=-70)
    calls = []
    options = dict(price=0.5, indoor=19.5, stage='0')
    assert tick(control, calls, hot_water_start_pending=True, **options) == 'heat_or_hot_water_blocked'
    assert tick(control, calls, start_allowed=False, **options) == 'no_intervention'
    assert tick(control, calls, **options) == 'degree_minutes_sent'
    assert tick(control, calls, now=NOW + 301, **options) == 'degree_minutes_unconfirmed'
    rebooted = heating.Control(control.cfg, load=lambda: journal[-1], save=journal.append)
    assert tick(rebooted, calls, now=NOW + 3601, **options) == 'locked_after_unconfirmed_write'
    assert calls == [('number.dm', -70)]


def test_pending_hot_water_start_allows_stop_for_confirmed_space_heating():
    control, _ = controller(price_source='planner', stop_degree_minutes=100)
    calls = []
    assert tick(control, calls, hot_water_start_pending=True, route='water',
                plan_price_high=True, plan_indoor_min=19) == 'inputs_unavailable'
    assert tick(control, calls, hot_water_start_pending=True, plan_price_high=True,
                plan_indoor_min=19) == 'degree_minutes_sent'
    assert calls == [('number.dm', 100)]


def test_offset_and_compressor_profiles_are_separately_opted_in():
    control, _ = controller(verification='compressor', baseline_control='heating_offset',
                            offset_entity='number.offset', base_offset=0, offset_verified=True,
                            degree_minutes_enabled=False)
    calls = []
    assert control.owns_offset
    assert tick(control, calls, stage='off', indoor=19) == 'offset_sent'
    assert calls == [('number.offset', 1)]
    monitor, _ = controller(baseline_control='heating_offset', live_control_confirmed=False)
    assert not monitor.owns_offset


def test_ambiguous_ha_timeout_does_not_send_again(monkeypatch):
    import homeassistant
    calls = []

    def timeout(*args, **kwargs):
        calls.append(kwargs['json'])
        raise homeassistant.requests.Timeout()

    monkeypatch.setattr(homeassistant.requests, 'post', timeout)
    assert not homeassistant.set_number_once('number.dm', -70)
    assert calls == [{'entity_id': 'number.dm', 'value': '-70'}]


def test_modbus_is_the_only_feedback_and_command_transport_when_selected():
    control, journal = controller(transport='modbus', modbus={'host': 'pump.local'},
                                  baseline_control='heating_offset', base_offset=-7, offset_verified=True)
    native = {'routing': 'heating', 'activity': 1, 'permission': 'on', 'offset': -7, 'degree_minutes': -40}
    writes, ha_calls = [], []
    control.modbus.read = lambda profile: native
    control.modbus.write = lambda *args: not writes.append(args)
    control.modbus.readback = lambda actuator: native[actuator]

    assert tick(control, ha_calls, indoor=19) == 'offset_sent'
    assert writes == [('offset', -6)]
    native['offset'] = -6
    assert tick(control, ha_calls, now=NOW + 60) == 'offset_confirmed'
    assert journal[-1]['pending'] is False
    control.modbus.read = lambda profile: {}
    assert tick(control, ha_calls, now=NOW + 3601) == 'heat_or_hot_water_blocked'
    assert ha_calls == []


def test_fixed_offset_uses_minus_400_dm_and_verifies_later_physical_start():
    control, journal = controller(transport='modbus', modbus={'host': 'pump.local'},
                                  early_start_enabled=True, start_degree_minutes=-400)
    native = {'routing': 'heating', 'activity': 0, 'permission': 'on', 'offset': -7, 'degree_minutes': -380}
    writes, ha_calls = [], []
    control.modbus.read = lambda profile: native
    control.modbus.write = lambda *args: not writes.append(args)
    control.modbus.readback = lambda actuator: -400
    assert control.owns_room_control
    assert tick(control, ha_calls, price=0.5, indoor=19.2) == 'degree_minutes_sent'
    assert writes == [('degree_minutes', -400)]
    assert journal[-1]['pending'] is True
    native['degree_minutes'] = -405
    assert tick(control, ha_calls, now=NOW + 60) == 'degree_minutes_awaiting_response'
    native['activity'] = 1
    assert tick(control, ha_calls, now=NOW + 120) == 'degree_minutes_confirmed'
    assert journal[-1]['pending'] is False
    assert ha_calls == []


@pytest.mark.parametrize('stop', [0, 100])
def test_degree_minutes_stop_takes_priority_over_optional_offset(stop):
    control, _ = controller(stop_degree_minutes=stop, baseline_control='heating_offset',
                            base_offset=0, offset_entity='number.offset', offset_verified=True)
    calls = []
    assert tick(control, calls, offset='4') == 'degree_minutes_sent'
    assert calls == [('number.dm', stop)]


def test_planner_stop_refreshes_before_restart_and_ends_with_window():
    control, journal = controller(price_source='planner', cheap_price=None, peak_price=None,
        min_indoor_c=None, start_degree_minutes=-400, stop_degree_minutes=100, stop_refresh_degree_minutes=-390)
    calls = []
    high = dict(plan_price_high=True, plan_indoor_min=19)
    assert tick(control, calls, dm='-405', **high) == 'degree_minutes_sent'
    assert tick(control, calls, now=NOW + 60, stage='0', dm='100', **high) == 'degree_minutes_confirmed'
    assert tick(control, calls, now=NOW + 300, stage='0', dm='-389.9', **high) == 'no_intervention'
    assert tick(control, calls, now=NOW + 360, stage='0', dm='-390', **high) == 'degree_minutes_sent'
    assert tick(control, calls, now=NOW + 420, stage='0', dm='100', **high) == 'degree_minutes_confirmed'
    assert tick(control, calls, now=NOW + 720, stage='0', dm='-392', plan_price_high=False,
                plan_indoor_min=19) == 'no_intervention'
    assert tick(control, calls, now=NOW + 780, stage='0', dm='-393', indoor=20, **high) == 'no_intervention'
    assert tick(control, calls, now=NOW + 840, stage='0', dm='-394', hot_water_busy=True,
                **high) == 'heat_or_hot_water_blocked'
    assert calls == [('number.dm', 100), ('number.dm', 100)]
    assert journal[-1]['pending'] is False


@pytest.mark.parametrize('base,inside,cold,warm,outside', [(-10, -9, 19, 21, -11), (10, 9, 21, 19, 11)])
def test_offset_endpoints_stay_within_nibe_limits(base, inside, cold, warm, outside):
    options = dict(baseline_control='heating_offset', offset_entity='number.offset', base_offset=base,
                   offset_verified=True, degree_minutes_enabled=False)
    control, _ = controller(**options)
    calls = []
    assert tick(control, calls, offset=str(outside), indoor=cold) == 'offset_outside_owned_band'
    assert tick(control, calls, offset=str(base), indoor=warm) == 'no_intervention'
    assert tick(control, calls, offset=str(base), indoor=cold) == 'offset_sent'
    assert calls == [('number.offset', inside)]

    control, _ = controller(**options)
    assert tick(control, calls, offset=str(inside), indoor=20) == 'offset_sent'
    assert calls[-1] == ('number.offset', base)
