"""Adapterkontraktet för EnergyWizards drivrutiner.

En adapter (drivrutin) översätter mellan EnergyWizards besked och en viss
utrustnings språk. Kontraktet är listan över vad adaptern lovar, så att
Sök i mitt hem, verifieringen och supporten kan säga ärligt vad som hittades,
vad som kan läsas, vad som kan styras och vad som ännu inte kan det — i
stället för att varje drivrutin uppfinner sina egna besked.

Varje deklaration (contracts/driver-adapter.schema.json) säger per roll:

- ``required``: signaler som måste finnas för att rollen ska kunna planeras
  säkert. Saknas en krävs den av användaren, den gissas aldrig.
- ``recommended``: signaler som gör planen bättre men vars frånvaro bara
  varnar (t.ex. innegivare till värmepumpen).
- ``readable``: signaler adaptern kan läsa. ``None`` betyder okänt, aldrig 0.
- ``writable``: kommandon adaptern kan utföra (namn ur contracts.COMMANDS).
- ``unsupported``: kommandon för rollen som adaptern uttryckligen inte kan.
  Ett kommando som varken är writable eller unsupported är ett kontraktsfel:
  det ska aldrig vara oklart om något kan styras.
- ``verification`` + ``shadow_first``: en drivrutin som inte är provad på
  riktig hårdvara (production/tested) börjar alltid i skuggläge.

Diagnostik är strukturerad: ``code`` (stabil, för logg/support),
``message`` (vad som är fel, svensk källtext som översätts via i18n) och
``action`` (vad användaren ska göra). Aldrig bara "det gick fel".

Aggregationsreglerna nedan är en del av kontraktet, för de avgör om siffror
ljuger när flera enheter slås ihop:

- Laddnivå för flera batterier vägs efter kapacitet, aldrig rakt medel.
- En total med en okänd källa är okänd — aldrig en delsumma, aldrig 0.
- Dubbla elmätare valideras mot varandra, de summeras aldrig.
- Ett gemensamt reglage valideras mot alla enheters gränser innan någon
  skrivning sker; det gemensamma intervallet är snittet av allas.

Modulen importerar inga drivrutiner (de är vendored från
energywizard-drivers) och rör ingen styrning. Den beskriver och kontrollerar.
"""
from __future__ import annotations

import contracts

# Roller och deras signaler. Signalerna är fältnamnen i
# contracts/driver-state.schema.json där de finns; meter har ingen egen
# state-typ ännu och använder samma namn som FTW:s datamodell.
ROLE_SIGNALS = {
    "battery": {
        "required": ("soc_pct", "power_w"),
        "recommended": ("capacity_kwh",),
        "readable": ("soc_pct", "power_w", "capacity_kwh", "mode",
                     "available_charge_w", "available_discharge_w"),
    },
    "car": {
        "required": ("soc",),
        "recommended": ("plugged_in",),
        "readable": ("soc", "plugged_in", "climate_temp", "climate_state",
                     "charging_state"),
    },
    "charger": {
        "required": ("status",),
        "recommended": ("power_kw",),
        "readable": ("status", "status_raw", "current_a", "current_is_limit",
                     "phases", "power_kw"),
    },
    "heatpump": {
        # Ingen signal är absolut: pumpen kan styras på kurva utan innegivare,
        # men då varnar verifieringen. Därför recommended, inte required.
        "required": (),
        "recommended": ("indoor_temp", "outdoor_temp", "power_w"),
        "readable": ("mode", "indoor_temp", "outdoor_temp", "forward_temp",
                     "return_temp", "dhw_temp", "curve_offset", "cop",
                     "heat_output_w", "power_w", "energy_kwh", "running",
                     "defrosting", "fault"),
    },
    "solar": {
        "required": ("pv_power_w",),
        "recommended": ("today_kwh",),
        "readable": ("pv_power_w", "today_kwh", "status"),
    },
    "spa": {
        "required": ("current_temp",),
        "recommended": ("target_temp",),
        "readable": ("current_temp", "target_temp", "heater_state",
                     "economy_mode"),
    },
    "meter": {
        "required": ("power_w",),
        "recommended": ("energy_kwh",),
        "readable": ("power_w", "import_w", "export_w", "energy_kwh"),
    },
}

