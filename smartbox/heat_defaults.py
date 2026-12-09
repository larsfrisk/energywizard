"""Rekommenderade standardval för rumsåterkoppling, ramp och tillsatsvakt (#780).

Den största pris-mot-komfort-vinsten för en värmepump utan egen innegivare är
rumsåterkopplingen (gpm.py Prio 5b), men den är av som standard och rampen
(heat_ramp_minutes) saknas tills någon sätter den för hand. Här bor de
beprövade standardvärdena och regeln för när de får skrivas:

- Bara på uttryckligt klick ("starta rekommenderat skydd"), aldrig automatiskt.
- Bara nycklar som saknas fylls i. En befintlig installations sparade värden
  (även ett medvetet heat_ramp_minutes=0) ändras aldrig.
- Ramp och tillsatsvakt fylls bara när pumpen rapporterar gradminuter eller
  framledning - det är då skydden kan verka (tillsatsvakten läser
  gradminuterna, rampen hindrar börvärdeshopp som drar ner dem).

Värdena är de som redan är beprövade i motorn: rampen 1 °C per 15 minuter
(test_heat_ramp.py, Emil 2026-11-30) och tillsatsvaktens gräns -600
gradminuter (gpm.py:s inbyggda standard, Emil 2026-11-23). Att skriva dem
explicit gör skydden synliga i inställningarna i stället för dolda i koden.
"""

RECOMMENDED = {
    "heat_ramp_minutes": 15,
    "heat_ramp_step": 1.0,
    "heat_aux_guard_dm": -600,
}

# Drivrutiner som själva rapporterar gradminuter och/eller framledning
# (drivers/*.py returnerar degree_minutes/forward_temp; heishamon ger
# framledning men degree_minutes=None). generic_climate/ha_entities rapporterar
# bara det användaren valt entiteter för - det hittas i configen nedan.
_DM_DRIVERS = {"thermia_husdata", "nibe_local", "myuplink", "thermiq", "heishamon"}


def pump_reports_dm_or_forward(house_cfg) -> bool:
    """Rapporterar pumpen gradminuter eller framledning, enligt husets config?

    Sant när värmepumpens drivrutin gör det själv, eller när en entitet för
    degree_minutes/forward_temp är vald någonstans i heat_pump-blocket
    (ha_entities/generic_climate med valda entiteter)."""
    hp = (house_cfg or {}).get("heat_pump") if isinstance(house_cfg, dict) else None
    if not isinstance(hp, dict) or not hp.get("enabled"):
        return False
    if hp.get("driver") in _DM_DRIVERS:
        return True

    def _found(node) -> bool:
        if isinstance(node, dict):
            return any((k in ("degree_minutes", "forward_temp") and v) or _found(v)
                       for k, v in node.items())
        if isinstance(node, list):
            return any(_found(v) for v in node)
        return False

    return _found(hp)


def _num(settings, key):
    try:
        v = settings.get(key)
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def status(settings, indoor_sensors: int, pump_reports: bool) -> dict:
    """Läget för visning/rekommendation. Ändrar ingenting.

    recommend: rumsgivare finns men återkopplingen är av - då ska guiden/
    inställningarna visa rekommendationen (mjuk varning, inget tvång).
    Skydden räknas som aktiva först när återkopplingen är i skugga/på,
    eftersom ramp och tillsatsvakt verkar inne i Prio 5b (gpm.py)."""
    settings = settings or {}
    mode = settings.get("heat_feedback") or "av"
    if mode not in ("av", "skugga", "på"):
        mode = "av"
    ramp_min = _num(settings, "heat_ramp_minutes")
    ramp_step = _num(settings, "heat_ramp_step")
    aux_dm = _num(settings, "heat_aux_guard_dm")
    on = mode != "av"
    return {
        "mode": mode,
        "indoor_sensors": int(indoor_sensors or 0),
        "pump_reports": bool(pump_reports),
        "recommend": bool(indoor_sensors) and mode == "av",
        "ramp_minutes": ramp_min,
        "ramp_step": ramp_step if ramp_step is not None else 1.0,
        "ramp_active": bool(on and ramp_min),
        # Utan sparat värde gäller motorns inbyggda -600 (gpm.py).
        "aux_guard_dm": aux_dm if aux_dm is not None else RECOMMENDED["heat_aux_guard_dm"],
        "aux_guard_active": bool(on and pump_reports),
        "recommended": dict(RECOMMENDED),
    }


def recommended_update(settings, mode: str, pump_reports: bool) -> dict:
    """Inställningarna att spara vid ett klick på rekommenderat skydd.

    Sätter läget (skugga först, sedan på) och fyller i standardvärden för
    ramp/tillsatsvakt - men bara nycklar som saknas helt, och bara när
    pumpen rapporterar gradminuter/framledning. Befintliga sparade värden
    rörs aldrig (#780: befintliga installationer ändras inte)."""
    if mode not in ("skugga", "på"):
        raise ValueError("mode ska vara skugga eller på")
    settings = settings or {}
    upd = {"heat_feedback": mode}
    if pump_reports:
        for key, value in RECOMMENDED.items():
            if settings.get(key) is None:
                upd[key] = value
    return upd
