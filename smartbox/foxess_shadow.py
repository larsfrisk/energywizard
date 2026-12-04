"""FoxESS H3 som skuggrecept (#395).

Registerbilden är översatt för hand från evcc-io/evcc
``templates/definition/meter/fox-ess-h3.yaml`` (MIT, evcc-io, 6b1f958).
Ingen kod är kopierad. Det här är en loggrad: inga register skrivs och inget
nät anropas. Vakten på 30 s startas inte.

Receptet kan bara uttrycka två lägen:
  självförbrukning: 44000 = 0 (fjärrstyrning av) och 41000 = 0 (Self Use).
  Receptet skriver också 41011, 41010 och 41008 från installationens egna
  gränser. De namnges inte här, och 41009 lämnas åt användaren.
  håll utan urladdning: 44000 = 0, 41000 = 0 och 41008 = 0, i 30 s
Laddning, urladdning, vila och en vald effekt ger ingen rad.
"""


def describe(intent, power_w, cfg):
    """En mening om läget, eller None när receptet inte täcker just det här."""
    if not isinstance(cfg, dict):
        return None
    if intent == "auto" and power_w is None:
        return "FoxESS skugga: självförbrukning, register 44000 = 0 och 41000 = 0. Skriver inte."
    if intent == "hold" and power_w is None:
        return ("FoxESS skugga: håller utan urladdning, register 44000 = 0, 41000 = 0 och 41008 = 0. "
                "Varar 30 s. Skriver inte.")
    return None


def observation(recipe, state, cfg):
    """Vad samarbetsläget skulle ha valt. Styrläge och andra recept ger ingen rad."""
    try:
        if recipe != "foxess_h3" or not isinstance(cfg, dict) or cfg.get("control") != "samarbete":
            return None
        if not isinstance(state, dict):
            return None
        import battery_control
        preview = dict(cfg)
        preview["control"] = "styr"
        preview["standby_for_hold"] = False
        decision = battery_control.decide(
            state, preview, frozenset({"auto", "hold", "idle", "charge", "discharge"}))
        return describe(decision.get("intent"), decision.get("power_w"), preview)
    except Exception:
        return None
