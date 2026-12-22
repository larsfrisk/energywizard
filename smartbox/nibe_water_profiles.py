"""Varmvattnets start- och stopptemperatur per behovsläge i en NIBE S1155/S1255 (lokalt REST, lokal utgåva).

Egen liten skrivare åt bortaläget (away_hot_water.py). smartbox/drivers är låst till originalets utgåva och ändras inte
här. En egen instans har också egen kvittens, så ett obekräftat varmvattenvärde kan inte spärra rumsbörvärdet.
Certifikat, enhetens identitet, skrivbarhet, enhet, gränser, skuggläge och återläsning kontrolleras av drivrutinen.
"""
import re

import drivers.heatpump_nibe_local as nibe

_MODELS = re.compile(r"\bS(?:1155|1255)(?:\b|-)", re.I)
# Holding-register och pumpens egna gränser, samma tabell (M12676SV) som drivrutinens läsregister
_REGISTERS = {"start": {"high": (58, [5, 70]), "normal": (59, [5, 60]), "low": (60, [5, 55])},
              "stop": {"high": (62, [5, 70]), "normal": (63, [5, 65]), "low": (64, [5, 60])}}
_POINTS = {f"profile_{kind}_{level}": {"register": register, "register_type": "MODBUS_HOLDING_REGISTER",
                                       "unit": "°C", "limits": limits}
           for kind, levels in _REGISTERS.items() for level, (register, limits) in levels.items()}


class WaterProfiles:
    def __init__(self, connection):
        self._driver = nibe.NibeLocalHeatPumpDriver(connection=connection, points=_POINTS, control_enabled=True)

    def read_water_profiles(self):
        """{"start"/"stop": {"low"/"normal"/"high": °C}} när alla sex går att läsa och skriva, annars None."""
        try:
            points = self._driver._read_points()
            return {kind: {level: nibe._number(self._driver._resolve(points, _POINTS[f"profile_{kind}_{level}"], writable=True)[1])
                           for level in levels} for kind, levels in _REGISTERS.items()}
        except nibe.LocalRestError:
            return None

    def set_water_profile(self, kind, level, target_c):
        self._driver._pending = None      # ett absolut börvärde är ofarligt att skicka igen
        return self._driver._write(f"profile_{kind}_{level}", target_c)


def build(house):
    """None när huset inte har en styrd S1155/S1255, eller när installationen har egna varmvattenpunkter: då sköter de
    bortaläget och inget rörs här."""
    hp = (house or {}).get("heat_pump") or {}
    connection = hp.get("connection") or {}
    if (hp.get("enabled") is not True or hp.get("driver") != "nibe_local" or hp.get("control_enabled") is not True
            or not _MODELS.search(str(connection.get("expected_product") or ""))
            or {"water_start", "water_stop"} & set(hp.get("points") or {})):
        return None
    return WaterProfiles(connection)
