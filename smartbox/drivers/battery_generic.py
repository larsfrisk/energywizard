"""GenericBatteryDriver: läser/styr ett husbatteri via vad batteriets egna HA-integration
redan exponerar - samma väg Predbat (github.com/springfall2008/batpred) bevisat fungerar för
GivEnergy/Huawei/Solis/Powerwall m.fl.

Styrning (valfri): en select-entitet för läget och en mappning från EnergyWizards avsikter till
batteriets egna lägesnamn, t.ex. för SolarEdge Modbus (HA 2026.10) "Storage command mode":

    battery:
      entities:
        soc: sensor.batteri_soc
        min_soc: number.batteri_min_soc  # valfri: växelriktarens egen minsta laddnivå (%)
        power: sensor.batteri_effekt          # + = laddar
        mode_select: select.solaredge_storage_command_mode
        charge_power: number.batteri_laddeffekt          # valfri, W eller kW (läses ur entiteten)
        discharge_power: number.batteri_urladdningseffekt # valfri, W eller kW
      modes:
        auto: "Maximize self-consumption"
        hold: "Charge from solar power"
        idle: "Off"
        charge: "Charge from solar power and grid"
        discharge: "Maximize export"

Växelriktare där lägesvalet bara sparas lokalt tills en knapp trycks (t.ex. Growatt via
wills106/homeassistant-solax-modbus: "Time 1 Mode" + knappen "Time 1 Update") anger knappen
som mode_apply_button - den trycks efter varje lägesbyte:

    battery:
      entities:
        mode_select: select.growatt_time_1_mode
        mode_apply_button: button.growatt_time_1_update
      modes:
        auto: "Load First"
        hold: "Battery First"        # utan AC-laddning: tar solen, laddar inte ur
        charge: "Battery First"      # kräver att AC-laddning är påslagen i växelriktaren
        discharge: "Grid First"
    (Ställ in Time 1 till 00:00-23:59 och Aktiv en gång i HA - sedan byter EnergyWizard bara läget.)

Ett läge kan också kräva FLERA val samtidigt - då anges det som {select-entitet: alternativ}.
T.ex. Solax (Gen4-6) via wills106/homeassistant-solax-modbus:

    modes:
      auto:      {select.solax_charger_use_mode: "Self Use Mode"}
      hold:      {select.solax_charger_use_mode: "Back Up Mode"}
      idle:      {select.solax_charger_use_mode: "Manual Mode", select.solax_manual_mode_select: "Stop Charge and Discharge"}
      charge:    {select.solax_charger_use_mode: "Manual Mode", select.solax_manual_mode_select: "Force Charge"}
      discharge: {select.solax_charger_use_mode: "Manual Mode", select.solax_manual_mode_select: "Force Discharge"}

Effekt: antingen en tecknad sensor (power, + = laddar) eller två positiva (power_charge och
power_discharge, som Growatt via Solax Modbus har).

Flera banker (#1050, t.ex. två Sungrow via mkaiser-paketet): soc/power/charge_power/discharge_power
som listor i samma bankordning, bank_kwh med varje banks storlek och alla bankernas selectar i varje
läge under modes. Effekten fördelas efter bank_kwh (lika utan), kapad mot varje entitets eget max,
effekterna skrivs före lägena och en delvis misslyckad skrivning rullar tillbaka alla banker till auto.

Batterier där fjärrstyrningen först måste slås på med en brytare (Sigenergy: "Remote EMS", TypQxQ/Sigenergy-Local-Modbus)
anger brytaren som enable_switch. EnergyWizard slår på den EN gång, väntar tills HA visar att den står på (högst
enable_wait_s, standard 30 s, ingen omskrivning) och väljer först då läge. En fast väntetid är ingen bekräftelse:
står den inte på i tid ändras inget läge och det syns som ett fel. EJ VERIFIERAT mot en riktig Sigenergy:

    battery:
      entities:
        soc: sensor.sigen_plant_battery_state_of_charge
        mode_select: select.sigen_plant_remote_ems_control_mode
        enable_switch: switch.sigen_plant_remote_ems_controlled_by_home_assistant
      modes:
        auto: "Maximum Self Consumption"
        charge: "Command Charging (Grid First)"
        discharge: "Command Discharging (ESS First)"

Lägesnamnen ovan är EXEMPEL - skriv exakt de alternativ din egen select-entitet visar i
Home Assistant (Utvecklarverktyg -> Tillstånd -> entiteten -> attributet options).
Bara de avsikter som finns under modes: används.
"""
import math
import time

