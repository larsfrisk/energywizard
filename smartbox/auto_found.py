"""Auto-hitta: systemet söker själv i Home Assistant och föreslår med en knapp.

Pavan (Perth) 2026-12-19: Zeekr-bilen fanns i Home Assistant och skanningen
hittade den, men användaren skulle ändå själv gå till Inställningar, skanna
igen, kryssa i och spara. Det är inte plug and play. Här görs samma läsande
HA-sökning automatiskt när appen öppnas (webdashboard cachar den), och det
som hittats men inte är sparat visas som ett kort på Översikt med de
verkliga värdena och en verifieringsknapp: "Använd den här bilen".
Ingenting sparas eller styrs förrän användaren trycker; "Nej tack" kommer
ihåg valet för just den sensorn så kortet inte tjatar.

Förslag görs bara när det är entydigt:
- en manuell bil + en hittad HA-bil med levande laddnivåsensor som ingen
  konfigurerad bil äger -> uppgradera den manuella bilen till sensorn
  (id/namn/batteristorlek/laddbox behålls, handskriven laddnivå tas bort),
- en konfigurerad bil utan laddnivåsensor + en hittad bil -> koppla sensorn,
- annars en hittad bil som inte finns i installationen -> lägg till den
  (batteristorlek föreslås när den är känd, annars frågar kortet).

En död sensor (0/unknown, #983) föreslås aldrig. En sensor som redan ägs
av en konfigurerad bil föreslås aldrig igen, så ett färdigt hus ser inget
kort. Modulen ändrar bara en config-dict; läsa/skriva filen och söka i HA
gör webdashboard/app.py.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from copy import deepcopy


def _live_soc(found: dict):
    """Levande laddnivå i procent ur skanningsbilen, eller None.

    Samma regel som #983: 0/unknown är en död sensor, inget att föreslå."""
    try:
        value = float(str(found.get("soc_state")).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 100 else None


def _fingerprint(kind: str, target_id, soc_entity: str) -> str:
    raw = f"{kind}|{target_id or ''}|{soc_entity}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _cars(cfg: dict) -> list:
    return [c for c in (cfg.get("evs") or []) if isinstance(c, dict)]


def _owned_soc(cfg: dict) -> set:
    return {(c.get("entities") or {}).get("soc") for c in _cars(cfg)} - {None, ""}


def _charger_id(car: dict):
    charger = car.get("charger") if isinstance(car.get("charger"), dict) else {}
    return charger.get("id") or charger.get("physical") or None


def proposals(cfg: dict, discovery_result: dict, dismissed=None) -> list:
    """Förslag ur en läsande HA-sökning, jämförda mot sparad installation."""
    cfg = cfg or {}
    dismissed = set(dismissed or [])
    owned = _owned_soc(cfg)
    cars = _cars(cfg)
    manuals = [c for c in cars if c.get("driver") == "manual"]
    without_soc = [c for c in cars if c.get("driver") != "manual"
                   and not (c.get("entities") or {}).get("soc")]
    unassigned = [ch for ch in (cfg.get("chargers") or [])
                  if isinstance(ch, dict) and ch.get("id")]
    out = []
    for found in (discovery_result or {}).get("cars") or []:
        if not isinstance(found, dict):
            continue
        soc_entity = found.get("soc_entity")
        soc = _live_soc(found)
        if not soc_entity or soc is None or soc_entity in owned:
            continue
        base = {
            "found_name": found.get("device_name") or found.get("maker") or "Bil",
            "maker": found.get("maker"), "model": found.get("model"),
            "soc_entity": soc_entity, "soc_now": soc,
            "plugged_in_entity": found.get("plugged_in_entity"),
            "climate_entity": found.get("climate_entity"),
            "driver": found.get("driver") or "generic_ev",
        }
        if len(manuals) == 1:
            target = manuals[0]
            kind = "upgrade_manual"
            proposal = {**base, "kind": kind, "target_id": target.get("id"),
                        "target_name": target.get("name") or target.get("id"),
                        "battery_kwh": target.get("battery_kwh"),
                        "charger_id": _charger_id(target)}
        elif len(without_soc) == 1 and not manuals:
            target = without_soc[0]
            kind = "attach_soc"
            proposal = {**base, "kind": kind, "target_id": target.get("id"),
                        "target_name": target.get("name") or target.get("id"),
                        "battery_kwh": target.get("battery_kwh"),
                        "charger_id": _charger_id(target)}
        elif manuals or without_soc:
            # Flera möjliga mål: gissa aldrig vilken bil sensorn tillhör.
            # Den manuella skanningen i Inställningar finns kvar för det.
            continue
        else:
            kind = "add_car"
            proposal = {**base, "kind": kind, "target_id": None,
                        "target_name": None,
                        "battery_kwh": found.get("battery_kwh_suggestion"),
                        # En enda ledig laddbox kopplas, och det står på kortet.
                        "charger_id": unassigned[0]["id"] if len(unassigned) == 1 else None}
        proposal["fingerprint"] = _fingerprint(kind, proposal["target_id"], soc_entity)
        if proposal["fingerprint"] in dismissed:
            continue
        out.append(proposal)
        if len(out) >= 3:
            break
    return out


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "bil"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_") or "bil"


def _kwh(value):
    try:
        out = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return out if 0 < out <= 300 else None


def apply(cfg: dict, proposal: dict, battery_kwh=None) -> dict:
    """Användaren har tryckt verifieringsknappen: spara förslaget i cfg.

    Förslaget ska vara omräknat på servern ur en färsk sökning, aldrig
    klientens kopia. Returnerar bilen som sparades."""
    kind = proposal.get("kind")
    entities = {"soc": proposal["soc_entity"]}
    if proposal.get("plugged_in_entity"):
        entities["plugged_in"] = proposal["plugged_in_entity"]
    if proposal.get("climate_entity"):
        entities["climate"] = proposal["climate_entity"]
    if kind in ("upgrade_manual", "attach_soc"):
        target = next((c for c in _cars(cfg) if c.get("id") == proposal.get("target_id")), None)
        if target is None:
            raise ValueError("Bilen finns inte längre i installationen.")
        if kind == "upgrade_manual" and target.get("driver") != "manual":
            raise ValueError("Bilen är redan kopplad till Home Assistant.")
        target["entities"] = {**(target.get("entities") or {}), **entities}
        if kind == "upgrade_manual":
            target["driver"] = proposal.get("driver") or "generic_ev"
            target.pop("manual_soc", None)
        return target
    if kind == "add_car":
        kwh = _kwh(battery_kwh if battery_kwh is not None else proposal.get("battery_kwh"))
        if kwh is None:
            raise ValueError("Ange bilens batteristorlek i kWh.")
        name = proposal.get("maker") or proposal.get("found_name") or "Bil"
        taken = {c.get("id") for c in _cars(cfg)}
        car_id = _slug(name)
        suffix = 2
        while car_id in taken:
            car_id = f"{_slug(name)}_{suffix}"
            suffix += 1
        car = {"id": car_id, "name": str(name), "driver": proposal.get("driver") or "generic_ev",
               "battery_kwh": kwh, "entities": entities}
        charger_id = proposal.get("charger_id")
        chargers = cfg.get("chargers") or []
        charger = next((ch for ch in chargers
                        if isinstance(ch, dict) and ch.get("id") == charger_id), None)
        if charger is not None:
            car["charger"] = deepcopy(charger)
            cfg["chargers"] = [ch for ch in chargers if ch is not charger]
        cfg.setdefault("evs", []).append(car)
        return car
    raise ValueError("Okänt förslag.")
