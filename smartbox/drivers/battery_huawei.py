"""HuaweiBatteryDriver: Huawei SUN2000 + LUNA2000 (t.ex. LUNA2000-5KW-C0) via
HACS-integrationen wlcrs/huawei_solar i Home Assistant.

Clean-room: skriven från integrationens dokumenterade tjänster/entiteter och
idén att ett batteri kan hållas still med en effektgräns. Ingen kod kopierad
från FTW eller någon annan drivrutin.

Varför en egen drivrutin i stället för den generiska förinställningen:
- Tvångsladdning/-urladdning går via integrationens tjänster
  (huawei_solar.forcible_charge / forcible_discharge / stop_forcible_charge,
  effekt i W + varaktighet i minuter). Kommandot släpper av sig själv när
  varaktigheten löpt ut, så det skrivs om med keepalive (15 min av 30).
- "Håll" finns INTE som tvångskommando: 0 W i ett forcible-kommando betyder
  att tvångsläget släpps och batteriet återgår till sitt eget läge (det
  tömmer då gärna i elbilen). Håll görs i stället med integrationens
  number-entitet för högsta urladdningseffekt ("Maximum discharging power",
  storage_maximum_discharging_power): sätts den till 0 kan batteriet inte
  ladda ur, men det får fortfarande ladda från solen. "Vila" (idle) sätter
  även högsta laddningseffekt till 0.
- Effektgränserna är bestående inställningar i växelriktaren, så drivrutinen
  kommer ihåg värdet före håll/vila och återställer det vid auto/ladda/
  ladda ur. Saknas minnet (omstart mitt i håll) återställs till entitetens
  eget maxvärde. Går gränsen inte att återställa rapporteras det som fel -
  aldrig tyst kvar på 0.

Entiteter (alla valfria utom device_id för styrning):
    battery:
      driver: huawei
      entities:
        soc: sensor.batteries_state_of_capacity
        power: sensor.batteries_charge_discharge_power   # + = laddar
        min_soc: number.batteries_discharging_cutoff_capacity  # valfri
        device_id: <batteriets enhets-id i HA>
        max_discharge_power: number.batteries_maximum_discharging_power
        max_charge_power: number.batteries_maximum_charging_power

Saknas gräns-entiteterna i config letar drivrutinen upp dem bland HA:s
entiteter (namn som slutar på maximum discharging/charging power, engelska
eller svenska). Finns de inte alls i HA måste "parameter configuration"
slås på i huawei_solar-integrationen - då stöds inte håll/vila, och det
sägs rakt ut i stället för att låtsas.

EJ VERIFIERAT mot riktig hårdvara ännu (första hus: LUNA2000-5KW-C0) -
börja i skuggläge.
"""
import math
import re
import time

from drivers.host import homeassistant
from drivers.battery_generic import GenericBatteryDriver

DURATION_MIN = 30
KEEPALIVE_S = 900

# Entitetsnamn för effektgränserna i wlcrs/huawei_solar, engelska och svenska.
# Matchas mot friendly_name eller entity_id, alltid number-domänen.
_LIMIT_PATTERNS = {
    "max_discharge_power": re.compile(
        r"(maximum|maximal|högsta|max)\s+(discharging|discharge|urladdnings?)\s*(power|effekt)"
        r"|maximum_discharging_power|maximal_urladdningseffekt|högsta_urladdningseffekt", re.I),
    "max_charge_power": re.compile(
        r"(maximum|maximal|högsta|max)\s+(charging|charge|laddnings?)\s*(power|effekt)"
        r"|maximum_charging_power|maximal_laddningseffekt|högsta_laddningseffekt", re.I),
}


