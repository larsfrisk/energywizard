"""tesla_view.py - Tesla-sidan (webdashboard /api/tesla): bilens värden ur Home Assistant, bara läsning.

Installationen pekar ut några få av bilens entiteter (laddnivå, lås). Resten, till exempel däcktrycket, ligger på
samma bil i Teslas integration. Bilen kan finnas som två enheter med samma namn, en från Tesla och en från till
exempel elbolaget, så enheterna paras ihop på namnet. En Powerwall eller en bil till med annat namn kommer inte med.

Ett värde som saknas är None. Det gissas aldrig och blir aldrig noll."""
import json
import math
from datetime import datetime

DOMAINS = ("tesla_fleet", "teslemetry", "tessie", "tesla_custom")
MISSING = (None, "", "unknown", "unavailable", "none")
WHEELS = {"vf": "front_left", "hf": "front_right", "vb": "rear_left", "hb": "rear_right"}
TYRE_MIN, TYRE_MAX = 1.5, 4.5      # rimligt rekommenderat tryck, bar
LOW_BAR = 0.3                      # så mycket under det rekommenderade varnar sidan (ungefär 10 %)
_BAR = {"bar": 1.0, "psi": 0.0689476, "kPa": 0.01, "Pa": 0.00001, "mbar": 0.001, "hPa": 0.001}
_KM = {"km": 1.0, "m": 0.001, "mi": 1.609344}

# nyckel: (domän, ändelser). Flera träffar: kortast namn vinner, så battery_range går före estimate_battery_range.
KEYS = {
    "soc": ("sensor", ("_battery_level",)), "range": ("sensor", ("_battery_range",)),
    "charging": ("sensor", ("_charging", "_charging_state")), "charge_kw": ("sensor", ("_charger_power",)),
    "charge_a": ("sensor", ("_charger_current",)), "charge_v": ("sensor", ("_charger_voltage",)),
    "added": ("sensor", ("_charge_energy_added",)), "done_at": ("sensor", ("_time_to_full_charge",)),
    "limit": ("number", ("_charge_limit",)), "cable": ("binary_sensor", ("_charge_cable",)),
    "cable_lock": ("lock", ("_charge_cable_lock",)), "port": ("cover", ("_charge_port_door",)),
    "lock": ("lock", ("_lock", "_doors")), "boot": ("cover", ("_boot", "_trunk")), "frunk": ("cover", ("_froot", "_frunk")),
    "sentry": ("switch", ("_sentry_mode",)), "climate": ("climate", ("_climate",)),
    "inside": ("sensor", ("_inside_temperature",)), "outside": ("sensor", ("_outside_temperature",)),
    "defrost": ("switch", ("_defrost",)), "seat_left": ("select", ("_seat_heater_front_left",)),
    "seat_right": ("select", ("_seat_heater_front_right",)), "odometer": ("sensor", ("_odometer",)),
    "update": ("update", ("_update",)), "place": ("device_tracker", ("_location",)),
    **{f"tyre_{k}": ("sensor", (f"_tyre_pressure_{w}", f"_tire_pressure_{w}")) for k, w in WHEELS.items()},
}


def is_tesla(ev: dict) -> bool:
    ev = ev or {}
    return ev.get("driver") == "tesla" or "tesla" in f"{ev.get('id') or ''} {ev.get('name') or ''}".lower()


def tesla_car(cfg: dict):
    """Första Teslan i installationen, eller None."""
    return next((e for e in (cfg or {}).get("evs") or [] if isinstance(e, dict) and e.get("id") and is_tesla(e)), None)


def own_entities(ev: dict) -> list:
    out = []
    for v in ((ev or {}).get("entities") or {}).values():
        out += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and "." in x]
    return sorted(set(out))


