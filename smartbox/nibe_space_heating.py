"""Opt-in NIBE space-heating scheduling with scoped feedback and writes."""
from datetime import datetime
import math


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def observation(states, entity, now, max_age):
    row = states.get(entity, {})
    try:
        reported = datetime.fromisoformat(row.get('last_reported') or row['last_updated'])
        if reported.utcoffset() is None:
            return None
        stamp = reported.timestamp()
        value = row['state']
        if value in ('unknown', 'unavailable', '') or not 0 <= now - stamp <= max_age:
            return None
        return value, stamp
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def number(sample):
    try:
        value = float(sample[0])
        return value if math.isfinite(value) else None
    except (TypeError, ValueError, IndexError):
        return None


class Control:
    def __init__(self, config, *, load, save):
        self.cfg = config if isinstance(config, dict) else {}
        self.load = load
        self.save = save
        self.pending = None
        self.readback_seen = False
        self.last_report = None
        self.failed = False
        if self.cfg.get('transport') == 'modbus':
            from drivers.nibe_space_modbus import SpaceModbus
            self.modbus = SpaceModbus(self.cfg.get('modbus'))
        else:
            self.modbus = None

    @property
    def enabled(self):
        return self.cfg.get('enabled') is True

    @property
    def owns_offset(self):
        return (self.enabled and self.cfg.get('baseline_control') == 'heating_offset'
                and self.cfg.get('offset_verified') is True
                and self.cfg.get('live_control_confirmed') is True
                and self.cfg.get('exclusive_owner_confirmed') is True)

    @property
    def owns_room_control(self):
        return self.owns_offset or (
            self.enabled and self.modbus is not None
            and self.cfg.get('degree_minutes_enabled') is True
            and self.cfg.get('degree_minutes_verified') is True
            and self.cfg.get('live_control_confirmed') is True
            and self.cfg.get('exclusive_owner_confirmed') is True)

    def tick(self, states, *, now, price, indoor, target, shadow, heat_allowed,
             hot_water_busy, start_allowed, write, plan_price_high=None, plan_indoor_min=None,
             hot_water_start_pending=False):
        if not self.enabled:
            return 'disabled'
        if self.failed:
            return 'locked_after_unconfirmed_write'
        c = self.cfg
        age = c.get('max_sample_age_s', 120)
        if not finite(age) or not 15 <= age <= 180:
            return 'invalid_config'
        profile = c.get('verification')
        if profile not in ('immersion_only', 'compressor'):
            return 'invalid_config'
        if self.modbus:
            if not self.modbus.valid:
                return 'invalid_config'
            values = self.modbus.read(profile)
            sample = lambda entity: (values[entity], now) if entity in values else None
            entities = ('routing', 'activity', 'permission')
            heat_route, permission_on = 'heating', 'on'
            dm_entity, offset_entity = 'degree_minutes', 'offset'
            write = self.modbus.write
        elif c.get('transport', 'home_assistant') == 'home_assistant':
            roles = ('routing_entity', 'activity_entity', 'permission_entity')
            entities = [c.get(role) for role in roles]
            if any(not isinstance(entity, str) or '.' not in entity for entity in entities) or len(set(entities)) != 3:
                return 'invalid_config'
            sample = lambda entity: observation(states, entity, now, age)
            heat_route, permission_on = c.get('heating_route'), c.get('permission_on_state', 'on')
            dm_entity, offset_entity = c.get('degree_minutes_entity', ''), c.get('offset_entity', '')
        else:
            return 'invalid_config'
        route, activity, permission = (sample(entity) for entity in entities)
        raw_activity = number(activity)
        if profile == 'immersion_only':
            active = raw_activity > 0 if raw_activity is not None and raw_activity >= 0 else None
        elif profile == 'compressor':
            active = ({'on': True, 'off': False}.get(activity[0]) if activity else None)
            if active is None and raw_activity is not None and raw_activity >= 0:
                active = raw_activity > 0
        if not route or not isinstance(heat_route, str) or active is None:
            heating = None
        elif route[0] == heat_route:
            heating = active
        else:
            heating = None
        dm = sample(dm_entity)
        if self.pending:
            field, entity, expected, want_heat, started, deadline = self.pending
            readback = sample(entity)
            confirmed = readback and readback[1] > started and number(readback) == expected
            self.readback_seen = self.readback_seen or bool(confirmed)
            response = want_heat is None or (heating is want_heat and activity[1] > started and route[1] > started)
            if self.readback_seen and response:
                self.save({'at': started, 'pending': False})
                self.pending = None
                return f'{field}_confirmed'
            if now >= deadline:
                self.failed = True
                self.pending = None
                return f'{field}_unconfirmed'
            return f'{field}_awaiting_response' if self.readback_seen else f'{field}_awaiting_readback'
        if not heat_allowed or hot_water_busy or not permission or permission[0] != permission_on:
            return 'heat_or_hot_water_blocked'
        planner_price = c.get('price_source') == 'planner'
        if (heating is None or not all(finite(v) for v in (indoor, target))
                or (not planner_price and not finite(price))):
            return 'inputs_unavailable'

        field, entity, value, want_heat = 'offset', offset_entity, None, None
        refreshing_stop = False
        if c.get('degree_minutes_enabled') is True:
            low, high = c.get('cheap_price'), c.get('peak_price')
            early_start = c.get('early_start_enabled') is True
            if planner_price:
                pricey = plan_price_high is True
                minimum = plan_indoor_min
                if early_start and (not finite(price) or not finite(low)):
                    return 'invalid_config'
            else:
                if not all(finite(v) for v in (low, high)) or not low < high:
                    return 'invalid_config'
                pricey = price >= high
                minimum = c.get('min_indoor_c')
            dm_value = number(dm)
            if not finite(minimum) or not 5 <= minimum <= 30:
                return 'invalid_config'
            start = c.get('start_degree_minutes')
            stop = c.get('stop_degree_minutes', 0)
            refresh = c.get('stop_refresh_degree_minutes')
            if type(stop) is not int or stop not in (0, 100):
                return 'invalid_config'
            if (early_start or refresh is not None) and (type(start) is not int or not -500 <= start <= -30):
                return 'invalid_config'
            if refresh is not None and (type(refresh) is not int or not start < refresh < 0 or stop != 100):
                return 'invalid_config'
            refreshing_stop = not heating and refresh is not None and dm_value is not None and dm_value <= refresh
            above_target = indoor > target if planner_price else indoor >= target
            if ((heating or refreshing_stop) and pricey and above_target and indoor >= minimum
                    and dm_value is not None and dm_value < stop):
                field, entity, value, want_heat = 'degree_minutes', dm_entity, stop, False
            elif (early_start and not heating and price <= low and start_allowed
                  and minimum <= indoor < target and dm_value is not None and start < dm_value <= 0):
                field, entity, value, want_heat = 'degree_minutes', dm_entity, start, True
        if value is None and c.get('baseline_control') == 'heating_offset':
            base = c.get('base_offset')
            band = c.get('comfort_band_c', 0.5)
            if type(base) is not int or not -10 <= base <= 10 or not finite(band) or not 0.2 <= band <= 2:
                return 'invalid_config'
            offset = number(sample(offset_entity))
            if offset is None:
                return 'inputs_unavailable'
            low_offset, high_offset = max(-10, base - 1), min(10, base + 1)
            if offset not in range(low_offset, high_offset + 1):
                return 'offset_outside_owned_band'
            wanted = high_offset if indoor < target - band else low_offset if indoor > target + band else base
            if wanted != offset:
                value = wanted
        if hot_water_start_pending and not (field == 'degree_minutes' and want_heat is False and heating):
            return 'heat_or_hot_water_blocked'
        if value is None:
            return 'no_intervention'
        if not self.modbus and (not isinstance(entity, str) or not entity.startswith('number.')):
            return 'invalid_config'
        if entity in entities or (field == 'degree_minutes' and entity == offset_entity):
            return 'invalid_config'
        if shadow or c.get('live_control_confirmed') is not True or c.get('exclusive_owner_confirmed') is not True:
            return f'monitor_would_write_{field}={value}'
        previous = self.load()
        if previous is not None:
            if not isinstance(previous, dict) or not finite(previous.get('at')) or previous['at'] > now:
                return 'invalid_command_history'
            if previous.get('pending') is not False:
                return 'locked_after_unconfirmed_write'
            cooldown = 3600 if field == 'offset' else 300 if refreshing_stop and want_heat is False else 1800
            if now - previous['at'] < cooldown:
                return 'cooldown'
        if field == 'degree_minutes' and c.get('degree_minutes_verified') is not True:
            return 'degree_minutes_unqualified'
        if field == 'offset' and c.get('offset_verified') is not True:
            return 'offset_unqualified'
        # Record before transport. An ambiguous write latches until an operator
        # investigates. A restart retains the cooldown from the same intent.
        self.save({'at': now, 'pending': True})
        self.readback_seen = False
        self.pending = (field, entity, value, want_heat, now, now + 300)
        accepted = write(entity, value)
        if self.modbus:
            # The accumulator can change again before the next control tick.
            # A fresh register match still requires separate equipment feedback.
            self.readback_seen = self.modbus.readback(entity) == value
        return f'{field}_sent' if accepted else f'{field}_transport_unconfirmed'
