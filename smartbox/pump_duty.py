"""#644: NIBE via Home Assistant. Driftprioriteringen (14950) säger om den momentana
effekten (22130) just nu är värme eller varmvatten. Låg effekt är övrigt: cirkulation
och vila, inte produktion. Utan både läge och effekt delas inget upp.

Klassningen (classify, assign) bor i drivrutinerna (energywizard-drivers, drivers/pump_duty.py),
eftersom heatpump_ha_entities använder den. Här finns tiominutersregeln för instrumentpanelen."""
from drivers.pump_duty import ACTIVE_W, DUTIES, assign, classify   # noqa: F401  (återexporteras till webdashboard och testerna)


def slot_mode(aux2, aux1, heat_w, hot_water_w, other_w, n_duty, valve_hot, compressor, hgw=0):
    """Tiominutersrutan: tillsats vinner, sedan HGW (#587, hetgasvarmvatten medan huset värms).
    Annars det läge som dragit mest el, och utan driftprioritering samma ventil- och
    kompressorregel som förut. hgw är 0/None tills drivrutinen rapporterar registret."""
    if aux2:
        return "aux2"
    if aux1:
        return "aux1"
    if hgw:
        return "hgw"
    if n_duty:
        name, watts = max((("hotwater", hot_water_w or 0), ("heat", heat_w or 0), ("other", other_w or 0)),
                          key=lambda item: item[1])
        return name if watts > 0 else "idle"
    if valve_hot:
        return "hotwater"
    if compressor:
        return "heat"
    return "idle"


def trim_slots(slots, hours, step_s=600):
    """#752: fönstret "senaste 24 timmarna" ger 145 tiominutersrutor (första och sista är
    delrutor vid fönstrets kanter), så förklaringstexten kunde visa "Värme 24 h 10 min".
    Behåll bara de senaste hours*6 rutorna: remsan och tiderna ryms då inom fönstret."""
    keep = max(1, int(hours) * 3600 // int(step_s))
    return list(slots or [])[-keep:]