def template(ev: dict) -> str:
    """Mall som ger [[entitet, enhetens id, enhetens namn, från Teslas integration]] som JSON."""
    return ("{% set own = " + json.dumps(own_entities(ev)) + " %}{% set ns = namespace(r=[]) %}"
            "{% macro name(d) %}{{ device_attr(d, 'name_by_user') or device_attr(d, 'name') or '' }}{% endmacro %}"
            "{% for e in own if device_id(e) %}{% set d = device_id(e) %}{% set ns.r = ns.r + [[e, d, name(d) | trim, false]] %}{% endfor %}"
            "{% for i in " + json.dumps(list(DOMAINS)) + " %}{% for e in integration_entities(i) if device_id(e) %}{% set d = device_id(e) %}"
            "{% set ns.r = ns.r + [[e, d, name(d) | trim, true]] %}{% endfor %}{% endfor %}{{ ns.r | tojson }}")


def pick_entities(rows) -> list:
    """Entiteterna på bilens enhet eller enheter. Utan träff på namn eller id: Teslas enda bil, om det bara finns en."""
    rows = [r for r in rows or [] if isinstance(r, (list, tuple)) and len(r) == 4]
    ids = {r[1] for r in rows if not r[3]}
    names = {r[2].strip().lower() for r in rows if not r[3] and r[2]}
    tesla = [r for r in rows if r[3]]
    hit = [r[0] for r in tesla if r[1] in ids or r[2].strip().lower() in names]
    if not hit:
        cars = {r[1] for r in tesla if r[0].endswith("_odometer")}
        hit = [r[0] for r in tesla if len(cars) == 1 and r[1] in cars]
    return sorted(set(hit))


def match(entities) -> dict:
    out = {}
    for key, (domain, ends) in KEYS.items():
        found = [e for e in entities if e.startswith(domain + ".") and e.endswith(ends)]
        if found:
            out[key] = min(found, key=lambda e: (len(e), e))
    return out


def _state(st, eid):
    s = (st.get(eid) or {}).get("state") if eid else None
    return None if s is None or str(s).lower() in MISSING else s


def _num(st, eid, factors=None):
    try:
        v = float(_state(st, eid))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    if factors is None:
        return v
    f = factors.get(((st[eid].get("attributes") or {}).get("unit_of_measurement")))
    return None if f is None else v * f          # okänd enhet: hellre inget värde än fel värde


def _flag(st, eid, on):
    s = _state(st, eid)
    return None if s is None else s in on


def _round(v, n):
    return None if v is None else round(v, n)


def _all_closed(st, entities, end):
    """True = alla stängda, False = någon öppen, None = inget att gå på eller någon saknar värde."""
    vals = [_state(st, e) for e in entities if e.startswith("binary_sensor.") and e.endswith(end)]
    if any(v == "on" for v in vals):
        return False
    return True if vals and all(v == "off" for v in vals) else None


