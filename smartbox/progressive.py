"""Progressiv aktivering (#1020): delvis hus räcker, resten läggs till senare.

Ett hus med bara huvudmätare och elpris ska nå en meningsfull översikt
direkt. Saknad innegivare, värmepump, bil eller batteri blockerar aldrig
hela huset: läget märks ärligt som delvis och det som saknas kan
kompletteras senare under Inställningar, utan att guiden körs om.

Ren logik utan databas/nät. Den här modulen styr ingenting och godkänner
aldrig skarp styrning — den beskriver bara vad huset har och vad som
saknas, så webben kan visa det. Okänd config (None/trasig) ger
``known: False`` i stället för en gissning om att allt saknas.
"""
from __future__ import annotations

# Ordningen är kompletteringsordningen i UI: mätare och pris först (de ger
# översikten), sedan det som ger styrning/besparing.
PARTS = ("meter", "price", "indoor", "heat_pump", "car", "battery", "solar")


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _has_entities(section) -> bool:
    section = _d(section)
    return bool(section.get("entities") or section.get("driver"))


def assess(cfg, *, price_known=None, indoor_known=None) -> dict:
    """Vad huset har, vad som saknas och om översikten kan visas redan nu.

    ``price_known``/``indoor_known``: True/False när anroparen vet (pris
    hämtat, innetemperatur uppmätt), None när det är okänt — då räknas
    delen varken som klar eller saknad i ``missing``.
    """
    if not isinstance(cfg, dict):
        return {"known": False, "level": "unknown", "present": [],
                "missing": [], "can_show_overview": False, "degraded": False}
    present = []
    pm = _d(cfg.get("power_meter"))
    if _has_entities(pm):
        present.append("meter")
    if price_known:
        present.append("price")
    if indoor_known:
        present.append("indoor")
    hp = _d(cfg.get("heat_pump"))
    eh = _d(cfg.get("electric_heat"))
    if (hp.get("enabled") and _has_entities(hp)) or (eh.get("enabled") and eh.get("zones")):
        present.append("heat_pump")
    evs = [e for e in (cfg.get("evs") or []) if isinstance(e, dict) and e]
    chargers = [c for c in (cfg.get("chargers") or []) if isinstance(c, dict) and c]
    if evs or chargers:
        present.append("car")
    bat = _d(cfg.get("battery"))
    if bat.get("enabled") and _has_entities(bat):
        present.append("battery")
    sol = _d(cfg.get("solar"))
    if sol.get("enabled") and _has_entities(sol):
        present.append("solar")

    unknown = set()
    if price_known is None:
        unknown.add("price")
    if indoor_known is None:
        unknown.add("indoor")
    missing = [p for p in PARTS if p not in present and p not in unknown]
    can_show = "meter" in present and "price" in present
    if not present:
        level = "empty"
    elif can_show and not missing:
        level = "complete"
    elif can_show:
        level = "partial"          # värde direkt, resten kompletteras senare
    else:
        level = "starting"         # mätare eller pris saknas ännu
    return {
        "known": True,
        "level": level,
        "present": [p for p in PARTS if p in present],
        "missing": missing,
        # Saknad del blockerar aldrig: degraderat läge märks, huset kör vidare.
        "degraded": bool(missing) and bool(present),
        "can_show_overview": can_show,
        # Komplettering sker under Inställningar/Sök i mitt hem, aldrig guide om.
        "complete_later": missing,
    }
