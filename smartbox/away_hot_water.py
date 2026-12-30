"""Varmvattnet i bortaläget för NIBE S1155/S1255 med lokalt REST (lokal utgåva).

gpm.py säger "varmvatten AV" i bortaläget, men utan kopplade varmvattenpunkter når det aldrig pumpen. Den här modulen
stänger av på riktigt och lämnar tillbaka pumpen som den var:

  av        Starttemperaturen sänks till pumpens lägsta (5 °C) i alla tre behovslägena (liten, medel, stor). Då spelar
            det ingen roll vilket läge pumpen själv väljer med Smart control. Stopptemperaturerna sänks också (10 °C):
            med bara starten sänkt laddade Lars S1255 ändå tanken till stoppet ibland, efter ett värmepass (2026-12-24,
            25 och 28). Inte heller det räckte: den laddade ändå, kortare (2026-12-29 och 30, till 42-43 °C). Därför
            slås pumpens egen spärr för varmvatten också på (nibe_water_profiles.py), där pumpen har den. Spärren läses
            igen varje timme, eftersom det inte är känt om den överlever en omstart av pumpen.
  uppvärmning  WARM_BEFORE före hemkomst, eller direkt när användaren väljer Hemma. Har vattnet hunnit svalna värms det
            först till 60 °C mot legionella (start 55, stopp 60).
  klart     Pumpens egna värden skrivs tillbaka.

Pumpens egen periodiska höjning (meny 2.4) har en egen stopptemperatur och rörs aldrig.

Pumpens ursprungliga värden sparas på disk INNAN första skrivningen, så att en omstart inte tappar dem. Vid
återställning skrivs bara värden som fortfarande är våra: har någon ändrat i pumpen under tiden gäller den ändringen.
"""
import json
import os
import tempfile
from datetime import timedelta

OFF_C, OFF_STOP_C = 5.0, 10.0      # pumpens lägsta tillåtna starttemperatur, och ett stopp strax över den
HYGIENE_START_C, HYGIENE_STOP_C = 55.0, 60.0
HYGIENE_BELOW_C = 45.0             # svalare än så har vattnet legat i det område där legionella växer
HYGIENE_AFTER_S = 48 * 3600        # toppgivaren kan vara varm länge medan tankens botten är ljummen
HYGIENE_MAX_S = 12 * 3600          # når vattnet inte 60 °C lämnas pumpen ändå tillbaka
WARM_BEFORE = timedelta(hours=6)
RETRY_S = 300
RECHECK_S = 3600
ALARM_AFTER_S = 3600
LEVELS = ("low", "normal", "high")
FACTORY_START_C = {"low": 45.0, "normal": 48.0, "high": 53.0}   # används bara om originalvärdet inte går att veta
FACTORY_STOP_C = {"low": 48.0, "normal": 51.0, "high": 55.0}

_OFF_TEXT = ", varmvatten AV."


def wanted(away, return_at, now, override="auto"):
    """Ska vattnet vara avstängt nu? "Till" från användaren vinner över bortaläget."""
    if not away or override == "on":
        return False
    return return_at is None or now < return_at - WARM_BEFORE


def explain(log, report):
    """Beslutsraden får bara säga att varmvattnet är av när pumpen har bekräftat det."""
    line = {"on": "💧 Prio 5.5 (VARMVATTEN BORTA): Varmvattnet är inte avstängt i pumpen.",
            "warming": "💧 Prio 5.5 (VARMVATTEN BORTA): Varmvattnet värms inför hemkomsten."}.get(report)
    if line is None or not any("(BORTA)" in row and _OFF_TEXT in row for row in log):
        return log
    return [row.replace(_OFF_TEXT, ".") if "(BORTA)" in row else row for row in log] + [line]


