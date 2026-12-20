"""Installationschecklistan — ren logik, inga HA-importer, fullt testbar.

Indata är en ögonblicksbild av vad Home Assistant redan vet:
vilka integrationer som är laddade och vilka entiteter som finns.
Ingen token, inget nätverk, ingenting lämnar huset.

Varje rad: check (stabil nyckel), ok (True/False/None=okänt),
detail (kort fakta, aldrig entitets-ID i telemetri — detta visas
bara lokalt för ägaren i HA) och action (nästa steg i klarspråk).
Okänt markeras som okänt; checklistan ljuger aldrig "allt klart"
när något inte gick att se.
"""
from __future__ import annotations

from .const import CHARGER_DOMAINS, EW_SENSOR, PRICE_DOMAINS, SOLAR_DOMAINS

OK = True
MISSING = False
UNKNOWN = None


def _row(check, ok, detail="", action=""):
    return {"check": check, "ok": ok, "detail": detail, "action": action}


def build_checklist(*, domains, states, supervisor):
    """domains: set[str] laddade integrationer.
    states: dict entity_id -> state-sträng.
    supervisor: True om HA kör med Supervisor (HAOS/tillägg möjligt),
    False om inte, None om det inte gick att avgöra.
    """
    domains = set(domains or ())
    states = dict(states or {})
    rows = []

    # 1. Home Assistant självt — vi kör inne i det, så det svarar.
    rows.append(_row("home_assistant", OK, "EnergyWizard-dörren kör inne i Home Assistant"))

    # 2. EnergyWizard-motorn: kortsensorn bevisar att den kör.
    ew_state = states.get(EW_SENSOR)
    if ew_state is None:
        rows.append(_row(
            "energywizard_running", MISSING,
            "EnergyWizard-motorn syns inte ännu",
            "Installera EnergyWizard-tillägget (Inställningar → Tillägg) "
            "eller kör EnergyWizard i Docker, starta det och kom tillbaka hit. "
            "Som tillägg behövs ingen token — Home Assistant ger åtkomsten automatiskt.",
        ))
    elif ew_state in ("unavailable", "unknown", ""):
        rows.append(_row(
            "energywizard_running", UNKNOWN,
            "EnergyWizard har funnits men svarar inte just nu",
            "Kontrollera att EnergyWizard-tillägget/containern kör, "
            "vänta en minut och öppna checklistan igen.",
        ))
    else:
        rows.append(_row("energywizard_running", OK, "EnergyWizard kör och svarar"))

    # 3. Supervisor = tilläggsvägen utan token finns.
    if supervisor is True:
        rows.append(_row(
            "supervisor", OK,
            "Home Assistant OS: tillägget får åtkomst automatiskt, ingen token att kopiera",
        ))
    elif supervisor is False:
        rows.append(_row(
            "supervisor", UNKNOWN,
            "Ingen Supervisor hittad (Docker/Core)",
            "Kör EnergyWizard i Docker på samma nätverk. Token skapas då i "
            "Home Assistant och klistras bara in lokalt i EnergyWizard — "
            "den skickas aldrig till något moln.",
        ))
    else:
        rows.append(_row("supervisor", UNKNOWN, "Kunde inte avgöra om Supervisor finns"))

    # 4. Elpriser.
    price = [d for d in PRICE_DOMAINS if d in domains]
    if price:
        rows.append(_row("prices", OK, f"Elpriser hittades ({', '.join(price)})"))
    else:
        rows.append(_row(
            "prices", UNKNOWN,
            "Ingen priskälla hittades i Home Assistant",
            "EnergyWizard hämtar spotpriser själv för ditt elområde; "
            "en prisintegration i HA är valfri.",
        ))

    # 5. Väder.
    if any(e.startswith("weather.") for e in states):
        rows.append(_row("weather", OK, "Väderentitet hittades"))
    else:
        rows.append(_row(
            "weather", UNKNOWN,
            "Ingen väderentitet hittades",
            "EnergyWizard hämtar väderprognos själv; väder i HA är valfritt.",
        ))

    # 6. MQTT (valfritt, varnar aldrig som fel).
    if "mqtt" in domains:
        rows.append(_row("mqtt", OK, "MQTT hittades"))
    else:
        rows.append(_row("mqtt", UNKNOWN, "MQTT saknas — valfritt, behövs inte för att börja"))

    # 7. Utrustning som syns redan nu (roller, inga namn räknas upp).
    roles = []
    if any(e.startswith("climate.") for e in states):
        roles.append("värme/kyla")
    if any(d in domains for d in SOLAR_DOMAINS):
        roles.append("solceller/batteri")
    if any(d in domains for d in CHARGER_DOMAINS):
        roles.append("laddbox")
    if roles:
        rows.append(_row(
            "equipment", OK,
            "Utrustning syns redan: " + ", ".join(roles)
            + ". Sök i mitt hem i EnergyWizard föreslår resten.",
        ))
    else:
        rows.append(_row(
            "equipment", UNKNOWN,
            "Ingen energiutrustning syns ännu i Home Assistant",
            "Det gör inget: EnergyWizard söker även på hemnätverket "
            "(Modbus/MQTT) i Sök i mitt hem.",
        ))

    return rows


def summary(rows):
    """'ready' bara om motorn bevisligen kör; annars 'action_needed'.
    Okända rader blockerar aldrig, men räknas ärligt."""
    by_check = {r["check"]: r for r in rows}
    ready = by_check.get("energywizard_running", {}).get("ok") is True
    return {
        "state": "ready" if ready else "action_needed",
        "ok": sum(1 for r in rows if r["ok"] is True),
        "missing": sum(1 for r in rows if r["ok"] is False),
        "unknown": sum(1 for r in rows if r["ok"] is None),
    }
