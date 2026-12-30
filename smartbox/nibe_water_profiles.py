"""Varmvattnets start- och stopptemperatur per behovsläge i en NIBE S1155/S1255 (lokalt REST, lokal utgåva).

Egen liten skrivare åt bortaläget (away_hot_water.py). smartbox/drivers är låst till originalets utgåva och ändras inte
här. Pumpens egen spärr "Block hot water" (AUX via Modbus) ligger också här. En egen instans har också egen kvittens, så ett obekräftat varmvattenvärde kan inte spärra rumsbörvärdet.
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

# "AUX via Modbus" i samma tabell, från pumpens version 2.4.3: funktionens nummer i 2740, av/på i 2741.
# Drivrutinen tar bara enhetslösa heltal via fältet operating_mode, så varje register får en egen instans.
BLOCK_HOT_WATER = 34
_AUX = {"function": (2740, [0, BLOCK_HOT_WATER]), "active": (2741, [0, 1])}


class WaterProfiles:
    def __init__(self, connection):
        self._driver = nibe.NibeLocalHeatPumpDriver(connection=connection, points=_POINTS, control_enabled=True)
        self._aux = {name: nibe.NibeLocalHeatPumpDriver(connection=connection, control_enabled=True, points={
            "operating_mode": {"register": register, "register_type": "MODBUS_HOLDING_REGISTER", "allowed_values": values}})
            for name, (register, values) in _AUX.items()}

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

    def hot_water_blocked(self):
        """Är varmvattnet spärrat i pumpen? None = pumpen saknar spärren, svarar inte, eller AUX används till annat."""
        try:
            points = self._driver._read_points()
            function, active = (nibe._number(self._driver._resolve(
                points, {"register": register, "register_type": "MODBUS_HOLDING_REGISTER"}, writable=True)[1])
                for register, _ in _AUX.values())
        except nibe.LocalRestError:
            return None
        if function not in (0, BLOCK_HOT_WATER):
            return None
        return function == BLOCK_HOT_WATER and active == 1

    def block_hot_water(self, blocked):
        """Funktionen väljs först, sedan av/på. Efter hävd spärr lämnas valet på 0, som pumpen hade det.

        På: avbryts vid första obekräftade steget, så att fel funktion aldrig slås på. Av: alla steg görs alltid, och
        det räcker att av och 0 är bekräftade. Nollar pumpen själv valet får det inte stoppa varmvattnet vid hemkomsten."""
        if blocked:
            return self._aux_write("function", BLOCK_HOT_WATER) and self._aux_write("active", 1)
        self._aux_write("function", BLOCK_HOT_WATER)
        return all([self._aux_write("active", 0), self._aux_write("function", 0)])

    def _aux_write(self, name, value):
        self._aux[name]._pending = None
        return self._aux[name]._write("operating_mode", value) is True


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