# Kommandon per roll är contracts.COMMANDS; meter har inga kommandon.
ROLE_COMMANDS = {role: tuple(contracts.COMMANDS.get(role, ()))
                 for role in ROLE_SIGNALS}

VERIFICATIONS = ("production", "tested", "beta", "experimental", "alpha",
                 "unknown")
_PROVEN = ("production", "tested")

# Diagnostikkatalog: code -> (message, action). Texterna är svensk källtext
# och finns översatta i smartbox/i18n/*.json (testet kräver det).
DIAGNOSTICS = {
    "missing_required_signal": (
        "En nödvändig signal saknas.",
        "Välj sensorn i Sök i mitt hem."),
    "unknown_value": (
        "Värdet är okänt just nu.",
        "Kontrollera att enheten svarar; planen räknar inte med gissade värden."),
    "unverified_shadow_first": (
        "Drivrutinen är inte provad på riktig hårdvara ännu.",
        "Börja i skuggläge och godkänn först efter verifiering."),
    "read_only": (
        "Enheten kan läsas men inte styras ännu.",
        "Låt den vara i skuggläge tills styrning är bevisad."),
    "duplicate_meter_disagree": (
        "Två elmätare visar olika värden.",
        "Kontrollera vilken mätare som är huvudmätare; värdena summeras inte."),
    "partial_sources": (
        "En källa svarar inte, så totalen är okänd.",
        "Kontrollera enheten som inte svarar."),
    "shared_range_empty": (
        "Enheternas gemensamma gränser överlappar inte.",
        "Justera gränserna så att alla enheter kan följa samma besked."),
    "command_not_supported": (
        "Kommandot stöds inte av den här drivrutinen.",
        "Ingenting skickades till enheten."),
}


def diagnostic(code: str, **extra) -> dict:
    """En diagnostikpost enligt kontraktet: code + message + action."""
    message, action = DIAGNOSTICS[code]
    return {"code": code, "message": message, "action": action, **extra}


def shadow_first(verification: str) -> bool:
    """Skuggläge först för allt som inte är provat på riktig hårdvara."""
    return verification not in _PROVEN


def _role_entry(role: str, writable) -> dict:
    sig = ROLE_SIGNALS[role]
    writable = [c for c in ROLE_COMMANDS[role] if c in set(writable or ())]
    return {
        "role": role,
        "required": list(sig["required"]),
        "recommended": list(sig["recommended"]),
        "readable": list(sig["readable"]),
        "writable": writable,
        "unsupported": [c for c in ROLE_COMMANDS[role] if c not in writable],
    }


def interface_declaration(role: str, *, driver: str = "", name: str = "",
                          manufacturer: str = "", protocol: str = "",
                          verification: str = "unknown",
                          writable=None) -> dict:
    """Deklaration för en inbyggd drivrutin bakom ett rollgränssnitt.

    ``writable=None`` betyder att gränssnittets alla kommandon lovas; en
    konkret drivrutin som kan mindre listar sina kommandon uttryckligen, så
    resten hamnar i unsupported i stället för att vara oklart.
    """
    if role not in ROLE_SIGNALS:
        raise ValueError(f"okänd roll: {role}")
    if writable is None:
        writable = ROLE_COMMANDS[role]
    entry = _role_entry(role, writable)
    return {
        "driver": driver or role,
        "name": name or driver or role,
        "manufacturer": manufacturer,
        "protocol": protocol,
        "source": "native",
        "verification": verification if verification in VERIFICATIONS else "unknown",
        "shadow_first": shadow_first(verification),
        "can_control": bool(entry["writable"]),
        "requires_account": False,
        "roles": [entry],
    }


# Batteripresets via Home Assistant-entiteter (discovery._battery_control_preset).
# De är styrbara i kod men inte provade på riktig hårdvara hos oss, så
# deklarationen säger beta + shadow_first i stället för att låta
# katalogträffen se ut som bevisat stöd.
PRESET_DECLARATIONS = {
    "solax_modbus_solax": ("SolaX Gen4-6 via solax_modbus", "SolaX"),
    "solax_modbus_gen2": ("SolaX Gen2 via solax_modbus", "SolaX"),
    "solis_modbus": ("Solis hybrid via solis_modbus", "Solis"),
}


