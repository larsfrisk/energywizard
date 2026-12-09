"""#787: export ur batteriet räknas som solöverskott.

2026-12-09, -5,5 °C: batteriet laddade ur 8,6 kW, huset exporterade 8,2 kW,
solen gav en bråkdel - ändå "Kraftigt solöverskott (7290 W)" och värmepumpen
tvingades lagra "gratis värme". main.py skickade råa nätnettot som avg_net_w
till gpm, och varje solgren läser avg_net_w < 0 som solöverskott.

solar_attributed_net(net_w, battery_w, pv_w): net + = köper/- = säljer,
battery + = laddar/- = laddar ur. Bara export medan batteriet laddar ur
ändras; urladdningen dras bort och solandelen takas av känd solproduktion.
"""
from datetime import datetime

from solar_net import solar_attributed_net as san


def test_batteriexport_utan_sol_ar_inget_soloverskott():
    # Rapportörens fall: export 8,2 kW, urladdning 8,6 kW, solen en bråkdel.
    # Utan batteriet hade huset köpt 400 W - inget solöverskott alls.
    assert san(-8200, -8600, 300) == 400
    assert san(-8200, -8600, 0) == 400       # pv 0 = okänd, avdraget räcker
    assert san(-8200, -8600, None) == 400
    # Batteriet står för exakt hela exporten:
    assert san(-5000, -5000, 0) == 0


def test_ren_solexport_oforandrad():
    assert san(-5000, 0, 7000) == -5000      # batteriet stilla
    assert san(-5000, None, 7000) is None    # okänd batterieffekt vid export: okänt överskott (#800)


def test_import_oforandrad():
    assert san(2000, -8600, 300) == 2000     # urladdning men huset köper ändå
    assert san(0, -8600, 300) == 0


def test_batteriladdning_oforandrad():
    # Laddar batteriet är hela exporten sol (batteriet tar emot, ger inte).
    assert san(-3000, 2000, 6000) == -3000


def test_sol_och_batteri_blandat():
    # Export 5 kW varav batteriet 3 kW: solens överskott är 2 kW.
    assert san(-5000, -3000, 6000) == -2000
    # Solandelen kan aldrig överstiga solproduktionen (givare i otakt):
    assert san(-5000, -3000, 1500) == -1500


def test_okand_pv_takar_inte():
    assert san(-5000, -3000, None) == -2000
    assert san(-5000, -3000, 0) == -2000


def test_skräpvarden():
    assert san(None, -3000, 1000) is None        # saknad nätmätare är inte 0 W (#800)
    assert san(float("nan"), -3000, 1000) is None
    assert san(-5000, float("nan"), 1000) is None   # okänt batteri vid export: okänt överskott
    assert san(-5000, -3000, float("nan")) == -2000  # okänd pv: inget tak


def _gpm_state(**kw):
    state = {"now": datetime(2026, 12, 9, 12, 0), "car_ids": [],
             "current_price": -1.0, "current_solar_limit_pct": 100}
    state.update(kw)
    return state


def test_gpm_pi_reglerar_pa_verkligt_nat_inte_solnetto(monkeypatch):
    """Minuspris: PI:n stryper solgränsen mot verklig export (grid_net_w),
    även när avg_net_w är soltillskrivet och positivt (batteriexport)."""
    import gpm
    monkeypatch.setattr(gpm.learning, "get_optimal_pi_params", lambda: (0.005, 0.0005))
    from gpm import GlobalPriorityManager
    actions = GlobalPriorityManager().evaluate(
        _gpm_state(avg_net_w=400, grid_net_w=-8200))
    pi = [line for line in actions["log"] if "SOL-PI" in line]
    assert pi and "Netto: -8200W" in pi[0]
    assert actions["solar_limit_pct"] < 100


def test_gpm_pi_utan_grid_net_w_som_forut(monkeypatch):
    """Gamla state (golden) saknar grid_net_w: PI:n faller tillbaka på avg_net_w."""
    import gpm
    monkeypatch.setattr(gpm.learning, "get_optimal_pi_params", lambda: (0.005, 0.0005))
    from gpm import GlobalPriorityManager
    actions = GlobalPriorityManager().evaluate(_gpm_state(avg_net_w=-8200))
    pi = [line for line in actions["log"] if "SOL-PI" in line]
    assert pi and "Netto: -8200W" in pi[0]