def distance_km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def _coords(st, eid):
    a = (st.get(eid) or {}).get("attributes") or {} if eid else {}
    try:
        p = float(a["latitude"]), float(a["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    return p if abs(p[0]) <= 90 and abs(p[1]) <= 180 else None


def place(st, eid):
    here = _coords(st, eid)
    if not here:
        return None
    home, state = _coords(st, "zone.home"), _state(st, eid)
    return {"lat": here[0], "lon": here[1], "home": state == "home",
            "zone": state if state not in (None, "home", "not_home") else None,
            "km": round(distance_km(here, home), 1) if home else None}


def view(entities, states: dict) -> dict:
    """Sidans värden. entities = pick_entities(), states = {entity_id: Home Assistants tillstånd}."""
    e, st = match(entities), states
    g = e.get
    wheels = {k: _round(_num(st, g(f"tyre_{k}"), _BAR), 2) for k in WHEELS}
    changed = [st[g(f"tyre_{k}")].get("last_updated") for k, v in wheels.items() if v is not None]
    climate = (st.get(g("climate")) or {}).get("attributes") or {}
    upd = (st.get(g("update")) or {}).get("attributes") or {}
    done, state = _state(st, g("done_at")), _state(st, g("charging"))
    try:
        done = datetime.fromisoformat(str(done).replace("Z", "+00:00")).isoformat() if done else None
    except ValueError:
        done = None                              # vissa integrationer ger timmar i stället för en tidpunkt
    seats = [_state(st, g(k)) for k in ("seat_left", "seat_right")]
    return {
        "soc": _num(st, g("soc")), "range_km": _round(_num(st, g("range"), _KM), 0),
        "charge": {"state": str(state).lower() if state else None, "kw": _num(st, g("charge_kw")), "a": _num(st, g("charge_a")),
                   "v": _num(st, g("charge_v")), "added_kwh": _num(st, g("added")), "limit": _num(st, g("limit")),
                   "done_at": done, "cable": _flag(st, g("cable"), ("on",)), "cable_locked": _flag(st, g("cable_lock"), ("locked",))},
        "tyres": {**wheels, "at": max((c for c in changed if c), default=None)} if any(v is not None for v in wheels.values()) else None,
        "climate": {"on": None if _state(st, g("climate")) is None else _state(st, g("climate")) != "off",
                    "target": climate.get("temperature"), "inside": _num(st, g("inside")), "outside": _num(st, g("outside")),
                    "defrost": _flag(st, g("defrost"), ("on",)),
                    "seats": None if any(s is None for s in seats) else any(s != "off" for s in seats)},
        "locks": {"locked": _flag(st, g("lock"), ("locked",)), "doors": _all_closed(st, entities, "_door"),
                  "windows": _all_closed(st, entities, "_window"), "boot": _flag(st, g("boot"), ("closed",)),
                  "frunk": _flag(st, g("frunk"), ("closed",)), "port_open": _flag(st, g("port"), ("open", "opening")),
                  "sentry": _flag(st, g("sentry"), ("on",))},
        "odometer_km": _round(_num(st, g("odometer"), _KM), 0),
        "software": {"installed": str(upd.get("installed_version")).split(" ")[0], "update": _state(st, g("update")) == "on",
                     "latest": upd.get("latest_version")} if upd.get("installed_version") else None,
        "place": place(st, g("place")),
    }


def tyre_target(value):
    """{"front": bar, "rear": bar} eller None (borttaget). ValueError när något är orimligt."""
    if value in (None, {}):
        return None
    out = {}
    for k in ("front", "rear"):
        v = value.get(k) if isinstance(value, dict) else None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not TYRE_MIN <= v <= TYRE_MAX:
            raise ValueError(k)
        out[k] = round(float(v), 2)
    return out


def low_wheels(tyres, target) -> list:
    """Hjulen som ligger minst LOW_BAR under det rekommenderade trycket."""
    if not tyres or not target:
        return []
    want = {"vf": "front", "hf": "front", "vb": "rear", "hb": "rear"}
    return [k for k, axle in want.items() if tyres.get(k) is not None and target[axle] - tyres[k] >= LOW_BAR - 1e-9]


def statistics_request(entities, start_iso: str) -> dict:
    e = match(entities)
    return {"start_time": start_iso, "statistic_ids": sorted(e[k] for k in e if k.startswith("tyre_") or k == "odometer"),
            "period": "day", "types": ["mean", "change"], "units": {"pressure": "bar", "distance": "km"}}


def shape_history(entities, result, day_of) -> dict:
    """Dygnsmedel per hjul och körda km per dygn. day_of gör om statistikens starttid (ms) till ett datum.

    En dag utan rad i statistiken saknas i svaret. Den blir inte noll."""
    e, result = match(entities), result if isinstance(result, dict) else {}

    def rows(key, field):
        out = []
        for r in result.get(e.get(key)) or []:
            v = r.get(field)
            if r.get("start") is not None and isinstance(v, (int, float)) and math.isfinite(v):
                out.append({"d": day_of(r["start"]), "v": round(float(v), 3)})
        return out
    return {"tyres": {k: rows(f"tyre_{k}", "mean") for k in WHEELS},
            "km": [{**r, "v": round(max(0.0, r["v"]), 1)} for r in rows("odometer", "change")]}
