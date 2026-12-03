"""Gör sensor.smartbox_maltemperatur till statistik (state_class measurement). Användning i behållaren:
   python3 maltemp_statistics.py /smartbox/main.py   (idempotent, .maltemp.orig-backup). Starta om tillägget efteråt."""
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
old = '"Smartbox Måltemperatur", "unit_of_measurement": "°C", "device_class": "temperature"}'
new = old[:-1] + ', "state_class": "measurement"}'
if new in s:
    print("redan patchad")
elif s.count(old) == 1:
    open(p + ".maltemp.orig", "w", encoding="utf-8").write(s)
    open(p, "w", encoding="utf-8").write(s.replace(old, new))
    print("ok - starta om tillägget")
else:
    sys.exit(f"ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