class AwayHotWater:
    def __init__(self, path=None):
        self.path = path
        self.state = None          # None = inte läst än, {} = pumpen är orörd
        self.retry_at = 0
        self.recheck_at = 0
        self.failing_since = None
        self.alarmed = False
        self.report = None         # None = berörs inte, "off", "on" (inte avstängt), "warming"

    # --- disk ---
    def _file(self):
        if self.path is None:
            import ew_settings
            self.path = os.path.join(os.path.dirname(ew_settings.PATH) or ".", "away-hot-water.json")
        return self.path

    def _load(self):
        try:
            with open(self._file(), encoding="utf-8") as f:
                state = json.load(f)
        except FileNotFoundError:
            return {}
        if state and (state.get("phase") not in ("off", "hygiene") or not isinstance(state.get("saved"), dict)):
            raise ValueError("okänt innehåll")
        return state

    def _save(self, state):
        path = self._file()
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".away-hot-water-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.state = state

    # --- pumpen ---
    @staticmethod
    def _write(driver, current, kind, value):
        ok = True
        for level in LEVELS:
            if abs(current[kind][level] - value) > 0.05:
                ok = driver.set_water_profile(kind, level, value) is True and ok
        return ok

    def _turn_off(self, driver, current):
        # Starten först: den får aldrig ligga över stoppet
        return self._write(driver, current, "start", OFF_C) and self._write(driver, current, "stop", OFF_STOP_C)

    def _start_hygiene(self, driver, current):
        # Stoppet först: start får aldrig ligga över stopp
        return self._write(driver, current, "stop", HYGIENE_STOP_C) and self._write(driver, current, "start", HYGIENE_START_C)

    def _restore(self, driver, current):
        """Start får aldrig ligga över stopp: ska stoppet höjas skrivs det först, annars starten."""
        ok = True
        ours = {"start": (OFF_C, HYGIENE_START_C), "stop": (OFF_STOP_C, HYGIENE_STOP_C)}
        for level in LEVELS:
            raising = self.state["saved"]["stop"][level] > current["stop"][level]
            for kind in (("stop", "start") if raising else ("start", "stop")):
                old, now_c = self.state["saved"][kind][level], current[kind][level]
                if abs(old - now_c) > 0.05 and any(abs(now_c - v) <= 0.05 for v in ours[kind]):
                    ok = driver.set_water_profile(kind, level, old) is True and ok
        return ok

    # --- varje varv ---
    def tick(self, driver, *, now, away, want_off, allowed, shadow, water_temp):
        """driver från nibe_water_profiles.build(), None = pumpen stöds inte. now i sekunder. away = bortaläget är på, want_off = vattnet ska vara av nu (wanted()). allowed = EnergyWizard får styra varmvattnet. Returnerar en rad till loggen, eller None."""
        if driver is None or shadow:
            self.report = None     # andra pumpar: som förut. Skuggläge: ingenting skickas, och sparade värden ligger kvar
            return None
        if self.state is None:
            try:
                self.state = self._load()
            except (OSError, ValueError) as e:
                self.report = "on"
                if now < self.retry_at:
                    return None
                self.retry_at = now + RETRY_S
                return f"⚠️ Varmvattnet i bortaläget: sparade pumpvärden går inte att läsa ({type(e).__name__}). Inget skrivs."
        off = want_off and allowed
        st = self.state
        if not st and not off:
            self.report = "on" if away else None
            return None
        if off and st.get("phase") == "off" and st.get("confirmed") and "block" in st:
            if now < self.recheck_at:
                self.report = "off"
                return None
            self.recheck_at = now + RECHECK_S
            if driver.hot_water_blocked() is not False:      # None = går inte att avgöra: samma besked som förut
                self.report = "off"
                return None
        if st.get("phase") == "hygiene" and st.get("confirmed") and not off and allowed:
            self.report = "warming"
            reached = water_temp is not None and water_temp >= HYGIENE_STOP_C
            if not reached and now - st["hygiene_at"] < HYGIENE_MAX_S:
                return None
        self.report = "on" if off else "warming"
        if now < self.retry_at:
            return None
        self.retry_at = now + RETRY_S
        current = driver.read_water_profiles()
        if current is None:
            return self._failed(now)
        if off:
            return self._off(driver, current, now)
        return self._back(driver, current, now, allowed, water_temp)

    def _off(self, driver, current, now):
        if not self.state:
            saved = {k: dict(v) for k, v in current.items()}
            for level in LEVELS:
                if saved["start"][level] <= 10.0:       # redan avstängt utan sparat original
                    saved["start"][level] = FACTORY_START_C[level]
                if saved["stop"][level] <= OFF_STOP_C:
                    saved["stop"][level] = FACTORY_STOP_C[level]
            self._save({"phase": "off", "since": now, "saved": saved})
        elif self.state["phase"] != "off":              # bortaläget slogs på igen under uppvärmningen
            self._save({"phase": "off", "since": now, "saved": self.state["saved"]})
        if not self._turn_off(driver, current):
            return self._failed(now)
        blocked = driver.hot_water_blocked()
        if blocked is False:
            self._save({**self.state, "confirmed": False, "block": True})     # sparas före skrivningen, som originalen
            if not driver.block_hot_water(True):
                return self._failed(now)
        # block saknas i filer från före 2026-12-30: då görs avstängningen om. En spärr vi inte har satt hävs aldrig.
        self._save({**self.state, "confirmed": True, "block": self.state.get("block", False)})
        self.recheck_at = now + RECHECK_S
        self._ok()
        self.report = "off"
        return "💧 Bortaläget: varmvattnet är avstängt i pumpen."

    def _back(self, driver, current, now, allowed, water_temp):
        if self.state.get("block"):                      # spärren först: annars värms inget inför hemkomsten
            if not driver.block_hot_water(False):
                return self._failed(now)
            self._save({k: v for k, v in self.state.items() if k != "block"})
        st = self.state
        cooled = (now - st["since"] >= HYGIENE_AFTER_S or water_temp is None or water_temp < HYGIENE_BELOW_C)
        # Har starttemperaturen ändrats i pumpen under tiden gäller den ändringen: då bara återställning
        untouched = all(abs(v - OFF_C) <= 0.05 for v in current["start"].values())
        if allowed and ((st["phase"] == "off" and cooled and untouched)
                        or (st["phase"] == "hygiene" and not st.get("confirmed"))):
            if st["phase"] == "off":
                self._save({**st, "phase": "hygiene", "hygiene_at": now, "confirmed": False})
            if self._start_hygiene(driver, current):
                self._save({**self.state, "confirmed": True})
                self._ok()
                return "💧 Bortaläget: varmvattnet värms till 60 °C mot legionella innan pumpen går tillbaka till sina egna värden."
            if now - self.state["hygiene_at"] < HYGIENE_MAX_S:
                return self._failed(now)
            current = driver.read_water_profiles()
            if current is None:
                return self._failed(now)
        if not self._restore(driver, current):
            return self._failed(now)
        missed = st["phase"] == "hygiene" and (water_temp is None or water_temp < HYGIENE_STOP_C)
        self._save({})
        self._ok()
        self.report = None
        return ("⚠️ Bortaläget: varmvattnet nådde inte 60 °C. Pumpens egna värden är återställda." if missed
                else "💧 Bortaläget: pumpens egna varmvattenvärden är återställda.")

    def _ok(self):
        self.retry_at, self.failing_since, self.alarmed = 0, None, False

    def _failed(self, now):
        if self.failing_since is None:
            self.failing_since = now
            return "⚠️ Bortaläget: pumpen bekräftade inte varmvattenvärdena. Försöker igen var femte minut."
        return None

    def alarm(self, now):
        """Sant en gång när varmvattnet inte gått att slå på igen på en timme: då behöver någon göra det på pumpen."""
        due = (self.report == "warming" and self.failing_since is not None and not self.alarmed
               and now - self.failing_since >= ALARM_AFTER_S)
        self.alarmed = self.alarmed or due
        return due