class HuaweiBatteryDriver(GenericBatteryDriver):
    """Huawei LUNA2000: tjänster för tvång, effektgräns 0 för håll/vila."""

    def __init__(self, capacity_kwh=None, entities=None, modes=None, power_invert=None,
                 keepalive_s=None, max_power_w=None):
        super().__init__(capacity_kwh=capacity_kwh, entities=entities, modes=modes,
                         power_invert=power_invert,
                         keepalive_s=keepalive_s or KEEPALIVE_S, max_power_w=max_power_w)
        self._device_id = (self._e.get("device_id") or self._device_from_modes() or None)
        self._saved_limits = {}      # entitet -> värde före håll/vila
        self._found_limits = {}      # nyckel -> entitet hittad i HA (cache)

    def _device_from_modes(self):
        """Befintliga configar (generiska förinställningen) har device_id i modes-tjänsterna."""
        for option in (self._modes or {}).values():
            for step in (option if isinstance(option, list) else [option]):
                if isinstance(step, dict):
                    dev = (step.get("data") or {}).get("device_id")
                    if dev:
                        return dev
        return None

    # --- effektgränser -------------------------------------------------
    def _limit_entity(self, key):
        ent = self._e.get(key)
        if ent:
            return ent
        if key in self._found_limits:
            return self._found_limits[key]
        found = None
        try:
            names = homeassistant.all_entity_names() or {}
        except Exception:
            names = {}
        hits = [eid for eid, name in names.items()
                if eid.startswith("number.") and _LIMIT_PATTERNS[key].search(f"{eid} {name or ''}")]
        # Bara entydig träff: två batteribankar/växelriktare gissas aldrig ihop.
        if len(hits) == 1:
            found = hits[0]
        self._found_limits[key] = found
        return found

    def _limit_value(self, entity):
        v = homeassistant._get_numeric_state(entity)
        return v if v is not None and math.isfinite(v) and v >= 0 else None

    def _set_limit_zero(self, key):
        entity = self._limit_entity(key)
        if not entity:
            return False
        current = self._limit_value(entity)
        if current is None:
            return False
        if current > 0 and entity not in self._saved_limits:
            self._saved_limits[entity] = current
        return bool(homeassistant.set_number(entity, 0))

    def _restore_limit(self, key):
        entity = self._limit_entity(key)
        if not entity:
            return True                      # inget att återställa
        current = self._limit_value(entity)
        if current is None:
            return False
        if current > 0:
            self._saved_limits.pop(entity, None)
            return True                      # redan återställd (eller aldrig hållen)
        target = self._saved_limits.get(entity)
        if target is None:
            top = homeassistant.get_attribute(entity, "max")
            try:
                target = float(top) if top is not None else None
            except (TypeError, ValueError):
                target = None
        if not target or target <= 0:
            print(f"❌ Huawei: {entity} står på 0 och maxvärdet är okänt - kan inte återställa effektgränsen")
            return False
        ok = bool(homeassistant.set_number(entity, target))
        if ok:
            self._saved_limits.pop(entity, None)
        return ok

    def _restore_limits(self):
        return self._restore_limit("max_discharge_power") and self._restore_limit("max_charge_power")

    # --- tjänster --------------------------------------------------------
    def _service(self, name, power_w=None):
        if not self._device_id:
            return False
        data = {"device_id": self._device_id}
        if power_w is not None:
            data["power"] = int(round(abs(power_w)))
            data["duration"] = DURATION_MIN
        return bool(homeassistant.call_service("huawei_solar", name, data))

    # --- gränssnitt ------------------------------------------------------
    def supports_control(self):
        return bool(self._device_id)

    def supported_intents(self):
        if not self._device_id:
            return set()
        intents = {"auto", "charge", "discharge"}
        if self._limit_entity("max_discharge_power"):
            intents.add("hold")
            if self._limit_entity("max_charge_power"):
                intents.add("idle")
        return intents

    def set_mode(self, mode):
        return self.apply_intent(mode) if mode in ("auto", "hold", "idle", "charge", "discharge") else False

    def apply_intent(self, intent, power_w=None, now=None, force=False):
        if intent not in self.supported_intents():
            return False
        if intent == "auto":
            ok = self._service("stop_forcible_charge") and self._restore_limits()
        elif intent == "hold":
            # Släpp tvång först, sedan urladdningsgräns 0: solen får ladda, inget laddas ur.
            ok = self._service("stop_forcible_charge") and self._set_limit_zero("max_discharge_power")
        elif intent == "idle":
            ok = (self._service("stop_forcible_charge")
                  and self._set_limit_zero("max_discharge_power")
                  and self._set_limit_zero("max_charge_power"))
        elif intent in ("charge", "discharge"):
            watts = abs(power_w) if power_w is not None else (self.max_power_w or 2500)
            ok = self._restore_limits() and self._service(f"forcible_{intent}", watts)
        else:
            return False
        if ok:
            self._last = (intent, power_w, time.time() if now is None else now)
        return bool(ok)

    def refresh(self, now=None):
        """Tvångskommandot släpper efter DURATION_MIN: skriv om det i tid.
        Håll/vila är bestående gränser och behöver ingen omskrivning."""
        if not self._last or self._last[0] not in ("charge", "discharge"):
            return False
        now = time.time() if now is None else now
        if now - self._last[2] < self._keepalive:
            return False
        return self.apply_intent(self._last[0], self._last[1], now=now)
