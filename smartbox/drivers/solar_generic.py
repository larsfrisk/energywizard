"""GenericNumberSolarDriver: täcker växelriktare utan egen drivrutin, genom att läsa/
skriva entiteter husets egen HA-integration redan exponerar - exakt den väg
SolarDriver:s ABC-docstring själv föreslår ("en redan existerande HA-entitet
(number/switch) ... föredras när den finns"). Exportgräns som en vanlig
number-entitet är vanligt hos flera märken, inte bara SolarEdge.

Två former av exportgräns stöds, beroende på vad integrationen exponerar:

  export_limit_pct  number i PROCENT (0-100). T.ex. Growatt via 0xAHA/Growatt_ModbusTCP
                    ("Export Limit Power", %), Fronius-numbers i %.
  export_limit_w    number i WATT. T.ex. Sungrow via mkaiser/Sungrow-SHx-Inverter-Modbus-
                    Home-Assistant ("Export power limit", W, steg 100). Procenten från gpm.py
                    räknas om mot export_limit_max_w (ett tal i configen), annars mot
                    entitetens egen 'max'-attribut. Okänt max = ingen strypning (False),
                    hellre det än att gissa fram en wattsiffra.

  export_limit_switch  valfri switch som måste vara PÅ för att gränsen ska gälla (Sungrows
                    "Export power limit"-switch styr registret för gränsläget). Slås på när
                    vi stryper, av igen vid 100 %, så växelriktaren lämnas som den var.

Flera växelriktare (#1050, t.ex. två Sungrow): export_limit_w/export_limit_pct/export_limit_switch
som listor i samma ordning. Procenten sätts per växelriktare mot dess EGET max (export_limit_max_w
som lista i samma ordning, ett tal = samma max för alla, annars varje entitets max-attribut),
alla switchar slås på under 100 % och av vid 100 %, och avläsningen vägs efter växelriktarnas max
(lika vikt utan kända max för procentformen). Okänt max på någon växelriktare = ingen skrivning alls.
Skalär form beter sig exakt som förut.
"""
from drivers.host import homeassistant
from drivers.solar import SolarDriver