def preset_declaration(preset: str) -> dict | None:
    """Adapterdeklaration för ett HA-batteripreset, eller None om okänt."""
    known = PRESET_DECLARATIONS.get(preset)
    if not known:
        return None
    name, manufacturer = known
    return interface_declaration(
        "battery", driver=preset, name=name, manufacturer=manufacturer,
        protocol="Home Assistant", verification="beta",
        writable=("apply_intent", "set_mode"))


# FTW-katalogens förmågor -> kontraktets roller. pv-curtail är ingen egen
# roll: den gör solrollen skrivbar (exportbegränsning).
_FTW_ROLES = {"battery": "battery", "pv": "solar", "meter": "meter",
              "ev": "charger", "v2x_charger": "charger", "vehicle": "car",
              "heatpump": "heatpump"}
_FTW_WRITABLE = {
    # FTW-batterier styrs via apply_intent, men bara med uttryckligt opt-in
    # och verifiering (ftw_device.FtwBatteryDriver) — därav shadow_first.
    "battery": ("apply_intent", "set_mode"),
    "solar": (),          # skrivbar bara med pv-curtail, se nedan
    "charger": (), "car": (), "heatpump": (), "meter": (),
}


def ftw_declaration(meta: dict) -> dict:
    """Deklaration för en buntad FTW-drivrutin ur ftw_discovery.catalog()."""
    caps = meta.get("capabilities") or []
    roles = []
    for cap in caps:
        role = _FTW_ROLES.get(cap)
        if role and role not in roles:
            roles.append(role)
    curtail = any(c in caps for c in ("pv-curtail", "pv_curtail"))
    entries = []
    for role in roles:
        writable = list(_FTW_WRITABLE.get(role, ()))
        if role == "solar" and curtail:
            writable = ["set_export_limit_pct"]
        entries.append(_role_entry(role, writable))
    verification = meta.get("verification") or "unknown"
    if verification not in VERIFICATIONS:
        verification = "unknown"
    return {
        "driver": meta.get("driver") or "",
        "name": meta.get("name") or meta.get("driver") or "",
        "manufacturer": meta.get("manufacturer") or "",
        "protocol": meta.get("protocol") or "",
        "source": "ftw",
        "verification": verification,
        "shadow_first": shadow_first(verification),
        "can_control": any(e["writable"] for e in entries),
        "requires_account": "apicreds" in caps,
        "roles": entries,
    }


def validate_declaration(decl: dict) -> list[dict]:
    """Kontraktsfel i en deklaration, som diagnostikposter. Tom lista = ok.

    Fångar det som annars blir tysta löften: okänd roll/signal/kommando,
    required som inte kan läsas, kommando som varken lovas eller avvisas,
    och styrning utan skuggläge för en overifierad drivrutin.
    """
    problems = []

    def bad(detail):
        problems.append(diagnostic("command_not_supported", detail=detail))

    seen_roles = set()
    for entry in decl.get("roles") or []:
        role = entry.get("role")
        if role not in ROLE_SIGNALS:
            bad(f"okänd roll: {role}")
            continue
        if role in seen_roles:
            bad(f"rollen {role} deklareras två gånger")
        seen_roles.add(role)
        readable = set(entry.get("readable") or [])
        for signal in readable | set(entry.get("required") or []) \
                | set(entry.get("recommended") or []):
            if signal not in ROLE_SIGNALS[role]["readable"]:
                bad(f"{role}: okänd signal {signal}")
        for signal in entry.get("required") or []:
            if signal not in readable:
                bad(f"{role}: required {signal} finns inte i readable")
        writable = set(entry.get("writable") or [])
        unsupported = set(entry.get("unsupported") or [])
        for command in writable | unsupported:
            if command not in ROLE_COMMANDS[role]:
                bad(f"{role}: okänt kommando {command}")
        if writable & unsupported:
            bad(f"{role}: kommando både writable och unsupported: "
                f"{sorted(writable & unsupported)}")
        unclassified = set(ROLE_COMMANDS[role]) - writable - unsupported
        if unclassified:
            bad(f"{role}: oklassade kommandon {sorted(unclassified)}")
    if decl.get("verification") not in VERIFICATIONS:
        bad(f"okänd verifieringsstatus: {decl.get('verification')}")
    if decl.get("can_control") and shadow_first(decl.get("verification")) \
            and not decl.get("shadow_first"):
        problems.append(diagnostic("unverified_shadow_first"))
    if bool(decl.get("can_control")) != any(
            e.get("writable") for e in decl.get("roles") or []):
        bad("can_control stämmer inte med writable-kommandona")
    return problems


