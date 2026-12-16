"""Förslag och felval för elmätarval (#974, variant A "Bekräfta förslaget").

Vid en riktig installation 2026-12-16 stod användaren mellan fem likadana
Tibber Pulse-sensorer (Effekt, Elproduktion, Genomsnittlig, Max, Min) utan
att kunna veta vilken som är husets huvudmätare. EnergyWizard kan räkna ut
det: huvudmätaren är den momentana effekten (state_class measurement),
inte ett medelvärde, ett extremvärde eller produktionen. Den här modulen
klassar varje effektsensor så webben kan förvälja/märka förslaget och
stoppa fel val med en varning i stället för att tyst spara det.

Klassningen är medvetet försiktig: bara tydliga felval märks "wrong".
En sensor vi inte känner igen är "ok" - användaren kan ha en mätare med
eget namn som är helt rätt, och den ska aldrig stoppas på en gissning.
"""
import re

# Ord som betyder att sensorn INTE är momentan förbrukningseffekt.
_WRONG = [
    (re.compile(r"max|peak|topp", re.I),
     "Det här är den högsta effekten under en period, inte effekten just nu."),
    (re.compile(r"min[ _-]?effekt|min[ _-]?power|minimum|lägsta", re.I),
     "Det här är den lägsta effekten under en period, inte effekten just nu."),
    (re.compile(r"genomsnitt|average|medel|snitt", re.I),
     "Det här är ett medelvärde över tid, inte effekten just nu."),
    (re.compile(r"elproduktion|produktion|production|export|sol", re.I),
     "Det här är produktion/export (det du säljer), inte husets förbrukning."),
    (re.compile(r"ackumulerad|accumulated|total.?energi|energy.?total|förbrukning.?timme", re.I),
     "Det här är energi över tid (kWh), inte effekt just nu (W)."),
]
# Ord som pekar på en riktig huvudmätare: nätmätare med momentan effekt.
_MAIN_HINT = re.compile(
    r"tibber pulse|pulse|p1\b|han\b|elmätare|smart ?meter|power ?meter|nät|grid|import|netto|förbrukning|consumption",
    re.I)
_PLAIN_POWER = re.compile(r"(^|_)(effekt|power|watt)($|_)|effekt$|power$", re.I)


def classify(entity: str, name: str = "", state_class: str | None = None,
             unit: str | None = None) -> dict:
    """{"verdict": "recommended"|"ok"|"wrong", "reason": str} för en
    effektsensor som kandidat till husets huvudmätare."""
    text = f"{entity} {name}"
    for rx, reason in _WRONG:
        if rx.search(text):
            return {"verdict": "wrong", "reason": reason}
    if unit and unit not in ("W", "kW"):
        return {"verdict": "wrong",
                "reason": f"Enheten är {unit}, inte W. Huvudmätaren ska visa effekt just nu."}
    if state_class and state_class != "measurement":
        return {"verdict": "wrong",
                "reason": "Sensorn är en räknare över tid, inte effekten just nu."}
    if _MAIN_HINT.search(text) and _PLAIN_POWER.search(text):
        return {"verdict": "recommended",
                "reason": "Momentan effekt från husets mätare - det är den EnergyWizard "
                          "behöver för säkringsskydd och planering."}
    if state_class == "measurement" and _PLAIN_POWER.search(text):
        return {"verdict": "recommended",
                "reason": "Momentan effekt (uppdateras löpande) - rätt sorts givare "
                          "för en huvudmätare."}
    return {"verdict": "ok", "reason": ""}


def annotate(entities: list[dict]) -> list[dict]:
    """Lägger verdict/reason på varje entitet (entity/name/state_class/unit)
    och sorterar förslaget först, fel val sist. Ändrar inte indata."""
    out = []
    for e in entities or []:
        c = classify(e.get("entity", ""), e.get("name", ""),
                     e.get("state_class"), e.get("unit"))
        out.append({**e, **c})
    rank = {"recommended": 0, "ok": 1, "wrong": 2}
    out.sort(key=lambda e: (rank.get(e["verdict"], 1), str(e.get("name", "")).lower()))
    return out


def recommend_main(entities: list[dict]) -> dict | None:
    """Bästa förslaget till husets huvudmätare, eller None om inget är säkert.
    Bara en entydig rekommenderad sensor föreslås - vid tvekan inget förval,
    hellre fråga än gissa fel mätare."""
    annotated = annotate(entities)
    recs = [e for e in annotated if e["verdict"] == "recommended"]
    if not recs:
        return None
    # En nätmätare (Pulse/HAN/P1) vinner över en vanlig effektsensor.
    grid = [e for e in recs if _MAIN_HINT.search(f"{e.get('entity','')} {e.get('name','')}")]
    pool = grid or recs
    return pool[0] if len(pool) == 1 else None
