"""Nätet sett som solöverskott: export som kommer ur husbatteriet är inte sol.

gpm.py tolkar ett negativt avg_net_w (export) som solöverskott och startar då värmepumpens värmelagring, varmvatten,
spabad och solladdning av bilen. När batteriet säljer el (planen eller peak-regeln) exporterar huset utan att solen
gör det, och lasterna startar på batteriets el (2026-12-09: "Kraftigt solöverskott (7290 W)" med −5,5 °C ute och
batteriet som laddade ur 8,6 kW).
"""


def solar_attributed_net(net_w, battery_w, pv_w):
    """Nätets effekt (köp +, export −) räknad bara på exporten som solen står för.

    net_w: elmätarens effekt. battery_w: batteriets effekt, + laddar och − laddar ur. pv_w: solproduktionen.
    Bara export medan batteriet laddar ur ändras: urladdningen dras bort, och solens andel är aldrig större än vad
    solcellerna producerar (om produktionen är känd och över 0). Allt annat lämnas orört."""
    try:
        net = float(net_w)
    except (TypeError, ValueError):
        return net_w
    discharge = max(0.0, -float(battery_w or 0.0))
    if net >= 0 or discharge <= 0:
        return net_w
    from_sun = -net - discharge
    if pv_w and float(pv_w) > 0:
        from_sun = min(from_sun, float(pv_w))
    return -max(0.0, from_sun)