from drivers.host import homeassistant
from drivers.battery import BatteryDriver, INTENTS

SOLIS_RC_CHARGE = "Solis RC Force Battery Charge"
KEEPALIVE_INTENTS = ("charge", "discharge", "hold")
SLOT_WINDOW_MIN = 30           # {slot_start}..{slot_end}: nuvarande kvart och nästa, så att en omskrivning var 5-10 min aldrig lämnar glapp


def _fill_slot_times(data: dict, now=None) -> dict:
    """Tjänster som tar ett tidsfönster (Emaldos set_slot_range: start_time/end_time som HH:MM) får {slot_start} = början av
    nuvarande kvart och {slot_end} = SLOT_WINDOW_MIN minuter senare, i husets tidszon. Tystnar EnergyWizard tar batteriet
    sitt eget schema när fönstret löpt ut. Andra värden lämnas orörda."""
    if not any(isinstance(v, str) and "{slot_" in v for v in data.values()):
        return data
    from datetime import datetime, timedelta
    from drivers.host import nordpool
    now = now or datetime.now(nordpool.price_timezone())
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    end = start + timedelta(minutes=SLOT_WINDOW_MIN)
    rep = {"{slot_start}": start.strftime("%H:%M"), "{slot_end}": end.strftime("%H:%M")}
    out = {}
    for k, v in data.items():
        if isinstance(v, str):
            for a, b in rep.items():
                v = v.replace(a, b)
        out[k] = v
    return out


