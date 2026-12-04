"""Explicit nonessential plug price policy. No discovery enrollment.

A configured power sensor can report standby. ``standby_off: true`` may switch
that plug off. Otherwise the reading never switches the plug.

While EnergyWizard itself holds a plug off, the last finite watts read while it
was on estimate energy and money not used. The estimate never switches a plug.
"""
from datetime import datetime
import math
import re


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def watts(snapshot):
    """Power sensor state in watts. kW is converted. Other units and words are unknown."""
    if not isinstance(snapshot,dict):return None
    raw=snapshot.get('state')
    if isinstance(raw,bool):return None
    try:value=float(raw)
    except (TypeError,ValueError):return None
    if not math.isfinite(value) or value<0:return None
    attributes=snapshot.get('attributes')
    unit=str(attributes.get('unit_of_measurement') or 'W').strip() if isinstance(attributes,dict) else 'W'
    if unit=='W':return value
    if unit=='kW':return value*1000
    return None


AVOID_GAP_S = 180
AVOID_LOG_KWH = 0.1


def policy_price(spot,strategy,at,transform):
    if not finite(spot) or not isinstance(strategy,dict) or strategy.get('price_fallback') is not False:return None
    price=transform(spot,at)
    return price if finite(price) else None


class Controller:
    def __init__(self,config):
        self.devices=[];self.state={};self.standby={};self.avoided={}
        if not isinstance(config,dict) or config.get('enabled') is not True:return
        devices=config.get('devices',[])
        if not isinstance(devices,list) or len(devices)>32:raise ValueError('At most 32 smart plugs supported')
        seen=set()
        for item in devices:
            if not isinstance(item,dict):raise ValueError('Invalid smart plug entry')
            if item.get('enabled') is not True or item.get('nonessential') is not True or item.get('always_on',False) is not False:continue
            entity=item.get('switch','')
            high=item.get('off_above');low=item.get('restore_below')
            on=item.get('min_on_minutes',15);off=item.get('min_off_minutes',15)
            if (not isinstance(entity,str) or not re.fullmatch(r'switch\.[a-z0-9_]+',entity)
                    or entity in seen or not all(finite(v) for v in (high,low,on,off))
                    or low>=high or not 5<=on<=1440 or not 5<=off<=1440):
                raise ValueError('Invalid smart plug thresholds, dwell or switch')
            standby_off=item.get('standby_off',False)
            if standby_off is not True and standby_off is not False:
                raise ValueError('Invalid smart plug power sensor or standby limits')
            sensor=item.get('power')
            standby_w=item.get('standby_below_w',5);standby_m=item.get('standby_minutes',30)
            if sensor is not None or 'standby_below_w' in item or 'standby_minutes' in item or standby_off is True:
                if (not isinstance(sensor,str) or not re.fullmatch(r'sensor\.[a-z0-9_]+',sensor)
                        or not finite(standby_w) or not finite(standby_m)
                        or not 0<standby_w<=100 or not 5<=standby_m<=1440):
                    raise ValueError('Invalid smart plug power sensor or standby limits')
            else:
                sensor=None
            seen.add(entity)
            self.devices.append(dict(entity=entity,high=high,low=low,on_s=on*60,off_s=off*60,
                                     power=sensor,standby_w=standby_w,standby_s=standby_m*60,
                                     standby_off=standby_off))

    @staticmethod
    def identity(snapshot):
        if not isinstance(snapshot,dict) or snapshot.get('state') not in ('on','off'):return None
        context=snapshot.get('context')
        if not isinstance(context,dict):return None
        context=context.get('id')
        changed=snapshot.get('last_changed')
        if not isinstance(context,str) or not context or not isinstance(changed,str):return None
        try:
            dt=datetime.fromisoformat(changed)
            if dt.utcoffset() is None:return None
        except ValueError:return None
        return snapshot['state'],context,changed

    def _note_standby(self,now,read,power,record):
        """Report an on plug that stays at or below its watt limit. Never writes."""
        if power is None or not finite(now):return
        for device in self.devices:
            sensor=device.get('power')
            if not sensor:continue
            entity=device['entity']
            try:
                identity=self.identity(read(entity))
                reading=power(sensor)
            except Exception:
                identity,reading=None,None
            if identity and identity[0]=='on' and finite(reading):
                self.avoided.setdefault(entity, {})['last_w']=reading
            low=bool(identity and identity[0]=='on' and finite(reading) and reading<=device['standby_w'])
            prev=self.standby.get(entity)
            if not low:
                self.standby.pop(entity,None)
                continue
            since=prev['since'] if prev and now>=prev['since'] else now
            noted=bool(prev and prev.get('noted') and prev['since']==since)
            if not noted and now-since>=device['standby_s'] and record:
                try:record(entity,f'standby about {reading:.0f} W')
                except Exception:noted=False
                else:noted=True
            self.standby[entity]={'since':since,'noted':noted}

    def _drop_avoided_cursor(self, entity):
        slot=self.avoided.get(entity)
        if slot:slot.pop('at', None)

    def _accrue(self, entity, now, price):
        """Add estimated kWh and money for an owned off. A long gap is not backfilled."""
        slot=self.avoided.get(entity)
        if not slot or not finite(slot.get('last_w')) or not finite(now):
            self._drop_avoided_cursor(entity)
            return
        if not finite(price):
            slot['at']=now
            return
        at=slot.get('at')
        if not finite(at) or now<at or now-at>AVOID_GAP_S:
            slot['at']=now
            return
        kwh=slot['last_w']/1000.0*(now-at)/3600.0
        slot['kwh']=float(slot.get('kwh') or 0)+kwh
        slot['money']=float(slot.get('money') or 0)+kwh*price
        slot['at']=now

    def _skip_avoided(self, now):
        """A missing price moves the cursor forward and adds nothing."""
        if not finite(now):return
        for entity, previous in list(self.state.items()):
            identity=previous.get('identity') if isinstance(previous, dict) else None
            if (previous and previous.get('owned') and not previous.get('paused')
                    and isinstance(identity, tuple) and identity and identity[0]=='off'):
                slot=self.avoided.get(entity)
                if slot:slot['at']=now
            else:
                self._drop_avoided_cursor(entity)

    def tick(self,price,now,read,write,shadow=False,cut=(),power=None,record=None):
        """read is a fresh HA GET; write returns the changed state, never an ACK.

        Missing evidence, manual changes and ambiguous writes suspend that device
        until restart. Ownership is never restored from disk or inferred from off.
        ``cut`` names plugs presence wants off. A missing price never writes.
        Standby is a log line unless standby_off is set. Shadow mode never writes.
        A plug switched off for standby stays off when the price falls. A presence off
        is switched back on once presence no longer wants it off and the price is not high.
        Avoided energy is an estimate from the last on-reading. It never writes.
        """
        self._note_standby(now,read,power,record)
        if shadow:
            self.state.clear()
            for entity in list(self.avoided):
                self._drop_avoided_cursor(entity)
            return
        if not finite(price) or not finite(now):
            self._skip_avoided(now)
            return
        cutting=set(cut)
        for device in self.devices:
            entity=device['entity']
            previous=self.state.get(entity)
            if previous and previous.get('paused'):
                self._drop_avoided_cursor(entity)
                continue
            try:identity=self.identity(read(entity))
            except Exception:identity=None
            if identity and datetime.fromisoformat(identity[2]).timestamp()>now+5:identity=None
            if identity is None:
                if previous:self.state[entity]={'paused':True}
                self._drop_avoided_cursor(entity)
                continue
            if previous is None:
                self.state[entity]={'identity':identity,'since':now,'owned':False}
                self._drop_avoided_cursor(entity)
                continue
            if identity!=previous['identity'] or now<previous['since']:
                self.state[entity]={'paused':True}
                self._drop_avoided_cursor(entity)
                continue
            if previous.get('owned') and identity[0]=='off':
                self._accrue(entity, now, price)
            else:
                self._drop_avoided_cursor(entity)
            turn_on=None
            reason=None
            if identity[0]=='on' and entity in cutting and now-previous['since']>=device['on_s']:
                turn_on=False
                reason='presence'
            elif identity[0]=='on' and price>device['high'] and now-previous['since']>=device['on_s']:
                turn_on=False
                reason='price'
            held=self.standby.get(entity)
            if (reason!='presence' and device.get('standby_off') and identity[0]=='on' and held and now>=held['since']
                    and now-held['since']>=device['standby_s'] and now-previous['since']>=device['on_s']):
                turn_on=False
                reason='standby'
            elif (turn_on is None and identity[0]=='off' and previous.get('owned') and previous.get('reason')=='presence'
                  and entity not in cutting and price<=device['high']
                  and now-previous['since']>=device['off_s']):
                turn_on=True
            elif (turn_on is None and identity[0]=='off' and previous.get('owned')
                  and previous.get('reason') not in ('standby','presence') and entity not in cutting
                  and price<device['low']
                  and now-previous['since']>=device['off_s']):
                turn_on=True
            if turn_on is None:continue
            # A failed/ambiguous transport may have changed the relay. Do not
            # retry it or infer restoration authority from the next observation.
            self.state[entity]={'paused':True}
            self._drop_avoided_cursor(entity)
            try:changed=self.identity(write(entity,turn_on))
            except Exception:continue
            expected='on' if turn_on else 'off'
            if changed and changed[0]==expected and changed[1]!=identity[1]:
                nxt={'identity':changed,'since':now,'owned':not turn_on}
                if reason and not turn_on:
                    nxt['reason']=reason
                    self.avoided.setdefault(entity, {})['at']=now
                self.state[entity]=nxt


