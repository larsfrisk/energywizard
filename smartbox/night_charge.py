"""Nattladdning för en laddbox som bara kan stå på eller av (#645).

GARO GLB är en sådan box. Home Assistant-integrationen
(sockless-coding/garo_wallbox) läser läget på en sensor (ALWAYS_ON,
ALWAYS_OFF, SCHEMA) och skriver det med tjänsten garo_wallbox.set_mode.
Det finns ingen strömgräns att vrida på.

Av tills night_charge.enabled är true. control måste vara true för att
något ska skrivas. Annars loggas läget som en skuggåtgärd. Saknas ett
enda pris i nattfönstret skrivs inget: en ofullständig natt får inte
utses till de billigaste timmarna. Utanför fönstret slås boxen av, även
när morgondagens priser inte har publicerats än.

Säkringen gäller. Under en vald timme slås boxen på bara när det finns
minst 6 A ledigt. Drar den redan slås dess egen ström tillbaka, så den
inte stänger av sig själv för att den syns på elmätaren.
"""
import math
import re
import time
from datetime import datetime, timedelta

_ENTITY = re.compile(r"(sensor|select)\.[a-z0-9_]{1,128}\Z")
_POWER = re.compile(r"sensor\.[a-z0-9_]{1,128}\Z")
_CLOCK = re.compile(r"([01][0-9]|2[0-3]):00\Z")
_TOKEN = re.compile(r"[A-Za-z0-9_]{1,32}\Z")
_PART = re.compile(r"[a-z0-9_]{1,64}\Z")
_FIELD = re.compile(r"[a-z_][a-z0-9_]{0,31}\Z")
MIN_A = 6
MIN_WRITE_S = 30.0
_MAX_BOXES = 4


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clock(value):
    match = _CLOCK.fullmatch(str(value or "").strip())
    return int(match.group(1)) if match else None


def _service(value):
    name = str(value or "").strip()
    domain, _, service = name.partition(".")
    if not _ or not _PART.fullmatch(domain) or not _PART.fullmatch(service):
        return None
    return domain, service


def _token(value):
    text = str(value or "").strip()
    return text if _TOKEN.fullmatch(text) else None


def boxes(config):
    """Giltiga boxar. Ogiltiga poster hoppas över, motorn fortsätter."""
    if not isinstance(config, dict) or config.get("enabled") is not True:
        return []
    raw = config.get("boxes")
    if not isinstance(raw, list):
        return []
    out, seen = [], set()
    for item in raw:
        if len(out) >= _MAX_BOXES or not isinstance(item, dict):
            continue
        entity = str(item.get("entity") or "")
        if not _ENTITY.fullmatch(entity) or entity in seen:
            continue
        service = _service(item.get("service"))
        on, off = _token(item.get("on")), _token(item.get("off"))
        start, end = _clock(item.get("start")), _clock(item.get("end"))
        if service is None or on is None or off is None or on == off or start is None or end is None or start == end:
            continue
        hours = item.get("hours")
        if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 12:
            continue
        field = str(item.get("field") or "mode")
        if not _FIELD.fullmatch(field):
            continue
        phases = item.get("phases", 3)
        if phases not in (1, 3):
            continue
        amps = item.get("amps", 16)
        if not _finite(amps) or not MIN_A <= float(amps) <= 32:
            continue
        power = item.get("power")
        power = str(power) if isinstance(power, str) and _POWER.fullmatch(power) else None
        name = str(item.get("name") or entity).strip().replace("\n", " ")[:40] or entity
        seen.add(entity)
        out.append({
            "entity": entity, "name": name, "service": service, "field": field,
            "on": on, "off": off, "hours": hours, "start": start, "end": end,
            "amps": float(amps), "phases": int(phases), "power": power,
        })
    return out


def night_hours(now, start, end):
    """Timstarter för nattfönstret som pågår eller kommer härnäst. start och end är hela timmar."""
    if not isinstance(now, datetime):
        return []
    start_dt = now.replace(hour=start, minute=0, second=0, microsecond=0)
    if end < start and now.hour < end:
        start_dt -= timedelta(days=1)                    # efter midnatt hör timmen till nattens början igår
    elif end > start and now.hour >= end:
        start_dt += timedelta(days=1)                    # fönstret är slut för i dag, nästa är i morgon
    duration = (end - start) % 24
    if duration <= 0:
        return []
    return [start_dt + timedelta(hours=i) for i in range(duration)]


