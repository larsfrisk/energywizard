"""Rumsbörvärdet till värmepumpen, med ny kontroll innan det räknas som misslyckat (lokal utgåva).

En NIBE med lokalt REST kan visa det gamla värdet direkt efter skrivningen. Drivrutinen läser tillbaka en enda gång och
svarar då False, fast pumpen tagit värdet: loggen sa att pumpen inte svarar vid nästan varje nytt börvärde (Lars 2026-12-26).
Drivrutinen (smartbox/drivers, låst till originalets utgåva) skickar aldrig om ett obekräftat värde: ett nytt anrop läser
först pumpen, och skriver bara om det förra värdet har landat. Därför är det ofarligt att fråga igen.

Går skrivningen förlorad (nätavbrott) landar det förra värdet aldrig, och drivrutinen skulle neka alla nya börvärden tills
appen startas om. Därför glöms ett obekräftat värde när frågorna är slut: ett rumsbörvärde är absolut och ofarligt att skicka
igen. En obekräftad start av extra varmvatten släpps däremot aldrig här. Samma rättning finns i originalet 1.2.432.
"""
import time

from drivers.heatpump_nibe_local import NibeLocalHeatPumpDriver

WAITS_S = (1.0, 1.0, 2.0)
MAX_S = 6.0      # huvudslingan väntar på svaret: efter så här lång tid görs inget nytt försök


def _forget(driver):
    """Släpp ett obekräftat värde, så att det inte spärrar nästa. Extra varmvatten är en start och måste bekräftas."""
    if driver._pending is not None and driver._pending[0] != driver._bindings.get("hot_water_boost"):
        driver._pending = None


def set_room_temp(driver, target_c, *, sleep=time.sleep, clock=time.monotonic):
    """True när pumpen har börvärdet, som drivrutinens set_room_temp."""
    if not isinstance(driver, NibeLocalHeatPumpDriver):
        return bool(driver.set_room_temp(target_c))
    _forget(driver)                       # kvar från en annan skrivning, till exempel driftläget
    try:
        return _set_confirmed(driver, target_c, sleep, clock)
    finally:
        _forget(driver)


def _set_confirmed(driver, target_c, sleep, clock):
    if driver.set_room_temp(target_c):
        return True
    if driver._pending is None:           # inget obekräftat: värdet avvisades, eller bekräftades i återläsningen men inte i svaret
        return bool(driver.set_room_temp(target_c))
    began = clock()
    for wait in WAITS_S:
        if clock() - began + wait > MAX_S:
            break
        sleep(wait)
        if driver.set_room_temp(target_c):
            return True
    return False
