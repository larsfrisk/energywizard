"""#491 punkt 1: flip-flop när värmepumpen startar - offline-mätning, ingen hårdvara.

Issuen (FTW/Core + Pixii) beskriver: planen säger ladda, snabbslingan (grid_target 0)
laddar ur vid värmepumpens 2-3 kW-pulser, vändningar inom 1-2 min. EnergyWizard har
ingen sådan snabbslinga: battery_control.decide() låter planen vinna över
självförbrukning, och should_apply() kräver minst 5 min mellan kommandobyten.
Undantaget är säkerhetsreglerna (SAFETY_RULES: stale/fuse/fuse_cap/peak/soc_limit/
reserve), som kringgår spärren åt BÅDA hållen - även ut ur säkerhetsläget.

Mätning (1-minutssteg som huvudloopen, last 2,7 kW + 2,8 kW värmepump 3 min på /
3 min av i 60 min, plan = ladda 1,8 kW, 20 kWh, SOC 75 % -> tak 90 %):

  * Utan säkerhetsregel: 1 kommando, 0 vändningar. Flip-flop reproduceras INTE.
  * Med effekttaket nått (peak_reached, main.py: förbrukat >= tillåtet denna timme):
    peak-regeln laddar ur med full effekt (5 kW). När pumpen stannar är lasten
    2,7 kW < 5 kW, nätet exporterar, peak-villkoret avg_net_w > 100 faller och
    planen (ladda) tar över direkt eftersom förra regeln var en säkerhetsregel.
    Nästa minut importerar huset igen (2,7 + 1,8 kW) och peak slår till på nytt.
    Resultat: 40 kommandon och 39 riktningsvändningar på timmen, minsta
    intervall 1 min, trots min_change_minutes=5; 0,6 kWh laddat mot 3,33 kWh
    urladdat (slitage vid cycle_cost 0,30 kr/kWh ≈ 1,00 kr; vändningarna
    prissatta till exempelvärdet 0,50 kr/st skulle vara 19,50 kr). Förutsättning:
    peak_reached hålls sann hela timmen (timbudgeten redan överskriden, så
    main.py:s villkor förblir uppfyllt) och urladdningseffekten överstiger
    lasten utan pump minus 100 W. Samma kringgång gäller fuse/fuse_cap.

Åtgärd (fix/battery-flipflop-491): peak-grinden och urladdningseffekten
räknas på husets netto utan batteri, dimensionerat med 200 W import kvar
(hysteres), i stället för avg_net_w > 100 med full effekt. Uppmätt i samma
uppsättning: 40 kommandon/39 vändningar -> 20 kommandon (effekten följer
pumpen)/0 vändningar, 0 kWh laddat under peak-timmen, 3,75 kWh urladdat
(toppen täcks hela timmen). Alternativ uppmätta och förkastade: enbart
utträdespärr (min_change även ut ur säkerhetsläge) gav 19 vändningar och
4,17 kWh urladdat (full effekt hålls kvar och exporterar), enbart
dimensionering med gammal grind gav 20 vändningar. reversal_cost_sek i
planeraren påverkar inte snabba säkerhetsvändningar alls (se nedan).
"""
from datetime import datetime, timedelta

import battery_control as bc
from battery_plan import optimize

CFG = {"control": "styr", "reserve_soc": 20.0, "priority_soc": 50.0,
       "max_soc": 90.0, "max_power_w": 5000.0}
ALL = frozenset({"auto", "hold", "idle", "charge", "discharge"})
CAPACITY_KWH = 20.0


