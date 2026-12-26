"""Rumsbörvärdet till värmepumpen, med ny kontroll innan det räknas som misslyckat (lokal utgåva).

En NIBE med lokalt REST kan visa det gamla värdet direkt efter skrivningen. Drivrutinen läser tillbaka en enda gång och
svarar då False, fast pumpen tagit värdet: loggen sa att pumpen inte svarar vid nästan varje nytt börvärde (Lars 2026-12-26).
Drivrutinen (smartbox/drivers, låst till originalets utgåva) skickar aldrig om ett obekräftat värde: ett nytt anrop läser
först pumpen, och skriver bara om det förra värdet har landat. Därför är det ofarligt att fråga igen.
"""
import time

from drivers.heatpump_nibe_local import NibeLocalHeatPumpDriver

WAITS_S = (1.0, 1.0, 2.0)
MAX_S = 6.0      # huvudslingan väntar på svaret: efter så här lång tid görs inget nytt försök


def set_room_temp(driver, target_c, *, sleep=time.sleep, clock=time.monotonic):
    """True när pumpen har börvärdet, som drivrutinens set_room_temp."""
    if driver.set_room_temp(target_c):
        return True
    if not isinstance(driver, NibeLocalHeatPumpDriver):
        return False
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
