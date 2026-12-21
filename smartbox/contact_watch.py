"""Larm när en bil, laddbox, solmätare eller elmätare tappar kontakten (robusthetsgenomgången 2026-12-18).

Förut larmade bara innegivarna, spabadet och Husdata-pumpen. Teslan var borta ur Home Assistant i 82 timmar
(10-13 dec) utan att någon fick veta det. Den här vakten läser HA-states som motorn redan hämtat (inget extra anrop):
en enhet räknas som tyst när ALLA dess valda entiteter är unavailable/unknown/saknas. Larmet går en gång efter en
tidsgräns per sorts enhet, och ett "tillbaka"-besked skickas bara om larmet gick.

Gränserna är medvetet långa så att normala avbrott (bil som sover, växelriktare som släcks på natten, omstart av HA)
inte larmar: elmätare 30 min (säkringsskyddet är blint utan den), laddbox 2 h, bil 6 h, sol 26 h (ett helt dygn).
"""
from __future__ import annotations

from datetime import datetime, timedelta

DEAD = {"unavailable", "unknown", "none", ""}
LIMITS = {"meter": timedelta(minutes=30), "charger": timedelta(hours=2), "car": timedelta(hours=6),
          "solar": timedelta(hours=26)}
CATEGORY = {"meter": "system", "charger": "elbil", "car": "elbil", "solar": "sol"}


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _entities(section) -> list:
    """Alla HA-entitets-id i en configsektions entities (strängar och listor)."""
    out = []
    for v in _d(_d(section).get("entities")).values():
        for e in (v if isinstance(v, list) else [v]):
            if isinstance(e, str) and "." in e and e.split(".", 1)[0] in (
                    "sensor", "binary_sensor", "switch", "number", "select", "device_tracker", "climate", "button"):
                out.append(e)
    return out


def devices(cfg) -> list:
    """[(nyckel, sort, namn, [entiteter])] för det huset faktiskt har valt."""
    cfg = _d(cfg)
    out = []
    pm = _d(cfg.get("power_meter"))
    if _entities(pm):
        out.append(("meter", "meter", "Elmätaren", _entities(pm)))
    sol = _d(cfg.get("solar"))
    if sol.get("enabled") is not False and _entities(sol):
        out.append(("solar", "solar", "Solcellerna", _entities(sol)))
    for i, ev in enumerate(cfg.get("evs") or []):
        ev = _d(ev)
        name = str(ev.get("name") or ev.get("id") or f"Bil {i + 1}")
        if _entities(ev):
            out.append((f"car:{ev.get('id') or i}", "car", name, _entities(ev)))
        ch = _d(ev.get("charger"))
        if _entities(ch):
            out.append((f"charger:{ch.get('id') or ev.get('id') or i}", "charger", f"Laddboxen för {name}", _entities(ch)))
    for i, ch in enumerate(cfg.get("chargers") or []):
        ch = _d(ch)
        if _entities(ch):
            out.append((f"charger:{ch.get('id') or i}", "charger", str(ch.get("name") or "Laddboxen"), _entities(ch)))
    seen, uniq = set(), []
    for d in out:
        if d[0] not in seen:
            seen.add(d[0])
            uniq.append(d)
    return uniq


def silent(entities, states) -> bool:
    """True när ingen av entiteterna har ett levande värde."""
    states = _d(states)
    if not entities:
        return False
    for e in entities:
        st = _d(states.get(e))
        if st and str(st.get("state", "")).strip().lower() not in DEAD:
            return False
    return True


class ContactWatch:
    def __init__(self):
        self.since: dict = {}       # nyckel -> första tysta tidpunkt
        self.alerted: set = set()

    def update(self, cfg, states, now: datetime) -> list:
        """[(rubrik, text, kategori)] att skicka nu. Tom lista när HA-states saknas helt (HA-tappet larmas redan)."""
        if not states:
            return []
        out = []
        current = devices(cfg)
        for key, kind, name, ents in current:
            if silent(ents, states):
                start = self.since.setdefault(key, now)
                if key not in self.alerted and now - start >= LIMITS[kind]:
                    self.alerted.add(key)
                    hours = (now - start).total_seconds() / 3600
                    span = f"{hours:.0f} h" if hours >= 1.5 else f"{(now - start).total_seconds() / 60:.0f} min"
                    extra = (" Utan elmätaren är säkringsskyddet blint." if kind == "meter" else
                             " Laddningen kan inte styras förrän den svarar igen." if kind in ("car", "charger") else "")
                    out.append((f"📡 {name} svarar inte",
                                f"{name} har inte svarat i Home Assistant på {span}.{extra} Kontrollera integrationen.",
                                CATEGORY[kind]))
            else:
                self.since.pop(key, None)
                if key in self.alerted:
                    self.alerted.discard(key)
                    out.append((f"✅ {name} svarar igen", f"{name} svarar i Home Assistant igen.", CATEGORY[kind]))
        keys = {d[0] for d in current}
        for key in list(self.since):
            if key not in keys:
                self.since.pop(key, None)
                self.alerted.discard(key)
        return out


def status(cfg, states) -> list:
    """Kvitto per koppling för UI (#1021): svarar den just nu eller inte?

    Samma enheter och samma tystnadsregel som larmen ovan, men som ett
    ögonblicksläge webben kan visa. Saknas HA-states helt är läget
    ``unknown`` för alla — aldrig ``silent``, för då vet vi inte om det är
    enheten eller hela Home Assistant som är borta. Inga entitets-id i
    svaret, bara sort, namn och hur många av de valda entiteterna som lever.
    """
    states = _d(states)
    rows = []
    for key, kind, name, ents in devices(cfg):
        if not states:
            rows.append({"key": key, "kind": kind, "name": name,
                         "state": "unknown", "alive": 0, "total": len(ents)})
            continue
        alive = sum(1 for e in ents
                    if str(_d(states.get(e)).get("state", "")).strip().lower() not in DEAD
                    and states.get(e))
        rows.append({"key": key, "kind": kind, "name": name,
                     "state": "ok" if alive else "silent",
                     "alive": alive, "total": len(ents)})
    return rows