class GenericNumberSolarDriver(SolarDriver):
    """Default för växelriktare utan egen drivrutin. Effekt/dagsenergi är valfria
    sensor-entiteter; exportgräns kräver en number-entitet (procent eller watt)."""
    def __init__(self, entities: dict | None = None):
        self._e = entities or {}

    def _sum(self, ents, reader=None):
        """En entitet eller en lista (eller kommaseparerat). Lista = reserv i tur och ordning (som SolarEdge-drivrutinen:
        snabb Modbus först, molnet som reserv). Med sum_inverters: true summeras listan i stället - flera
        växelriktare (roadmap 2026-11-07); svarar en inte är totalen okänd (None) - aldrig en delsumma, aldrig 0."""
        if not ents:
            return None
        if isinstance(ents, str):
            ents = [e.strip() for e in ents.split(",")]
        read = reader or homeassistant._get_numeric_state
        vals = [read(e) for e in ents if isinstance(e, str) and "." in e]
        vals = [v if isinstance(v, (int, float)) and v == v else None for v in vals]
        if self._e.get("sum_inverters"):
            # FTW-lärdomen: okänt är inte senaste värdet och en delsumma är
            # ingen total. Svarar en av flera växelriktare inte (unavailable)
            # är totalen okänd (None), aldrig summan av resten.
            if not vals or any(v is None for v in vals):
                return None
            return sum(vals)
        vals = [v for v in vals if v is not None]
        return vals[0] if vals else None

    def read_production(self) -> dict:
        status_e = self._e.get("status")
        return {
            # Effekt läses enhetsmedvetet: kW räknas om, en energigivare (kWh) vald
            # som effektgivare avvisas i stället för att läsas som watt (#913).
            "pv_power_w": self._sum(self._e.get("pv_power_w"), reader=homeassistant.get_power_w),
            "today_kwh": self._sum(self._e.get("today_kwh")),
            "status": homeassistant._get_raw_state(status_e) if isinstance(status_e, str) and status_e else None,
        }

    def supports_curtailment(self) -> bool:
        return bool(self._e.get("export_limit_pct") or self._e.get("export_limit_w"))

    @staticmethod
    def _as_list(v):
        if isinstance(v, (list, tuple)):
            return [x for x in v if isinstance(x, str) and x]
        if isinstance(v, str) and v:
            return [e.strip() for e in v.split(",") if e.strip()]
        return []

    @staticmethod
    def _is_list(v) -> bool:
        return isinstance(v, (list, tuple)) or (isinstance(v, str) and "," in v)

    def _max_w(self, entity=None, index=None):
        """En växelriktares max i watt: export_limit_max_w (lista = per växelriktare i samma
        ordning, tal = samma för alla) vinner över entitetens eget max-attribut."""
        cfg = self._e.get("export_limit_max_w")
        if isinstance(cfg, (list, tuple)):
            cfg = cfg[index] if index is not None and index < len(cfg) else None
        if cfg is not None:
            try:
                return float(cfg)
            except (TypeError, ValueError):
                return None
        attr = homeassistant.get_attribute(entity if entity is not None else self._e.get("export_limit_w"), "max")
        try:
            return float(attr) if attr is not None else None
        except (TypeError, ValueError):
            return None

    def _switches(self, count=None):
        """Switch(ar) i växelriktarordning: en skalär switch gäller alla, en lista paras indexvis
        (saknad post = ingen switch för den växelriktaren)."""
        sw = self._e.get("export_limit_switch")
        if not sw:
            return [None] * count if count else []
        if self._is_list(sw):
            lst = self._as_list(sw)
            return (lst + [None] * count)[:count] if count else lst
        return [sw] * count if count else [sw]

    def _set_switch(self, on: bool) -> bool:
        # Alla switchar försöks: en som fallerar ska inte lämna resten oskrivna.
        results = [bool(homeassistant.set_switch(sw, on)) for sw in self._switches() if sw]
        return all(results)

    def set_export_limit_pct(self, pct: int) -> bool:
        pct = max(0, min(100, int(pct)))
        pct_e = self._e.get("export_limit_pct")
        w_e = self._e.get("export_limit_w")
        if pct_e and not self._is_list(pct_e):
            ok = homeassistant.set_number(pct_e, pct)
        elif w_e and not self._is_list(w_e) and not pct_e:
            max_w = self._max_w()
            if not max_w or max_w <= 0:
                print(f"⚠️ Sol: okänt max för {w_e} - sätt export_limit_max_w i house_config.yaml. Stryper inte.")
                return False
            ok = homeassistant.set_number(w_e, int(round(max_w * pct / 100.0)))
        elif pct_e or w_e:
            # Flera växelriktare: procenten mot varje växelriktares eget max. Alla max kontrolleras
            # FÖRE första skrivningen - okänt max någonstans betyder ingen strypning alls, aldrig
            # en delvis strypt anläggning med gissad wattsiffra.
            if pct_e:
                writes = [(e, pct) for e in self._as_list(pct_e)]
            else:
                writes = []
                for i, e in enumerate(self._as_list(w_e)):
                    max_w = self._max_w(e, i)
                    if not max_w or max_w <= 0:
                        print(f"⚠️ Sol: okänt max för {e} - sätt export_limit_max_w i house_config.yaml. Stryper inte.")
                        return False
                    writes.append((e, int(round(max_w * pct / 100.0))))
            if not writes:
                return False
            results = [bool(homeassistant.set_number(e, v)) for e, v in writes]
            ok = all(results)
        else:
            return False
        # Gränsläget på först när gränsen är skriven (aldrig ett ögonblick med gammal låg gräns
        # aktiv), och av igen vid 100 % så växelriktaren lämnas som den var. Alla switchar tillsammans.
        return ok and self._set_switch(pct < 100)

    def get_export_limit_pct(self) -> float | None:
        pct_e = self._e.get("export_limit_pct")
        w_e = self._e.get("export_limit_w")
        if pct_e and not self._is_list(pct_e):
            return homeassistant._get_numeric_state(pct_e)
        if w_e and not self._is_list(w_e) and not pct_e:
            sw = self._e.get("export_limit_switch")
            if sw and homeassistant._get_numeric_state(sw) == 0.0:
                return 100.0                     # gränsläget avslaget = ingen strypning
            w = homeassistant._get_numeric_state(w_e)
            max_w = self._max_w()
            if w is None or not max_w:
                return None
            return max(0.0, min(100.0, round(100.0 * float(w) / max_w, 1)))
        if not (pct_e or w_e):
            return None
        # Flera växelriktare: vägt medelvärde efter varje växelriktares max (lika vikt för
        # procentformen utan kända max). En avslagen switch = den växelriktaren är ostrypt (100 %),
        # oavsett vad dess number råkar stå på. Okänt värde/max = okänt svar, aldrig ett medelvärde
        # över bara dem som svarade.
        entities = self._as_list(pct_e or w_e)
        if not entities:
            return None
        switches = self._switches(len(entities))
        off = [bool(sw) and homeassistant._get_numeric_state(sw) == 0.0 for sw in switches]
        if all(off):
            return 100.0
        vals, weights, known = [], [], []
        for i, e in enumerate(entities):
            max_w = self._max_w(e, i) if w_e and not pct_e else self._cfg_max_w(i)
            if off[i]:
                vals.append(100.0)
            elif pct_e:
                v = homeassistant._get_numeric_state(e)
                if v is None:
                    return None
                vals.append(max(0.0, min(100.0, float(v))))
            else:
                w = homeassistant._get_numeric_state(e)
                if w is None or not max_w or max_w <= 0:
                    return None
                vals.append(max(0.0, min(100.0, 100.0 * float(w) / max_w)))
            if w_e and not pct_e and (not max_w or max_w <= 0):
                return None                      # vikten okänd: det vägda svaret vore en gissning
            known.append(bool(max_w and max_w > 0))
            weights.append(max_w if max_w and max_w > 0 else 1.0)
        if pct_e and not all(known):
            weights = [1.0] * len(vals)          # delvis kända max väger skevt - lika vikt i stället
        return round(sum(v * w for v, w in zip(vals, weights)) / sum(weights), 1)

    def _cfg_max_w(self, index):
        """export_limit_max_w ur configen för växelriktare index (vikt för procentformen), annars None."""
        cfg = self._e.get("export_limit_max_w")
        if isinstance(cfg, (list, tuple)):
            cfg = cfg[index] if index < len(cfg) else None
        try:
            return float(cfg) if cfg is not None else None
        except (TypeError, ValueError):
            return None
