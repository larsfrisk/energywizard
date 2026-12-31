"""Tecken på elmätarens fasströmmar: + köper, - säljer.

Tibber Pulse och många andra mätare visar bara strömmens storlek. När huset säljer ser fasströmmen då ut som köp, och
säkringsskyddet stryper bilen eller laddar ur batteriet åt fel håll. Idén kommer från originalet (1.2.450,
meter_frame.sign_currents). Där får alla faser nettots tecken när mätaren saknar effekt per fas. Här provas i stället
vilka tecken som bäst stämmer med nettoeffekten: en fas kan köpa över säkringen medan huset totalt säljer, och den får
aldrig döljas för säkringsskyddet.

Rena funktioner utan I/O, testas i tests/test_fas_tecken.py.
"""
from itertools import product

VOLT = 230.0
TIE_W = 300.0            # så här lika räknas två förslag som lika bra: då antas den största fasen köpa
MAX_ERROR_W = 700.0      # sämre än så här (eller MAX_ERROR_SHARE av skenbar effekt) = ström och effekt hör inte ihop
MAX_ERROR_SHARE = 0.25   # ... till exempel mitt i ett omslag, och strömmarna lämnas som mätaren visade dem


def sign_currents(currents, phase_powers, net_w):
    """Fasströmmar med tecken. currents = [L1, L2, L3] i A (None = saknas), phase_powers = effekt per fas i W eller None,
    net_w = husets netto (negativt = säljer). En mätare som själv visar minus ändras inte utan effekt per fas."""
    out = [c if c is None or p is None else (-abs(c) if p < 0 else abs(c)) for c, p in zip(currents, phase_powers)]
    if any(p is not None for p in phase_powers):
        return out
    if net_w is None or net_w >= 0 or any(c is None or c < 0 for c in currents):
        return out
    fits = []
    for signs in product((1, -1), repeat=len(currents)):
        cand = [s * c for s, c in zip(signs, currents)]
        fits.append((abs(sum(cand) * VOLT - net_w), cand))
    best = min(err for err, _ in fits)
    if best > max(MAX_ERROR_W, MAX_ERROR_SHARE * sum(currents) * VOLT):
        return out
    largest = max(range(len(currents)), key=lambda i: currents[i])
    close = [f for f in fits if f[0] <= best + TIE_W]
    # Bland likvärdiga: hellre köp på den största fasen, därefter bäst passning.
    return min(close, key=lambda f: (-f[1][largest], f[0]))[1]
