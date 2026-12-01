"""charge_probe.py - prova upp batteriets laddeffekt stegvis.

Planen och beställningen använder den inlärda laddeffekten (battery_learning.planning_kw), och den lär sig bara av
de kvartar batteriet faktiskt laddat. Har EnergyWizard själv beställt till exempel 3,2 kW länge blir 3,2 kW det enda
historiken visar, och effekten kan aldrig stiga: den lär sig av sin egen beställning.

Provningen bryter slingan. En gång per kvart, medan planen laddar och batteriet följer beställningen, höjs den effekt
planen räknar med ett steg (standard 1 kW) tills den når effekten i konfigurationen (max_charge_w, annars
max_power_w) eller något stoppar den:
  - säkringen: när laddningen kapas av säkringsskyddet (regeln fuse_cap) eller planen själv kapar effekten mot
    huvudsäkringen höjs inget mer. Själva skyddet i battery_control.decide() är oförändrat och gäller hela tiden.
  - batteriet följer inte: ligger den uppmätta effekten klart under beställningen sätts ett tak vid det batteriet
    visade, och nivån går ned dit.
  - batteriet är nära laddtaket: där avtar laddningen av sig själv, det är inget bevis på en gräns.
Ren logik utan I/O; testas i tests/test_charge_probe.py. Läget hålls i minnet: efter en omstart provar den uppåt
igen, och den inlärda effekten har då hunnit stiga av de snabbare kvartarna.
"""

QUARTER_S = 900
FOLLOW_RATIO = 0.85          # uppmätt effekt minst så här stor andel av beställningen = batteriet följer
STALL_RATIO = 0.70           # under den här andelen = batteriet orkar inte med beställningen
SETTLE_S = 240               # beställningen ska ha gällt så här länge innan vi bedömer den
SOC_MARGIN = 8.0             # procentenheter under laddtaket där laddningen börjar avta av sig själv
MIN_STEP_KW = 0.1
IDLE_RESET_QUARTERS = 48     # 12 timmar utan laddning: glöm nivå och tak, prova om från början nästa gång


class ChargeProbe:
    def __init__(self):
        self.level_kw = None       # effekten planen ska räkna med (och beställa) om den är högre än den inlärda
        self.ceiling_kw = None     # högsta effekt batteriet visat sig klara den här omgången
        self.note = None
        self._quarter = None
        self._idle = 0

    def level(self):
        return self.level_kw

    def reset(self):
        self.level_kw = self.ceiling_kw = self.note = None
        self._idle = 0

    def advance(self, ts, last, measured_w, soc, target_kw, step_kw=1.0, max_soc=100.0,
                since_s=None, available_charge_w=None):
        """Anropas när planen räknas om (en gång per kvart; flera anrop i samma kvart ändrar inget).
        last = senast skrivna beslut (intent, power_w, rule). measured_w = batteriets effekt nu (+ laddar).
        since_s = hur länge det beslutet gällt. Returnerar effekten (kW) planen ska räkna med, eller None."""
        try:
            step = float(step_kw or 0.0)
            target = float(target_kw or 0.0)
        except (TypeError, ValueError):
            step = target = 0.0
        if step < MIN_STEP_KW or target <= 0:
            self.reset()
            return None
        quarter = int(ts // QUARTER_S)
        if quarter == self._quarter:
            return self.level_kw
        self._quarter = quarter

        last = last or {}
        if last.get("intent") != "charge" or not last.get("power_w"):
            self._idle += 1
            if self._idle >= IDLE_RESET_QUARTERS:
                self.reset()
            return self.level_kw
        self._idle = 0

        if last.get("rule") != "plan":
            # Säkringstaket (fuse_cap), minuspris, "toppa nu" m.fl. styr effekten: provningen väntar.
            self.note = "säkringen sätter taket" if last.get("rule") == "fuse_cap" else None
            return self.level_kw
        self.note = None

        cmd_kw = float(last["power_w"]) / 1000.0
        if self.level_kw is not None and cmd_kw + 0.05 < self.level_kw:
            return self.level_kw         # planen kapar själv effekten (säkring/laddtak): inget att höja
        if measured_w is None or (since_s is not None and since_s < SETTLE_S):
            return self.level_kw
        if soc is not None and soc >= float(max_soc) - SOC_MARGIN:
            return self.level_kw
        measured_kw = float(measured_w) / 1000.0

        if measured_kw >= FOLLOW_RATIO * cmd_kw:
            ceiling = target
            if self.ceiling_kw is not None:
                ceiling = min(ceiling, self.ceiling_kw)
            if available_charge_w:
                ceiling = min(ceiling, float(available_charge_w) / 1000.0)
            nxt = min(cmd_kw + step, ceiling)
            if nxt >= cmd_kw + MIN_STEP_KW:
                self.level_kw = round(nxt, 2)
            return self.level_kw
        if measured_kw < STALL_RATIO * cmd_kw and self.level_kw is not None:
            self.ceiling_kw = max(round(measured_kw, 1), MIN_STEP_KW)
            self.level_kw = min(self.level_kw, self.ceiling_kw)
            self.note = f"batteriet klarar bara {self.ceiling_kw:.1f} kW"
        return self.level_kw
