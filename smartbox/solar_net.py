"""Nätnetto tillskrivet solen (#787): batteriexport är inte solöverskott.

Teckenkonventioner (samma som energy_balance.py):
  net_w     + = huset köper från nätet, - = huset säljer till nätet
  battery_w + = batteriet laddar,       - = batteriet laddar ur
  pv_w      solproduktion just nu (>= 0), None/0 = okänd

Problemet: när batteriet säljer el exporterar huset, och varje gren som läser
avg_net_w < 0 som "solöverskott" (billaddning Prio 3.5, spa Prio 4, varmvatten
4.5, husvärme Prio 5, legionella) startar laster på batteriets el som om den
vore gratis sol. Observerat 2026-12-09: "Kraftigt solöverskott (7290 W)" vid
-5,5 °C medan batteriet laddade ur 8,6 kW och solen gav en bråkdel.

solar_attributed_net() ger det netto solgrenarna ska se: bara export medan
batteriet laddar ur ändras, och då dras urladdningen bort ur exporten. Det som
återstår är den export solen faktiskt står för - eller positivt (huset hade
köpt el utan batteriet), vilket korrekt släcker alla solgrenar. Allt annat
(import, batteriladdning, stillastående batteri) är oförändrat, så
beteendet utan batteriexport är exakt som förut. Saknad nätmätare ger
None, aldrig 0 (#800), och export med okänd batterieffekt ger också
None: överskottet kan vara batteriets, och att anta sol vore #787 igen.
Batteri som inte finns i installationen skickas in som 0 av anroparen.

Känd solproduktion > 0 takar dessutom solandelen: solen kan aldrig stå för mer
export än den producerar (givare som mäter olika ögonblick kan annars ge ett
större "överskott" än solen ger). pv_w = 0/None betyder okänd och takar inte -
urladdningsavdraget ensamt räcker då (export 8,2 kW, urladdning 8,6 kW ger
+400 W, inget solöverskott).

Det verkliga nätnettot behövs fortfarande där exporten i sig är det som
regleras (PI-regleringen av solgränsen vid minuspris) och skickas därför
separat som grid_net_w. Säkringsregler som läser avg_net_w < -500 ("export =
utgående solel, nätsidans tak behövs inte") ser en mindre negativ siffra vid
batteriexport och tillämpar alltså säkringstaket - den säkra sidan.
"""


def _finite_w(value):
    """float(value) om det är ett ändligt tal, annars None."""
    if not isinstance(value, (int, float)) or value != value or value in (float("inf"), float("-inf")):
        return None
    return float(value)


def solar_attributed_net(net_w, battery_w, pv_w=None):
    """Nätnetto (W) där batteriexport inte räknas som solöverskott, eller None när
    nätet (eller, vid export, batteriet) är okänt. Se moduldocstringen."""
    net = _finite_w(net_w)
    if net is None:
        return None
    battery = _finite_w(battery_w)
    if net < 0 and battery is None:
        return None
    if net >= 0 or battery >= 0:
        return net
    # Export medan batteriet laddar ur: dra bort urladdningen ur exporten.
    attributed = net - battery  # battery < 0, så detta adderar urladdningen
    pv = _finite_w(pv_w)
    if attributed < 0 and pv is not None and pv > 0:
        attributed = max(attributed, -pv)
    return attributed