def check_state(decl: dict, role: str, state: dict | None) -> list[dict]:
    """Diagnostik för ett läst tillstånd mot deklarationen.

    Saknad required-signal och okänt värde är olika besked: det första
    kräver ett val av användaren, det andra att enheten svarar igen.
    """
    entry = next((e for e in decl.get("roles") or []
                  if e.get("role") == role), None)
    if entry is None:
        return [diagnostic("command_not_supported",
                            detail=f"rollen {role} deklareras inte")]
    state = state or {}
    out = []
    for signal in entry["required"]:
        if signal not in state:
            out.append(diagnostic("missing_required_signal", signal=signal))
        elif state[signal] is None:
            out.append(diagnostic("unknown_value", signal=signal))
    return out


# ---------------------------------------------------------- aggregation
def _num(value):
    return float(value) if isinstance(value, (int, float)) \
        and not isinstance(value, bool) else None


def weighted_soc_pct(batteries) -> float | None:
    """Gemensam laddnivå för flera batterier, vägd efter kapacitet.

    ``batteries`` är (soc_pct, capacity_kwh)-par. Okänd laddnivå eller
    okänd kapacitet hos något batteri ger None: ett rakt medelvärde eller
    en delsumma skulle ljuga om hur mycket energi som faktiskt finns.
    """
    total_kwh = stored_kwh = 0.0
    count = 0
    for soc, capacity in batteries or []:
        soc, capacity = _num(soc), _num(capacity)
        if soc is None or capacity is None or capacity <= 0:
            return None
        stored_kwh += soc / 100.0 * capacity
        total_kwh += capacity
        count += 1
    if not count or total_kwh <= 0:
        return None
    return stored_kwh / total_kwh * 100.0


def sum_known(values) -> float | None:
    """Total av flera källor. En okänd källa gör totalen okänd (None),
    aldrig en delsumma och aldrig 0. Inga källor är också okänt."""
    total, count = 0.0, 0
    for value in values or []:
        value = _num(value)
        if value is None:
            return None
        total += value
        count += 1
    return total if count else None


def meters_agree(a, b, *, tolerance_w: float = 100.0,
                 tolerance_frac: float = 0.02) -> bool | None:
    """Stämmer två elmätare överens? Dubbla mätare valideras mot varandra
    (100 W eller 2 %, det större) i stället för att summeras. Okänt värde
    hos någon ger None — det går inte att säga att de stämmer."""
    a, b = _num(a), _num(b)
    if a is None or b is None:
        return None
    return abs(a - b) <= max(tolerance_w, tolerance_frac * max(abs(a), abs(b)))


def shared_range(ranges) -> tuple[float, float] | None:
    """Gemensamt intervall för ett reglage som styr flera enheter: snittet
    av allas (min, max). Tomt snitt eller okänd gräns ger None."""
    lo, hi, count = None, None, 0
    for bounds in ranges or []:
        try:
            low, high = bounds
        except (TypeError, ValueError):
            return None
        low, high = _num(low), _num(high)
        if low is None or high is None or low > high:
            return None
        lo = low if lo is None else max(lo, low)
        hi = high if hi is None else min(hi, high)
        count += 1
    if not count or lo > hi:
        return None
    return (lo, hi)


def validate_shared_value(value, ranges) -> dict | None:
    """Validera ett gemensamt besked mot ALLA enheters gränser innan någon
    skrivning sker. None = värdet kan skickas till alla; annars diagnostik
    och ingenting ska skrivas till någon enhet."""
    value = _num(value)
    if value is None:
        return diagnostic("unknown_value")
    common = shared_range(ranges)
    if common is None:
        return diagnostic("shared_range_empty")
    if not common[0] <= value <= common[1]:
        return diagnostic("shared_range_empty",
                          detail=f"{value} utanför gemensamma {common}")
    return None