def run(controller,price,now,cut=()):
    """Isolated opt-in adapter; shares the existing HA TLS/auth/shadow safeguards."""
    if not controller.devices:return
    import homeassistant as ha
    import shadow
    def read(entity):
        response=ha.requests.get(f'{ha._BASE}/states/{entity}',headers=ha._HEADERS,timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        snapshot=response.json()
        return snapshot if isinstance(snapshot,dict) and snapshot.get('entity_id')==entity else None
    def write(entity,on):
        response=ha.requests.post(f"{ha._BASE}/services/switch/turn_{'on' if on else 'off'}",
            headers=ha._HEADERS,json={'entity_id':entity},timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        changed=response.json()
        if not isinstance(changed,list):return None
        return next((s for s in changed if isinstance(s,dict) and s.get('entity_id')==entity),None)
    def read_power(entity):
        response=ha.requests.get(f'{ha._BASE}/states/{entity}',headers=ha._HEADERS,timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        snapshot=response.json()
        return watts(snapshot) if isinstance(snapshot,dict) and snapshot.get('entity_id')==entity else None
    def record(entity,detail):
        print(f'Smart plug {entity}: {detail}')
    powered=any(device.get('power') for device in controller.devices)
    before={entity:dict(state) for entity,state in controller.state.items()}
    controller.tick(price,now,read,write,shadow=shadow.active(),cut=cut,
                    power=read_power if powered else None,record=record if powered else None)
    for entity,state in controller.state.items():
        if state.get('paused') and not before.get(entity,{}).get('paused'):
            print(f'Smart plug {entity}: suspended until restart; state or command ownership is uncertain')
        elif state.get('identity')!=before.get(entity,{}).get('identity'):
            observed=state.get('identity',('unknown',))[0]
            why=f" for {state['reason']}" if state.get('reason') else ''
            print(f"Smart plug {entity}: observed {observed}{why}")
    for entity, shown, money in avoided_notes(controller):
        print(f'Smart plug {entity}: avoided about {shown:.2f} kWh, about {money:.2f}')


def avoided_notes(controller):
    """Log lines once avoided energy has grown by ``AVOID_LOG_KWH``. Totals stay put."""
    notes=[]
    for entity, slot in controller.avoided.items():
        shown=float(slot.get('kwh') or 0)
        printed=float(slot.get('printed') or 0)
        if shown-printed+1e-12>=AVOID_LOG_KWH:
            notes.append((entity, shown, float(slot.get('money') or 0)))
            slot['printed']=shown
    return notes