class GenericBatteryDriver(BatteryDriver):
    """Default för batterier utan egen drivrutin. Alla entiteter valfria - supports_control()
    är bara True om en mode_select-entitet OCH minst en lägesmappning finns."""
    def __init__(self, capacity_kwh: float | None = None, entities: dict | None = None, modes: dict | None = None,
                 power_invert: bool | None = None, keepalive_s: float | None = None, max_power_w: float | None = None):
        self.capacity_kwh = capacity_kwh
        self.max_power_w = max_power_w
        # battery.keepalive_s: växelriktare vars tvångsladdning släpper efter en tidsgräns (Solis RC Timeout,
        # standard 5 min) får kommandot omskrivet så här ofta medan det laddar/laddar ur. Dör EnergyWizard
        # släpper växelriktaren själv - det är det säkra hållet.
        self._keepalive = float(keepalive_s) if keepalive_s else None
        self._last = None                       # (avsikt, effekt, tid) för senaste lyckade skrivning
        # battery.power_invert: true om sensorn visar + vid URladdning. Saknas den i house_config.yaml gäller valet
        # "Vänd tecknet" i webben (ew_settings battery_power_invert, #166) - läses vid varje avläsning, ingen omstart.
        self._invert_cfg = power_invert
        self._e = entities or {}
        self._modes = {k: v for k, v in (modes or {}).items() if k in INTENTS and v}
        # Solis RC (Pho3niX90/solis_modbus): välj läget FÖRST och skriv effekten SEDAN. Integrationen skriver om
        # effekt/timeout ur sin registercache direkt efter lägesvalet (companion_writes, solis #352/#534); skrivs
        # effekten före läget ligger den nya effekten fortfarande i skrivkön och cachens gamla värde skriver över den.
        # Håll = tvångsladdning med 0 W (batteriet varken laddar eller laddar ur, huset tar nätet) - utan det föll
        # "håll" tillbaka till "auto" och batteriet tömdes i elbilen. Gäller även befintliga configs (läses ur lägena).
        self._rc_select = self._solis_rc_select(self._modes)
        if self._rc_select and "hold" not in self._modes and self._e.get("charge_power"):
            self._modes["hold"] = {self._rc_select: SOLIS_RC_CHARGE}

    @staticmethod
    def _solis_rc_select(modes: dict) -> str | None:
        charge = modes.get("charge")
        if isinstance(charge, dict) and len(charge) == 1:
            entity, option = next(iter(charge.items()))
            if option == SOLIS_RC_CHARGE:
                return entity
        return None

    @staticmethod
    def _as_list(v):
        return [x for x in v if x] if isinstance(v, (list, tuple)) else ([v] if v else [])

    def _soc(self):
        """Laddnivå. Flera batteribankar (t.ex. två växelriktare med var sitt batteri, issue #86): soc är en lista,
        och nivån vägs efter bankarnas storlek (bank_kwh, samma ordning) - utan storlekar lika vikt."""
        ents = self._as_list(self._e.get("soc"))
        if len(ents) <= 1:
            return homeassistant._get_numeric_state(ents[0]) if ents else None
        kwh = self._e.get("bank_kwh") or []
        vals = []
        for i, e in enumerate(ents):
            v = homeassistant._get_numeric_state(e)
            if v is None:
                # En bank som inte svarar gör den gemensamma laddnivån
                # okänd - ett medelvärde över resten ljuger om energin.
                return None
            w = float(kwh[i]) if i < len(kwh) and kwh[i] else 1.0
            vals.append((v, w))
        if not vals:
            return None
        return round(sum(v * w for v, w in vals) / sum(w for _, w in vals), 1)

    def _min_soc(self):
        """Växelriktarens egen minsta laddnivå (%) ur entities.min_soc, om integrationen
        exponerar den (t.ex. reserv-/min-SoC-inställningen). Flera banker: den högsta
        gränsen binder först. Saknas entiteten är gränsen okänd (None), aldrig gissad."""
        vals = [homeassistant._get_numeric_state(e) for e in self._as_list(self._e.get("min_soc"))]
        if any(v is None or not math.isfinite(v) or not 0 <= v < 100 for v in vals):
            return None          # en banks okända golv är inte de andras golv
        return max(vals) if vals else None

    def _sum(self, key):
        ents = self._as_list(self._e.get(key))
        read = homeassistant.get_power_w if key.startswith("power") else homeassistant._get_numeric_state
        vals = [read(e) for e in ents]
        if not vals or any(v is None for v in vals):
            return None          # delsumma av flera banker är ingen total
        return sum(vals)

    def _soc_evidence(self, soc):
        """Date the same configured SOC aggregate, conservatively requiring every bank."""
        from datetime import datetime
        stamps, values, sources = [], [], []
        weights = self._e.get("bank_kwh") or []
        try:
            for i, entity in enumerate(self._as_list(self._e.get("soc"))):
                raw = homeassistant._states_cache.get(entity) or {}
                value = float(raw.get("state"))
                if not math.isfinite(value) or not 0 <= value <= 100:
                    return None, None
                field = "last_reported" if raw.get("last_reported") else "last_updated"
                stamp = datetime.fromisoformat(raw[field].replace("Z", "+00:00"))
                if stamp.utcoffset() is None:
                    return None, None
                stamps.append(stamp.timestamp())
                sources.append("ha_reported" if field == "last_reported" else "ha_updated")
                weight = float(weights[i]) if i < len(weights) and weights[i] else 1.0
                if not math.isfinite(weight) or weight <= 0:
                    return None, None
                values.append((value, weight))
            if not values:
                return None, None
            observed = values[0][0] if len(values) == 1 else round(sum(v * w for v, w in values) / sum(w for _, w in values), 1)
            if observed != soc:
                return None, None
            return min(stamps), "ha_updated" if "ha_updated" in sources else "ha_reported"
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            return None, None

    @property
    def _invert(self) -> bool:
        if self._invert_cfg is not None:
            return bool(self._invert_cfg)
        try:
            from drivers.host import ew_settings
            return bool(ew_settings.get("battery_power_invert", False))
        except Exception:
            return False

    def read_state(self) -> dict:
        mode_e = self._e.get("mode_select")
        soc = self._soc()
        soc_sample_at, soc_source = self._soc_evidence(soc)
        power = self._sum("power")
        keys = ("power",)
        if power is not None and self._invert:
            power = -power
        if power is None and (self._e.get("power_charge") or self._e.get("power_discharge")):
            keys = ("power_charge", "power_discharge")
            pc = self._sum("power_charge") if self._e.get("power_charge") else 0.0
            pd = self._sum("power_discharge") if self._e.get("power_discharge") else 0.0
            # Konfigurerad men tyst sida = okänd effekt, inte 0 W.
            power = None if pc is None or pd is None else pc - pd
        # Source timestamps, not cache-read time: constant/stale HA values must not
        # become fresh command evidence merely because this method was called.
        stamps = []
        try:
            from datetime import datetime
            for key in keys:
                for entity in self._as_list(self._e.get(key)):
                    raw = homeassistant._states_cache.get(entity) or {}
                    if not math.isfinite(float(raw.get("state"))):
                        raise ValueError("Missing source measurement")
                    value = raw.get("last_reported") or raw.get("last_updated")
                    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                    if stamp.utcoffset() is None:
                        raise ValueError("Missing source timestamp offset")
                    stamps.append(stamp.timestamp())
            power_sample_at = min(stamps) if stamps else None
        except (ValueError, TypeError, AttributeError):
            power_sample_at = None
        return {
            "soc_pct": soc,
            "min_soc_pct": self._min_soc(),
            "soc_sample_at": soc_sample_at,
            "soc_source": soc_source,
            "power_w": power,
            "power_sample_at": power_sample_at,
            "capacity_kwh": self.capacity_kwh,
            "mode": homeassistant._get_raw_state(mode_e) if mode_e else None,
        }

    def supports_control(self) -> bool:
        if not self._modes:
            return False
        return bool(self._e.get("mode_select")) or all(isinstance(v, dict) for v in self._modes.values())

    def supported_intents(self) -> set:
        return set(self._modes) if self.supports_control() else set()

    def set_mode(self, mode: str) -> bool:
        mode_e = self._e.get("mode_select")
        if not mode_e:
            return False
        return homeassistant.set_select(mode_e, mode)

    @staticmethod
    def _power_value(entity: str, watts: float):
        """Watt -> reglagets egen enhet (W eller kW, t.ex. FoxESS Force Charge Power), högst dess max."""
        unit = homeassistant.get_attribute(entity, "unit_of_measurement")
        unit = unit.strip().lower() if isinstance(unit, str) else "w"
        value = watts / 1000.0 if unit == "kw" else watts
        top = homeassistant.get_attribute(entity, "max")
        if isinstance(top, (int, float, str)) and not isinstance(top, bool):
            try:
                top = float(top)
                value = min(value, top) if top > 0 else value
            except ValueError:
                pass
        return round(value, 3) if unit == "kw" else int(round(value))

    @staticmethod
    def _cap_w(entity: str) -> float:
        """Entitetens eget max i watt (max-attributet står i entitetens enhet, W eller kW).
        Saknas/ogiltigt max = inget känt tak (inf), aldrig ett gissat tak."""
        top = homeassistant.get_attribute(entity, "max")
        if isinstance(top, bool) or not isinstance(top, (int, float, str)):
            return math.inf
        try:
            top = float(top)
        except ValueError:
            return math.inf
        if not math.isfinite(top) or top <= 0:
            return math.inf
        unit = homeassistant.get_attribute(entity, "unit_of_measurement")
        return top * 1000.0 if isinstance(unit, str) and unit.strip().lower() == "kw" else top

    def _distribute(self, entities: list, watts: float) -> list:
        """Fördela total effekt på flera banker (#1050): efter bank_kwh-vikter (samma ordning som
        entiteterna), lika annars. Waterfill mot varje entitets eget max: en bank som slår i taket
        lämnar resten till de övriga i stället för att totalen tyst krymper. Överstiger totalen
        summan av taken skrivs taken - samma tysta kapning som skalärformen alltid gjort."""
        weights = []
        raw = self._e.get("bank_kwh")
        if isinstance(raw, (list, tuple)) and len(raw) >= len(entities):
            for v in raw[:len(entities)]:
                try:
                    weights.append(float(v))
                except (TypeError, ValueError):
                    weights = []
                    break
            if weights and not all(math.isfinite(w) and w > 0 for w in weights):
                weights = []
        if not weights:
            weights = [1.0] * len(entities)
        caps = [self._cap_w(e) for e in entities]
        alloc = [0.0] * len(entities)
        remaining = abs(float(watts))
        active = list(range(len(entities)))
        while active and remaining > 1e-9:
            total_w = sum(weights[i] for i in active)
            capped = [i for i in active if alloc[i] + remaining * weights[i] / total_w >= caps[i]]
            if not capped:
                for i in active:
                    alloc[i] += remaining * weights[i] / total_w
                break
            for i in capped:
                remaining -= caps[i] - alloc[i]
                alloc[i] = caps[i]
                active.remove(i)
        out = []
        for i, v in enumerate(alloc):
            w = int(round(v))
            if math.isfinite(caps[i]):
                w = min(w, int(caps[i]))        # avrundning får aldrig skriva över entitetens tak
            out.append(max(0, w))
        return out

    def _write_modes(self, option) -> tuple:
        """Skriv ett läge: dict = flera selectar (alla försöks, även om en fallerar - anroparen
        rullar tillbaka), sträng = mode_select. Returnerar (allt_ok, något_skrevs)."""
        if isinstance(option, dict):
            results = [bool(homeassistant.set_select(entity, opt, **self._fkw()))
                       for entity, opt in option.items()]
            return all(results), any(results)
        ok = bool(self.set_mode(option))
        return ok, ok

    def _rollback_auto(self, intent: str) -> None:
        """Delvis misslyckad flerbanks-skrivning lämnar aldrig en bank i tvångsläge och en annan
        inte: alla banker tillbaka till auto. Bästa försök - resultatet ändrar inte False-svaret."""
        if intent == "auto":
            return
        auto = self._modes.get("auto")
        if isinstance(auto, dict) and (auto.get("service") or auto.get("number")):
            return                                       # stegform (tjänst/nummer) är inga selectar att rulla tillbaka
        if isinstance(auto, (dict, str)) and auto:
            self._write_modes(auto)
            btn = self._e.get("mode_apply_button")
            if btn:
                homeassistant.press_button(btn)

    def refresh(self, now: float | None = None) -> bool:
        import time as _t
        if not self._keepalive or not self._last or self._last[0] not in self._keepalive_intents():
            return False
        now = _t.time() if now is None else now
        if now - self._last[2] < self._keepalive:
            return False
        return self.apply_intent(self._last[0], self._last[1], now=now, force=True)   # håll vid liv: skriv även samma värde

    def _keepalive_intents(self) -> tuple:
        # Håll är bara en tidsbegränsad fjärrstyrning hos Solis RC; övriga växelriktares håll-lägen ligger kvar.
        return KEEPALIVE_INTENTS if self._rc_select else ("charge", "discharge")

    def apply_intent(self, intent: str, power_w: float | None = None, now: float | None = None, force: bool = False) -> bool:
        import time as _t
        self._force = force
        try:
            ok = self._apply(intent, power_w)
        finally:
            self._force = False
        if ok:
            self._last = (intent, power_w, _t.time() if now is None else now)
        return ok

    def _fkw(self) -> dict:
        """force bara när det behövs (håll-vid-liv), annars läs-före-skriv i homeassistant.set_number/set_select."""
        return {"force": True} if getattr(self, "_force", False) else {}

    def _step(self, step: dict, power_w: float | None) -> bool:
        p = int(round(abs(power_w))) if power_w is not None else int(self.max_power_w or 2500)
        if step.get("service"):
            domain, _, svc = str(step["service"]).partition(".")
            data = _fill_slot_times(dict(step.get("data") or {}))
            if step.get("power_field"):
                data[step["power_field"]] = p
            return bool(domain and svc) and bool(homeassistant.call_service(domain, svc, data))
        if step.get("number"):
            v = step.get("value")
            if v == "soc":                                   # håll: lägsta laddnivå = nuvarande (t.ex. Kostal min SoC)
                soc = self._soc()
                if soc is None:
                    return False
                v = int(round(soc))
            elif v is None:
                v = p * (1 if step.get("sign", 1) >= 0 else -1)
                if step.get("power_units") is True:
                    unit = str(homeassistant.get_attribute(step["number"], "unit_of_measurement") or "").lower()
                    if unit not in ("w", "kw"):
                        return False
                    v /= 1000.0 if unit == "kw" else 1.0
                    try:
                        lower = float(homeassistant.get_attribute(step["number"], "min"))
                        upper = float(homeassistant.get_attribute(step["number"], "max"))
                    except (TypeError, ValueError):
                        return False
                    if not (math.isfinite(lower) and math.isfinite(upper) and lower < 0 < upper):
                        return False
                    v = max(lower, min(upper, v))
            return bool(homeassistant.set_number(step["number"], v, **self._fkw()))
        return False

    def _ensure_enabled(self) -> bool:
        """enable_switch (t.ex. Sigenergys Remote EMS) måste stå på innan ett läge väljs. Slås på en gång, sedan väntar vi
        på att HA visar "on" (ny avläsning, inte en fast väntetid). Aldrig omskrivning. Okänt/otillgängligt läge: skriv inte."""
        sw = self._e.get("enable_switch")
        if not sw:
            return True
        if homeassistant._get_raw_state(sw) == "on":
            return True
        state = homeassistant._get_raw_state(sw)
        if state in (None, "unavailable", "unknown"):
            print(f"⚠️ {sw} är {state or 'okänd'} - ändrar inget läge")
            return False
        if not homeassistant.set_switch(sw, True):
            return False
        wait = float(self._e.get("enable_wait_s") or 30)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            time.sleep(2)
            homeassistant.update_states()
            if homeassistant._get_raw_state(sw) == "on":
                return True
        # ❌ rapporteras av telemetrin som ett eget fel (battery_generic._ensure_enabled), så att vi får veta om en
        # installation inte kan slå på fjärrstyrningen (#Sigenergy). Texten lämnar aldrig huset.
        print(f"❌ {sw} stod inte på efter {wait:.0f} s - ändrar inget läge")
        return False

    def _apply(self, intent: str, power_w: float | None = None) -> bool:
        option = self._modes.get(intent)
        if not option or (not isinstance(option, (dict, list)) and not self._e.get("mode_select")):
            return False
        if not self._ensure_enabled():
            return False
        num = self._e.get("charge_power" if intent == "charge" else "discharge_power" if intent == "discharge" else "")
        if self._rc_select and intent in ("charge", "discharge", "hold") and not isinstance(num, (list, tuple)):
            return self._apply_solis_rc(intent, power_w)
        # Flera banker (#1050): charge/discharge_power är en lista, läget flera selectar. Effekterna
        # skrivs FÖRST (fördelade efter bank_kwh, kapade per entitet) och lägena sedan, så ingen bank
        # går i tvångsläge med gammal effekt. Fallerar någon skrivning delvis rullas alla banker
        # tillbaka till auto och svaret är False - aldrig halvt styrt.
        multi = isinstance(num, (list, tuple)) or (isinstance(option, dict)
                                                   and not (option.get("service") or option.get("number"))
                                                   and len(option) > 1)
        ok = True
        wrote = False
        if power_w is not None and num:
            if isinstance(num, (list, tuple)):
                entities = self._as_list(num)
                results = [bool(homeassistant.set_number(e, self._power_value(e, w), **self._fkw()))
                           for e, w in zip(entities, self._distribute(entities, abs(power_w)))]
                ok = all(results) if results else False
                wrote = any(results)
            else:
                ok = bool(homeassistant.set_number(num, self._power_value(num, abs(power_w)), **self._fkw()))
                wrote = ok
        if not ok:
            if multi:
                self._rollback_auto(intent)
            return False
        if isinstance(option, list) or (isinstance(option, dict) and (option.get("service") or option.get("number"))):
            # Ett eller flera steg i tur och ordning (2026-11-06): tjänsteanrop {service, data, power_field} (t.ex.
            # huawei_solar.forcible_charge, eller sonnenbatterie: först manuellt läge, sedan charge_battery) och
            # nummerfält {number, sign | value} (t.ex. Victrons ESS-börvärde: +effekt = ladda från nätet).
            for step in (option if isinstance(option, list) else [option]):
                ok = ok and self._step(step, power_w)
        elif isinstance(option, (dict, str)):            # flera val (t.ex. Solax, Sungrow dual) eller mode_select
            modes_ok, modes_wrote = self._write_modes(option)
            ok = ok and modes_ok
            wrote = wrote or modes_wrote
        else:
            ok = False
        btn = self._e.get("mode_apply_button")
        if ok and btn:
            ok = bool(homeassistant.press_button(btn))
            wrote = True
        if not ok and multi and wrote:
            self._rollback_auto(intent)
        return ok

    def _apply_solis_rc(self, intent: str, power_w: float | None) -> bool:
        """Läget först, effekten sedan (se __init__). Håll = laddläget med 0 W."""
        option = self._modes.get(intent)
        if not isinstance(option, dict):
            return False
        ok = True
        for entity, opt in option.items():
            ok = ok and homeassistant.set_select(entity, opt, **self._fkw())
        num = self._e.get("discharge_power" if intent == "discharge" else "charge_power")
        if ok and num:
            if intent == "hold":
                ok = homeassistant.set_number(num, 0, **self._fkw())
            elif power_w is not None:
                ok = homeassistant.set_number(num, self._power_value(num, abs(power_w)), **self._fkw())
        return bool(ok)
