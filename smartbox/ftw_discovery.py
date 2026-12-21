"""Auto-upptäckt av FTW-drivrutiner (#1012, FTW-paritet).

FTW:s guide söker på nätverket, testar varje enhet och säger vad som ska
slås på. EnergyWizard buntade redan 98 FTW Lua-drivrutiner, men användaren
måste själv välja drivrutin och fylla i IP — bara fyra märken fick ett
förslag ur HA-skanningen. Den här modulen gör samma sak som FTW:s guide:

1. Katalog: metadata (protokoll, port, enhets-id, förmågor, setup-hint,
   verifieringsstatus) läses ur varje .lua-fil utan att köra den.
2. Sök: TCP-portarna som de lokalt testbara drivrutinerna använder probas
   på husets privata /24 (härlett ur en känd LAN-adress, aldrig gissat
   publikt nät). Bara läsning, bara efter användarens samtycke i webben.
3. Testa: mot varje svarande värd provkörs matchande drivrutiner
   read-only (allow_write=False — skrivningar stoppas i lua_host) och
   det de rapporterar (host.emit) betygssätts på rimlighet. En drivrutin
   som rapporterar nollor på fel enhet är ingen träff.
4. Föreslå: bästa träffen per värd blir ett förslag med drivrutin, IP,
   port, enhets-id, uppmätta värden och vad som ska slås på (setup_hint).
   Styrning föreslås aldrig: förslaget är läsning i skuggläge, och
   overifierad drivrutin namnges ärligt.

Takt: en Modbus-enhet tål en klient i taget, så drivrutinerna provas
sekventiellt per värd (parallellt mellan värdar, begränsat), märkesledtråd
från HA/mDNS går först, och en stark träff stoppar provningen av den
värden i stället för att hamra den med resten av katalogen. Tidsbudgeten
är hård; det som inte hann provas sägs rakt ut i resultatet.

SunSpec-familjen (Fronius, Pixii, SolarEdge, Kostal, SMA) läser alla
samma common block på 40000 för att identifiera enheten. Mot en långsam
wifi-logger med en anslutning i taget är det slöseri och timeout-risk
att låta varje drivrutin läsa det igen (FTW #2515). Därför läses
blocket en gång per värd/port/unit före provningen: är tillverkaren
känd provas bara matchande SunSpec-drivrutiner, övriga hoppas över.
Svarar enheten inte med SunS-markören faller provningen tillbaka på
vanlig ordning — okänt är inte ett nej.

MQTT-, moln-, serieports- och inloggningsdrivrutiner kan inte nätverks-
testas så här (de behöver broker, konto eller P1-port). De listas med
orsak i stället för att låtsas vara provade.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor

FTW_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ftw_drivers")

# Protokoll som går att prova direkt mot en värd på LAN:et.
_TESTABLE = ("modbus", "http", "tcp")
_DEFAULT_PORT = {"modbus": 502, "http": 80, "tcp": 23}
# Kända enhets-id som avviker från 1 men inte står i connection_defaults.
_KNOWN_UNIT = {"sigenergy": 247, "solis": 1}
# Populära märken i svenska hus provas först när ingen ledtråd finns.
_POPULAR = ("sungrow", "huawei", "growatt", "saj", "solax", "solis",
            "foxess_h3_smart", "sigenergy", "ferroamp_modbus", "deye",
            "goodwe", "kostal", "fronius", "sma", "alphaess", "sofar",
            "solaredge", "victron", "pixii", "zap", "sonnen", "easee",
            "zaptec", "garo", "wallbox", "goe", "keba", "alfen", "ctek",
            "abb", "mennekes", "shelly", "heishamon", "ctc", "nibe")

# Drivrutiner som identifierar enheten via SunSpec common block (40000).
# SMA läser sin karta från 30000, men en enhet som svarar med en annan
# tillverkare på 40000 är ändå inte en SMA — den hoppas över då.
_SUNSPEC_DRIVERS = frozenset({
    "fronius", "fronius_smart_meter", "kostal", "pixii", "sma", "sma_pv",
    "solaredge", "solaredge_legacy", "solaredge_pv",
})

_STR = r'"([^"]*)"'


def _field(src: str, name: str):
    m = re.search(rf"\b{name}\s*=\s*{_STR}", src)
    return m.group(1) if m else None


def _list_field(src: str, name: str) -> list:
    m = re.search(rf"\b{name}\s*=\s*\{{([^}}]*)\}}", src)
    if not m:
        return []
    return re.findall(_STR, m.group(1))


def parse_driver(name: str, src: str) -> dict:
    """Metadata ur en .lua-fil, utan att köra den."""
    proto = _field(src, "PROTOCOL") or (_list_field(src, "protocols") or [""])[0]
    defaults = re.search(r"connection_defaults\s*=\s*\{([^}]*)\}", src)
    port = unit = None
    if defaults:
        pm = re.search(r"\bport\s*=\s*(\d+)", defaults.group(1))
        um = re.search(r"\bunit_id\s*=\s*(\d+)", defaults.group(1))
        port = int(pm.group(1)) if pm else None
        unit = int(um.group(1)) if um else None
    caps = _list_field(src, "capabilities")
    return {
        "driver": name,
        "name": _field(src, "name") or name,
        "manufacturer": _field(src, "manufacturer") or "",
        "protocol": (proto or "").lower(),
        "capabilities": caps,
        "port": port or _DEFAULT_PORT.get((proto or "").lower()),
        "unit_id": unit or _KNOWN_UNIT.get(name, 1),
        "setup_hint": _field(src, "setup_hint") or "",
        "verification": _field(src, "verification_status") or "experimental",
        "description": _field(src, "description") or "",
    }


def not_testable_reason(meta: dict) -> str | None:
    """Varför drivrutinen inte nätverkstestas, eller None om den kan det."""
    name, proto, caps = meta["driver"], meta["protocol"], meta["capabilities"]
    if name == "hello":
        return "exempeldrivrutin"
    if "apicreds" in caps or name.endswith("_cloud"):
        return "kräver konto/inloggning"
    if "vehicle" in caps:
        return "bil via moln/app, inte LAN-enhet"
    if proto == "mqtt":
        return "pratar MQTT via broker, provas via MQTT-sökningen"
    if proto in ("serial", "standalone", "websocket", ""):
        return f"protokollet {proto or 'okänt'} nås inte med en LAN-probe"
    if proto not in _TESTABLE:
        return f"protokollet {proto} nås inte med en LAN-probe"
    if not meta.get("port"):
        return "ingen känd port"
    return None


def catalog(folder: str | None = None) -> list[dict]:
    """Alla buntade drivrutiner med metadata + testbarhet."""
    folder = folder or FTW_DIR
    out = []
    try:
        names = sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".lua"))
    except OSError:
        return out
    for name in names:
        try:
            with open(os.path.join(folder, name + ".lua"), encoding="utf-8",
                      errors="replace") as fh:
                meta = parse_driver(name, fh.read())
        except OSError:
            continue
        meta["not_testable"] = not_testable_reason(meta)
        out.append(meta)
    return out


# --------------------------------------------------------------- rimlighet
# FTW:s datamodell: pv.w negativ = produktion, battery.w + = laddar,
# meter.w + = import. En felaktig drivrutin på fel enhet rapporterar
# typiskt nollor, tomt eller fysiskt orimliga tal — det är ingen träff.

def _num(value):
    return float(value) if isinstance(value, (int, float)) \
        and not isinstance(value, bool) else None


def score_emits(emits: dict, meta: dict, info: dict | None = None) -> dict:
    """Betyg på det en provkörd drivrutin rapporterade.

    Returnerar {score, strong, values, found}: score 0 = ingen träff,
    strong = tillräckligt för att sluta prova andra drivrutiner på värden.
    """
    emits = emits or {}
    values, found, score = {}, [], 0
    pv = emits.get("pv") or {}
    bat = emits.get("battery") or {}
    meter = emits.get("meter") or {}
    ev = emits.get("ev") or emits.get("v2x_charger") or {}
    heat = emits.get("heatpump") or {}

    w = _num(pv.get("w", pv.get("W")))
    if w is not None and -100_000 <= w <= 100_000:
        values["pv_w"] = round(abs(w))
        if w != 0:
            score += 30
            found.append("pv")
    soc = _num(bat.get("soc"))
    frac = _num(bat.get("SoC_nom_fract"))
    if soc is not None and 0 < soc <= 1:
        soc = soc * 100
    if soc is None and frac is not None and 0 <= frac <= 1:
        soc = frac * 100
    if soc is not None and 0 <= soc <= 100:
        values["battery_soc_pct"] = round(soc)
        if soc > 0:      # 0 % på fel enhet är nollor, inte ett batteri
            score += 35
            found.append("battery")
    bw = _num(bat.get("w", bat.get("W")))
    if bw is not None and -50_000 <= bw <= 50_000:
        values["battery_w"] = round(bw)
        if bw != 0:
            score += 20
            if "battery" not in found:
                found.append("battery")
    mw = _num(meter.get("w", meter.get("W")))
    if mw is not None and -100_000 <= mw <= 100_000 and mw != 0:
        values["meter_w"] = round(mw)
        score += 25
        found.append("meter")
    ew = _num(ev.get("w", ev.get("W", ev.get("power_w"))))
    if ew is not None and 0 <= ew <= 50_000:
        values["ev_w"] = round(ew)
        if ew != 0:
            score += 25
            found.append("ev")
    if ev.get("status") or ev.get("state"):
        values["ev_status"] = str(ev.get("status") or ev.get("state"))[:40]
        score += 10
        if "ev" not in found:
            found.append("ev")
    temp = _num(heat.get("outdoor_c", heat.get("outdoor_temp")))
    if temp is not None and -40 <= temp <= 50:
        values["outdoor_c"] = temp
        score += 20
        found.append("heatpump")
    # Identitet som drivrutinen själv läst ur enheten väger tungt.
    info = info or {}
    maker = str(info.get("make") or "").lower()
    # Identitet räknas bara med riktiga värden: flera drivrutiner sätter
    # make innan första läsningen lyckats, även mot en död värd.
    if found and maker and meta.get("manufacturer") \
            and maker in meta["manufacturer"].lower():
        score += 40
        values["make"] = str(info["make"])[:40]
    if found and info.get("model"):
        values["model"] = str(info["model"])[:40]
        score += 10
    # Förmågor som faktiskt gav värden, inte bara utlovades i metadata.
    caps = set(meta.get("capabilities") or [])
    matched = [c for c in found if c in caps or (c == "pv" and "pv" in caps)]
    if found and matched:
        score += 5 * len(matched)
    return {"score": score, "strong": score >= 45 and bool(found),
            "values": values, "found": found}


# ------------------------------------------------------------------- sök

def private_subnet(base_ip: str | None) -> ipaddress.IPv4Network | None:
    """Husets /24 ur en känd LAN-adress. Publika nät skannas aldrig."""
    if not base_ip:
        return None
    try:
        ip = ipaddress.ip_address(str(base_ip).strip())
    except ValueError:
        return None
    if not isinstance(ip, ipaddress.IPv4Address) or not ip.is_private \
            or ip.is_loopback or ip.is_link_local:
        return None
    return ipaddress.ip_network(f"{ip}/24", strict=False)


def _tcp_open(ip: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_ports(subnet, ports, timeout=0.35, max_workers=96,
               probe=None) -> dict:
    """{ip: [öppna portar]} på nätet. Bara TCP-connect, ingen data skickas."""
    probe = probe or _tcp_open
    hosts = [str(ip) for ip in subnet.hosts()]
    jobs = [(ip, port) for ip in hosts for port in ports]
    open_map: dict[str, list[int]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for (ip, port), is_open in zip(
                jobs, pool.map(lambda j: probe(j[0], j[1], timeout), jobs)):
            if is_open:
                open_map.setdefault(ip, []).append(port)
    return open_map


def _hint_rank(meta: dict, hints: list[str]) -> int:
    """0 = märket nämns i ledtrådarna (HA/mDNS), annars popularitetsordning."""
    blob = " ".join(hints).lower()
    maker = (meta.get("manufacturer") or "").lower()
    name = meta["driver"].lower()
    if blob and ((maker and maker in blob) or name.split("_")[0] in blob):
        return 0
    for i, popular in enumerate(_POPULAR):
        if name.startswith(popular):
            return 1 + i
    return 100


def order_drivers(metas: list[dict], hints: list[str]) -> list[dict]:
    return sorted(metas, key=lambda m: (_hint_rank(m, hints),
                                        0 if m["verification"] in
                                        ("production", "tested") else 1,
                                        m["driver"]))


def test_driver(meta: dict, host: str, timeout: float = 2.0) -> dict:
    """Provkör en drivrutin read-only mot värden. Skriver aldrig."""
    from drivers import lua_host
    path = os.path.join(FTW_DIR, meta["driver"] + ".lua")
    drv = lua_host.LuaDriver(path, host=host, port=int(meta["port"]),
                             unit_id=int(meta["unit_id"]), config={},
                             allow_write=False, timeout=timeout,
                             log=lambda *a: None)
    try:
        emits, _nxt = drv.poll()
        # En andra poll: flera drivrutiner rapporterar först när svaret
        # från första läsningen landat.
        if not emits:
            emits, _nxt = drv.poll()
        return {"emits": emits or {}, "info": dict(drv.info or {})}
    finally:
        try:
            drv.close()
        except Exception:
            pass


def read_sunspec_common(host: str, port: int, unit_id: int,
                        timeout: float = 2.0) -> str | None:
    """Tillverkare ur SunSpec common block, läst en gång. Bara läsning.

    Holding först (Fronius/Pixii/Kostal), input om holding inte gav
    SunS-markören (SolarEdge speglar blocket på input). None = enheten
    svarade inte som SunSpec på 40000, eller gick inte att läsa.
    """
    try:
        from pymodbus.client import ModbusTcpClient
    except ImportError:
        return None
    try:
        import sunspec
    except ImportError:                      # paketimport i stället för platt
        from smartbox import sunspec         # type: ignore
    client = None
    try:
        try:
            client = ModbusTcpClient(host, port=int(port),
                                     timeout=timeout, retries=0)
        except TypeError:                    # äldre pymodbus
            client = ModbusTcpClient(host, port=int(port), timeout=timeout)
        if not client.connect():
            return None
        for fn in (client.read_holding_registers,
                   client.read_input_registers):
            try:
                try:
                    r = fn(40000, count=20, device_id=int(unit_id))
                except TypeError:
                    r = fn(40000, count=20, slave=int(unit_id))
            except Exception:
                continue
            if r is None or r.isError():
                continue
            maker = sunspec.parse_common_block(list(r.registers))
            if maker:
                return maker
        return None
    except Exception:
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def _maker_matches(maker: str, meta: dict) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())  # noqa: E731
    a, b = norm(maker), norm(meta.get("manufacturer") or "")
    return bool(a and b and (a.startswith(b) or b.startswith(a)))


def _sunspec_order(candidates: list[dict], host: str, deadline: float,
                   reader) -> tuple[list[dict], dict]:
    """Läs common block en gång per (port, unit) med ≥2 SunSpec-kandidater.

    Känd tillverkare: matchande SunSpec-drivrutiner först, övriga
    SunSpec-drivrutiner bort (de skulle bara läsa samma block och få
    fel märke). Okänd: kandidaterna orörda. Returnerar (ordning,
    {(port, unit): tillverkare}) — läsningen cachas i anropet, så
    blocket läses aldrig två gånger mot samma enhet.
    """
    groups: dict[tuple[int, int], list[dict]] = {}
    for m in candidates:
        if m["driver"] in _SUNSPEC_DRIVERS and m["protocol"] == "modbus":
            groups.setdefault((int(m["port"]), int(m["unit_id"])),
                              []).append(m)
    makers = {}
    for (port, unit), group in groups.items():
        if len(group) < 2:
            continue
        remaining = deadline - time.monotonic()
        if remaining < 0.5:
            break
        try:
            maker = reader(host, port, unit, min(2.0, remaining))
        except Exception:
            maker = None
        if maker:
            makers[(port, unit)] = maker
    if not makers:
        return candidates, makers
    matching, rest = [], []
    for m in candidates:
        key = (int(m["port"]), int(m["unit_id"]))
        if m["driver"] in _SUNSPEC_DRIVERS and key in makers:
            if _maker_matches(makers[key], m):
                matching.append(m)
            # Annars: fel märke på samma block — prova inte alls.
        else:
            rest.append(m)
    return matching + rest, makers


def probe_host(host: str, open_ports: list[int], metas: list[dict],
               hints: list[str], deadline: float, tester=None,
               sunspec_reader=None) -> dict:
    """Prova drivrutiner sekventiellt mot en värd tills stark träff/budget."""
    # Riktig common-block-läsning bara i riktig provning; injicerad
    # tester (tester) ska aldrig utlösa nätverkstrafik av sig själv.
    reader = sunspec_reader or (read_sunspec_common if tester is None
                                else lambda *a: None)
    tester = tester or test_driver
    candidates = [m for m in metas if not m["not_testable"]
                  and int(m["port"]) in open_ports]
    ordered = order_drivers(candidates, hints)
    ordered, makers = _sunspec_order(ordered, host, deadline, reader)
    tried, best = 0, None
    for meta in ordered:
        if time.monotonic() >= deadline:
            break
        tried += 1
        try:
            result = tester(meta, host)
        except Exception:
            continue
        scored = score_emits(result.get("emits"), meta, result.get("info"))
        if scored["score"] <= 0 or not scored["found"]:
            continue
        hit = {**meta, "host": host, **scored}
        if best is None or scored["score"] > best["score"]:
            best = hit
        if scored["strong"]:
            break
    return {"host": host, "open_ports": open_ports, "tried": tried,
            "candidates": len(ordered), "best": best,
            "sunspec_makers": {f"{p}/{u}": maker
                               for (p, u), maker in makers.items()}}


def proposal(hit: dict) -> dict:
    """Förslaget som visas för användaren: läsning, skuggläge, ärligt."""
    found = hit.get("found") or []
    kind = ("battery" if "battery" in found else
            "solar" if "pv" in found else
            "charger" if "ev" in found else
            "heat_pump" if "heatpump" in found else "meter")
    values = hit.get("values") or {}
    bits = []
    if "battery_soc_pct" in values:
        bits.append(f"batteri {values['battery_soc_pct']} %")
    if "pv_w" in values:
        bits.append(f"sol {values['pv_w']} W")
    if "meter_w" in values:
        bits.append(f"mätare {values['meter_w']} W")
    if "battery_w" in values:
        bits.append(f"batterieffekt {values['battery_w']} W")
    if "ev_w" in values:
        bits.append(f"laddbox {values['ev_w']} W")
    verified = hit.get("verification") in ("production", "tested")
    why = (f"{hit['name']} svarade på {hit['host']}:{hit['port']} och "
           f"rapporterade {', '.join(bits) or 'rimliga värden'} när "
           f"drivrutinen {hit['driver']} provkördes läsande. "
           + ("Drivrutinen är verifierad av FTW. " if verified else
              "Drivrutinen är inte verifierad på riktig hårdvara hos oss, "
              "så börja i skuggläge. ")
           + "Styrning är av tills du själv slår på den.")
    return {
        "driver": hit["driver"], "name": hit["name"],
        "manufacturer": hit.get("manufacturer") or "",
        "host": hit["host"], "port": int(hit["port"]),
        "unit_id": int(hit["unit_id"]), "kind": kind,
        "found": found, "values": values, "score": hit["score"],
        "strong": bool(hit.get("strong")),
        "verification": hit.get("verification") or "experimental",
        "setup_hint": hit.get("setup_hint") or "",
        "battery": "battery" in found or "battery" in
                   (hit.get("capabilities") or []),
        "solar": "pv" in found or "pv" in (hit.get("capabilities") or []),
        "why": why,
        "config": {"driver": "ftw",
                   "ftw": {"driver": hit["driver"], "host": hit["host"],
                           "port": int(hit["port"]),
                           "unit_id": int(hit["unit_id"])},
                   "control": "samarbete"},
    }


def discover(base_ip: str | None, hints: list[str] | None = None,
             budget_s: float = 75.0, metas: list[dict] | None = None,
             scanner=None, tester=None) -> dict:
    """Hela auto-upptäckten: sök nätverk, testa, föreslå.

    Returnerar {ok, why, proposals, hosts, tested_drivers,
    not_testable:[{driver, reason}]}. Skriver aldrig något.
    """
    metas = metas if metas is not None else catalog()
    not_testable = [{"driver": m["driver"], "reason": m["not_testable"]}
                    for m in metas if m["not_testable"]]
    subnet = private_subnet(base_ip)
    if subnet is None:
        return {"ok": False, "proposals": [], "hosts": [],
                "tested_drivers": 0, "not_testable": not_testable,
                "why": "Känner ingen privat LAN-adress att söka på ännu. "
                       "Fyll i Home Assistant- eller pumpadressen först, "
                       "så söker vi på samma nät."}
    testable = [m for m in metas if not m["not_testable"]]
    ports = sorted({int(m["port"]) for m in testable})
    started = time.monotonic()
    open_map = (scanner or scan_ports)(subnet, ports)
    deadline = started + budget_s
    hints = hints or []
    hosts = sorted(open_map)
    results = []
    if hosts:
        with ThreadPoolExecutor(max_workers=min(8, len(hosts))) as pool:
            results = list(pool.map(
                lambda h: probe_host(h, open_map[h], metas, hints,
                                     deadline, tester=tester), hosts))
    proposals = [proposal(r["best"]) for r in results if r["best"]]
    proposals.sort(key=lambda p: -p["score"])
    tested = sum(r["tried"] for r in results)
    exhausted = any(r["tried"] < r["candidates"] and not
                    (r["best"] and r["best"]["strong"]) for r in results)
    why = (f"Sökte {subnet} på portarna "
           f"{', '.join(str(p) for p in ports)}, {len(hosts)} värdar "
           f"svarade, {tested} drivrutiner provkördes läsande. "
           + (f"{len(proposals)} förslag hittades." if proposals else
              "Ingen drivrutin rapporterade rimliga värden. Kontrollera "
              "att Modbus TCP är påslaget i enheten (många tillverkare "
              "skickar det avstängt) och sök igen.")
           + (" Tidsbudgeten tog slut innan alla drivrutiner hann provas "
              "på alla värdar." if exhausted else ""))
    return {"ok": True, "why": why, "proposals": proposals,
            "hosts": [{"host": r["host"], "open_ports": r["open_ports"],
                       "tried": r["tried"]} for r in results],
            "tested_drivers": tested, "not_testable": not_testable,
            "subnet": str(subnet)}