def _in_window(now, hours):
    return bool(hours) and hours[0] <= now < hours[-1] + timedelta(hours=1)


def hour_price(start, price_at):
    """Snitt av kvartarna i timmen. En saknad kvart gör hela timmen okänd."""
    samples = []
    for step in range(4):
        try:
            value = price_at(start + timedelta(minutes=15 * step))
        except Exception:
            return None
        if not _finite(value):
            return None
        samples.append(float(value))
    return sum(samples) / len(samples)


def choose(hours, prices, count):
    """De billigaste timmarna. Lika pris: den tidigare timmen vinner."""
    ranked = sorted(hours, key=lambda hour: (prices[hour], hour))
    return set(ranked[:count])


def decision(now, box, price_at, headroom_a, already_on, own_a):
    """(läge eller None, skäl, pris eller None). None betyder: skriv inget."""
    hours = night_hours(now, box["start"], box["end"])
    if not _in_window(now, hours):
        return "off", "utanför natten", None
    prices = {hour: hour_price(hour, price_at) for hour in hours}
    if any(value is None for value in prices.values()):
        return None, "pris saknas", None
    current = now.replace(minute=0, second=0, microsecond=0)
    picked = choose(hours, prices, box["hours"])
    if current not in picked:
        return "off", "inte en av de billigaste", prices.get(current)
    room = None
    if _finite(headroom_a):
        room = float(headroom_a) + (float(own_a) if already_on and _finite(own_a) and own_a > 0 else 0.0)
    if room is None:
        return None, "elmätaren svarar inte", prices.get(current)
    if room < MIN_A:
        return "off", "säkringen har inte utrymme", prices.get(current)
    return "on", "en av de billigaste", prices.get(current)


class Controller:
    def __init__(self, config):
        self.boxes = boxes(config)
        self.control = isinstance(config, dict) and config.get("control") is True and bool(self.boxes)
        self._wrote = {}
        self._told = {}

    def tick(self, now, price_at, headroom_a, read_state, write, record, shadow, read_power=None):
        """read_state(entity) -> läge eller None. write(domän, tjänst, data) -> bool.
        Skriver bara när läget ska bytas. Samma misslyckade skäl sägs en gång per timme."""
        if not self.boxes or not isinstance(now, datetime):
            return []
        done = []
        hour = now.replace(minute=0, second=0, microsecond=0)
        for box in self.boxes:
            try:
                current = read_state(box["entity"])
            except Exception:
                current = None
            if current is not None and not isinstance(current, str):
                current = None
            already = current == box["on"]
            own = box["amps"]
            if already and box["power"] and read_power is not None:
                try:
                    watts = read_power(box["power"])
                except Exception:
                    watts = None
                if _finite(watts) and watts >= 0:
                    own = min(40.0, float(watts) / (230.0 * box["phases"]))
            mode, reason, price = decision(now, box, price_at, headroom_a, already, own)
            if mode is None:
                key = (hour, reason)
                if self._told.get(box["entity"]) != key:
                    self._told[box["entity"]] = key
                    note = f"{box['name']}: {reason}, inget skrivs"
                    if not self.control or shadow:
                        record("Nattladdning", f"{box['entity']} {reason}, inget skrivs")
                    done.append(note)
                continue
            option = box["on"] if mode == "on" else box["off"]
            if current == option:
                continue
            if current is None:
                key = (hour, "okänt läge")
                if self._told.get(box["entity"]) != key:
                    self._told[box["entity"]] = key
                    if not self.control or shadow:
                        record("Nattladdning", f"{box['entity']} läget kan inte läsas, inget skrivs")
                    done.append(f"{box['name']}: läget kan inte läsas, inget skrivs")
                continue
            price_txt = f", {price:.2f} kr" if price is not None else ""
            detail = f"{box['entity']} {option} ({reason}{price_txt})"
            if self.control and not shadow:
                if time.monotonic() - self._wrote.get(box["entity"], 0.0) < MIN_WRITE_S:
                    continue
                try:
                    domain, service = box["service"]
                    ok = write(domain, service, {"entity_id": box["entity"], box["field"]: option})
                except Exception:
                    ok = False
                if not ok:
                    key = (hour, "skrivfel")
                    if self._told.get(box["entity"]) != key:
                        self._told[box["entity"]] = key
                        done.append(f"{box['name']}: {option} kunde inte skrivas")
                    continue
                self._wrote[box["entity"]] = time.monotonic()
            else:
                record("Nattladdning", detail)
            done.append(detail)
        return done