def simulate_hour(peak_reached=False, allow_export=True):
    """60 enminutssteg decide()+should_apply() mot pulslast. Batteriet följer
    senast skrivna kommando exakt (ingen ramp); avg_net = last + batterieffekt,
    som main.py:s minutsnitt. Returnerar kommandon och mätvärden."""
    cfg = {**CFG, "allow_export": allow_export}
    t0 = datetime(2026, 11, 15, 12, 57)
    last = at = None
    bat_w = 0.0
    soc = 75.0
    commands = []
    charged_kwh = discharged_kwh = 0.0
    for minute in range(60):
        heat_pump_w = 2800.0 if (minute // 3) % 2 == 0 else 0.0
        load_w = 2700.0 + heat_pump_w
        state = {"soc": soc, "price": 1.0, "avg_net_w": load_w + bat_w,
                 "battery_w": bat_w, "meter_fresh": True, "fuse_state": "ok",
                 "peak_reached": peak_reached, "planned_action": "charge",
                 "planned_power_w": 1800.0, "prices_rest_of_day": [1.0] * 20}
        decision = bc.decide(state, cfg, ALL)
        now = t0 + timedelta(minutes=minute)
        if bc.should_apply(decision, last, at, now, 5.0):
            commands.append((minute, decision["intent"], decision["rule"],
                             decision["power_w"]))
            last, at = decision, now
            power = decision["power_w"] or 0.0
            bat_w = power if decision["intent"] == "charge" else \
                -power if decision["intent"] == "discharge" else 0.0
        charged_kwh += max(0.0, bat_w) / 1000.0 / 60.0
        discharged_kwh += max(0.0, -bat_w) / 1000.0 / 60.0
        soc += bat_w / 1000.0 / 60.0 / CAPACITY_KWH * 100.0
    directions = [1 if c[1] == "charge" else -1 for c in commands
                  if c[1] in ("charge", "discharge")]
    return {
        "commands": commands,
        "reversals": sum(1 for a, b in zip(directions, directions[1:]) if a != b),
        "min_gap_min": min((b[0] - a[0] for a, b in zip(commands, commands[1:])),
                           default=None),
        "charged_kwh": charged_kwh,
        "discharged_kwh": discharged_kwh,
        "soc_end": soc,
    }


def test_plan_charge_survives_heat_pump_pulses_without_safety_rule():
    """Issuens literalfall i EnergyWizard: planen laddar, pulserna ändrar bara
    nätimporten. Ingen snabbslinga laddar ur mot planen."""
    r = simulate_hour(peak_reached=False)
    assert r["commands"] == [(0, "charge", "plan", 1800.0)]
    assert r["reversals"] == 0
    assert abs(r["charged_kwh"] - 1.8) < 1e-9 and r["discharged_kwh"] == 0.0


def test_peak_rule_no_longer_flip_flops_against_plan_charge():
    """Regression #491: effekttaket nått + pulslast gav förut 40 kommandon och
    39 riktningsvändningar/timme (peak laddade ur med full effekt, släckte sin
    egen avg_net_w > 100-grind när pumpen stannade, planen laddade direkt via
    säkerhetsutträdet och tände peak igen). Nu dimensioneras urladdningen mot
    husets netto utan batteri med 200 W import kvar, och grinden räknas på
    samma husnetto, så regeln inte släcker sig själv: 0 vändningar, effekten
    följer pumpen var tredje minut, ingen planladdning under peak-timmen.
    Urladdningen blir större än förut (3,75 mot 3,33 kWh) eftersom toppen
    faktiskt täcks hela timmen i stället för att laddas tillbaka emellan."""
    for allow_export in (True, False):
        r = simulate_hour(peak_reached=True, allow_export=allow_export)
        assert r["reversals"] == 0
        assert r["charged_kwh"] == 0.0
        assert {c[1:3] for c in r["commands"]} == {("discharge", "peak")}
        assert [c[3] for c in r["commands"]] == [5000.0, 2500.0] * 10
        assert r["min_gap_min"] == 3
        assert abs(r["discharged_kwh"] - 3.75) < 1e-9


def _peak_state(**kw):
    return {"soc": 75.0, "price": 1.0, "avg_net_w": 800.0, "battery_w": 0.0,
            "meter_fresh": True, "fuse_state": "ok", "peak_reached": True,
            "planned_action": "charge", "planned_power_w": 1800.0,
            "prices_rest_of_day": [1.0] * 20, **kw}


def test_peak_discharge_sized_to_house_net_not_full_power():
    # Hus 3,0 kW, batteriet laddar redan 1,8 kW (avg_net 4,8): urladdning
    # 3,0 - 0,2 = 2,8 kW, inte full effekt som exporterar och släcker grinden.
    d = bc.decide(_peak_state(avg_net_w=4800.0, battery_w=1800.0), CFG, ALL)
    assert (d["intent"], d["rule"], d["power_w"]) == ("discharge", "peak", 2800.0)
    # Batteriet laddar ur 2,5 kW och nätet visar bara 200 W import, men huset
    # köper 2,7 kW utan batteri: peak håller i i stället för att släppa fram
    # planladdningen (det var flip-floppens utträde).
    d = bc.decide(_peak_state(avg_net_w=200.0, battery_w=-2500.0), CFG, ALL)
    assert (d["intent"], d["rule"], d["power_w"]) == ("discharge", "peak", 2500.0)


def test_peak_small_import_holds_and_solar_surplus_falls_through():
    # Husnetto 400 W: för litet för en urladdning över golvet - håll (pausa
    # laddning) i stället för hold/urladdnings-pendling varje minut.
    d = bc.decide(_peak_state(avg_net_w=400.0), CFG, ALL)
    assert (d["intent"], d["rule"]) == ("hold", "peak")
    # Solöverskott: huset exporterar utan batteri, planladdning från
    # överskottet ska inte blockeras av peak-timmen.
    d = bc.decide(_peak_state(avg_net_w=-3000.0, battery_w=1800.0), CFG, ALL)
    assert (d["intent"], d["rule"]) == ("charge", "plan")
    # Okänd batterieffekt: husnettot går inte att räkna ut, gammalt beteende.
    d = bc.decide(_peak_state(avg_net_w=800.0, battery_w=None), CFG, ALL)
    assert (d["intent"], d["rule"], d["power_w"]) == ("discharge", "peak", 5000.0)
    d = bc.decide(_peak_state(avg_net_w=-200.0, battery_w=None), CFG, ALL)
    assert d["rule"] != "peak"


def test_peak_power_jitter_deadband_but_entry_and_exit_still_direct():
    from datetime import datetime, timedelta
    t = datetime(2026, 11, 15, 13, 0)
    peak = {"intent": "discharge", "power_w": 2500.0, "rule": "peak"}
    # Lastföljande effekt: små justeringar skrivs inte (flash), stora gör det.
    assert not bc.should_apply({**peak, "power_w": 2600.0}, peak, t, t + timedelta(minutes=1))
    assert bc.should_apply({**peak, "power_w": 5000.0}, peak, t, t + timedelta(minutes=1))
    # Inträde i peak och utträde när timbudgeten räcker igen: direkt som förut.
    plan = {"intent": "charge", "power_w": 1800.0, "rule": "plan"}
    assert bc.should_apply(peak, plan, t, t + timedelta(seconds=10))
    assert bc.should_apply(plan, peak, t, t + timedelta(seconds=10))


def _planner(reversal_cost_sek, alternating_quarters):
    slots = []
    t0 = datetime(2026, 11, 15, 12, 0)
    for i in range(32):  # 8 timmar kvartar
        cheap = i % 2 == 0 if alternating_quarters else (i // 8) % 2 == 0
        slots.append({"t": t0 + timedelta(minutes=15 * i),
                      "buy": 0.5 if cheap else 2.0, "sell": 0.4 if cheap else 1.8,
                      # Pulserna syns i prognosen som medellast per kvart/timme,
                      # inte som minutpulser; extremfallet alternerar även lasten.
                      "load_kw": (2.7 if cheap else 5.5) if alternating_quarters else 4.1,
                      "solar_kw": 0.0, "ev_kw": 0.0})
    result = optimize(slots, 10.0, CAPACITY_KWH, 4.0, 18.0, 3.0, 3.0,
                      eff=0.9, cycle_cost=0.30,
                      reversal_cost_sek=reversal_cost_sek)
    return result, sum(row["direction_reversal"] for row in result["rows"])


def test_planner_reversal_cost_tradeoff_measured_not_changed():
    """Planeraren ensam: realistiska prisblock ger få vändningar även med
    reversal_cost_sek=0 (switch_cost 0,10 kr/lägesbyte dämpar redan).
    Extrem alternering kvart för kvart ger många vändningar; 0,50 kr/vändning
    tar bort nästan alla men höjer energi+slitagekostnaden märkbart i det
    syntetiska fallet. Vilken default som är rätt är Emils beslut - testet
    låser bara mätningen, inte ett nytt värde."""
    _, rev_block_0 = _planner(0.0, alternating_quarters=False)
    _, rev_block_050 = _planner(0.50, alternating_quarters=False)
    assert rev_block_0 <= 3 and rev_block_050 <= rev_block_0

    free, rev_alt_0 = _planner(0.0, alternating_quarters=True)
    priced, rev_alt_050 = _planner(0.50, alternating_quarters=True)
    assert rev_alt_0 >= 15
    assert rev_alt_050 <= 2
    assert priced["cost"] > free["cost"] + 1.0
