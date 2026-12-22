"""Små, testbara regler för husets energibalans (sol + nät = hus + batteri).

Läsningsinvarianten (#800): saknat/implausibelt är None, aldrig 0. En
komponent som inte finns i installationen är däremot verkligen 0 - det
avgör anroparen (main.py känner HAS_SOLAR/HAS_BATTERY) innan den räknar.
"""
import reading


def plausible_battery_w(power_w, max_power_w=None):
    """Batteriets effekt (+ = laddar), eller None om den saknas eller givaren är orimlig:
    mer än 1,5 × batteriets max (minst 10 kW). #139: en givare i kWh eller växelriktarens
    totala effekt gav 18,2 kW "urladdning". Förut blev det 0, vilket husförbrukningen och
    solkorrigeringen sedan läste som ett stillastående batteri (#800)."""
    limit = max(float(max_power_w or 0), 10000.0) * 1.5
    return reading.power_w(power_w, "batteriets effektgivare", lo=-limit, hi=limit)


def pv_floor_enabled(setting) -> bool:
    """Inställningen pv_floor_from_export (standard på). Av för den som har en pålitlig solgivare och en annan källa
    som exporterar bakom samma mätare (t.ex. ett batteri med stödtjänster): då tolkas inte den exporten som sol."""
    return str(setting).strip().lower() not in ("false", "0", "nej", "no", "off")


def pv_floor_from_export(raw_pv_w, grid_net_w, battery_w, sun_up=True):
    """Solproduktionen kan aldrig vara mindre än den export solen står för (fryst solgivare, t.ex. SolarEdge).
    grid_net_w: + = köper, - = säljer. battery_w: + = laddar. Ett batteri som laddar ur och säljer står för en del av
    exporten, och den delen är inte sol (#175: 7,7 kW "sol" i mörker när batteriet sålde 7,7 kW).
    sun_up=False (solen under horisonten): ingen sol kan finnas, så golvet gäller inte. En liten export i mörkret
    (mätbrus eller ett medelvärde som släpar efter när batteriet nyss slutat ladda ur) blev annars "Sol producerar 113 W".
    Saknad solgivare (None) med känd export ger exportgolvet som undre gräns; saknas både
    solgivare och nätmätare är produktionen okänd (None), inte 0 (#800). Okänt batteri
    (None) ger ingen korrigering alls: exporten kan vara batteriets, och att gissa sol
    vore #175 igen. Batteri som inte finns skickas in som 0 av anroparen."""
    if not sun_up or grid_net_w is None or battery_w is None:
        return raw_pv_w
    export_from_sun = max(0.0, -grid_net_w - max(0.0, -battery_w))
    if raw_pv_w is None:
        return export_from_sun if export_from_sun > 0 else None
    return max(raw_pv_w, export_from_sun)


ZERO_SOLAR_MAX_ELEVATION = 5.0      # grader: med solen lägre än så är 0 W från solcellerna trovärdigt


def sun_elevation(lat, lon, when):
    """Solens höjd över horisonten i grader (enkel formel, fel under en grad). when måste ha tidszon."""
    import math
    from datetime import timezone
    t = when.astimezone(timezone.utc)
    day = t.timetuple().tm_yday + (t.hour + t.minute / 60.0) / 24.0
    g = 2 * math.pi * (day - 1) / 365.0
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                   - 0.040849 * math.sin(2 * g))
    hour_angle = math.radians((t.hour * 60 + t.minute + eq + 4 * lon) / 4.0 - 180.0)
    phi = math.radians(lat)
    s = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(hour_angle)
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))


def zero_solar_is_real(raw_pv_w, elevation_deg, snow_covered=False):
    """Är 0 W från en solgivare som inte rapporterat på länge ett riktigt värde? (lokal utgåva)

    Home Assistant uppdaterar inte tidsstämpeln när värdet står still, så en givare på 0 W såg fryst ut hela natten och
    husets förbrukning blev okänd. 0 W är rätt i mörker, i gryning och skymning och när panelerna är täckta av snö.
    När solen står högre, eller med ett annat värde än 0, gäller spärren mot frysta givare som förut."""
    if raw_pv_w is None or raw_pv_w != 0:
        return False
    return bool(snow_covered) or (elevation_deg is not None and elevation_deg < ZERO_SOLAR_MAX_ELEVATION)


def house_consumption_w(solar_w, grid_net_w, battery_w):
    """Husets förbrukning = sol + nät - batteri (+ = laddar). None om någon del är okänd
    eller summan är implausibel (kraftigt negativ = fel tecken/enhet hos någon givare,
    #139) - förut visades/loggades 0 W, som grafer och ekonomi läste som verkligt (#800).
    Delar som inte finns i installationen skickas in som 0 av anroparen."""
    if solar_w is None or grid_net_w is None or battery_w is None:
        return None
    total = solar_w + grid_net_w - battery_w
    if total < -300:
        return reading.plausible(total, name="husets förbrukning (sol + nät - batteri)",
                                  lo=-300.0, hi=150_000.0, unit="W")
    return total


def pump_el(pump_data: dict | None, estimate_w) -> dict:
    """Värmepumpens eleffekt med källa (#900): elmätare > drivrutin > uppskattad > okänd.

    Uppmätt (compressor_power_w, t.ex. separat elmätare, NIBE lokal register 1048
    eller HeishaMon) när den finns, annars uppskattad ur framledningen när
    kompressorn går. #178: kurvan gav 2192 W när pumpen mätte 437 W (24 Hz), så
    "Oförklarat" blev för litet. Implausibel uppmätt effekt loggas och ignoreras
    (#800) i stället för att tyst falla tillbaka."""
    import pump_meter
    p = pump_data or {}
    measured = reading.power_w(p.get("compressor_power_w"), "värmepumpens effektgivare",
                               lo=0.0, hi=30_000.0)
    source = p.get("compressor_power_source")
    meter_w = measured if source == "elmätare" else None
    driver_w = measured if source != "elmätare" else None
    estimate = float(estimate_w(p.get("forward_temp"))) if p.get("compressor_running") in (1, True) else None
    return pump_meter.resolve(meter_w, driver_w, estimate, p.get("compressor_running"))


def pump_el_w(pump_data: dict | None, estimate_w) -> float:
    """Bara wattalet (okänd effekt räknas som 0 i lastnedbrytningen, som förut)."""
    return pump_el(pump_data, estimate_w)["w"] or 0.0


def estimate_cop(forward_c, brine_in_c):
    """Carnot-baserad COP-uppskattning (klampad till 1,5-6,5), eller None när framledningen eller köldbäraren saknas.
    En saknad givare är inte 0 °C: förut räknades den som 0 (``or 0.0``) och gav ett påhittat COP (#466)."""
    if forward_c is None or brine_in_c is None:
        return None
    delta_t = max(5.0, forward_c - brine_in_c)
    carnot_efficiency = 0.60 - (forward_c * 0.0025)
    return round(max(1.5, min(6.5, ((forward_c + 273.15) / delta_t) * carnot_efficiency)), 2)
