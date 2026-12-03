"""#644: NIBE via Home Assistant. Driftprioriteringen (14950) säger om den momentana
effekten (22130) just nu är värme eller varmvatten. Låg effekt är övrigt: cirkulation
och vila, inte produktion. Utan både läge och effekt delas inget upp."""
import re

ACTIVE_W = 100.0
DUTIES = ("heat", "hot_water", "other")

_DHW = re.compile(r"varmvatten|varvatten|hot\s*water|dhw|tappvarmvatten", re.I)
_HEAT = re.compile(r"v[äa]rme|heat(?:ing)?", re.I)
_OTHER = re.compile(r"pool|kyl(?:a|ning)|cool(?:ing)?|[öo]vrig|other", re.I)
_IDLE = re.compile(r"^(av|off|fr[åa]n|idle|ingen|none|stopp(?:ad)?|stop|vil[ao]r?|standby|0)$", re.I)


def classify(raw):
    """Värme, varmvatten, övrigt, eller None när texten inte säger vilket."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in ("unknown", "unavailable"):
        return None
    if _IDLE.match(text):
        return None
    dhw, heat = _DHW.search(text), _HEAT.search(text)
    if dhw and heat:
        return None
    if dhw:
        return "hot_water"
    if heat:
        return "heat"
    if _OTHER.search(text):
        return "other"
    return None


def assign(duty, watts):
    """Vilken del effekten hör till. None när läget saknas eller effekten är noll."""
    if duty not in DUTIES or isinstance(watts, bool) or not isinstance(watts, (int, float)):
        return None
    if watts != watts or watts <= 0 or watts >= 30000:
        return None
    if watts < ACTIVE_W:
        return "other"
    return duty


def slot_mode(aux2, aux1, heat_w, hot_water_w, other_w, n_duty, valve_hot, compressor):
    """Tiominutersrutan: tillsats vinner. Annars det läge som dragit mest el, och utan
    driftprioritering samma ventil- och kompressorregel som förut."""
    if aux2:
        return "aux2"
    if aux1:
        return "aux1"
    if n_duty:
        name, watts = max((("hotwater", hot_water_w or 0), ("heat", heat_w or 0), ("other", other_w or 0)),
                          key=lambda item: item[1])
        return name if watts > 0 else "idle"
    if valve_hot:
        return "hotwater"
    if compressor:
        return "heat"
    return "idle"
