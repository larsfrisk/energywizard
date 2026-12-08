

def test_okant_kompressorlage_star_inte_som_vilar():
    """#184: NIBE via myUplink utan kompressorgivare visades som 'Vilar' medan huset drog 5 kW."""
    import live_flow
    d = live_flow.nodes({"compressor_power_kw": 0.0, "indoor_temp": 17.7, "net_power": 4800})
    vp = next(n for n in d["nodes"] if n["key"] == "varmepump")
    assert vp["detail"] == "inne 17.7 °C" and not vp["active"]
    d = live_flow.nodes({"compressor_running": 0, "compressor_power_kw": 0.0, "indoor_temp": 17.7})
    assert next(n for n in d["nodes"] if n["key"] == "varmepump")["detail"] == "Vilar · inne 17.7 °C"


def test_varmepumpen_visar_uppmatt_el_inte_kompressorns_varmeeffekt():
    """2026-11-20: compressor_power_kw var 11,5 kW (värme) medan pumpen drog 2,7 kW el. Den uppmätta elen ska gå före."""
    import live_flow
    row = {"compressor_running": 1, "compressor_power_kw": 11.5, "indoor_temp": 21.0}
    heat = lambda **kw: next(n for n in live_flow.nodes(row, **kw)["nodes"] if n["key"] == "varmepump")
    assert heat()["w"] == 11500                                           # utan mätvärde som förut
    assert heat(pump_w=2718)["w"] == 2718 and heat(pump_w=2718)["active"] is True
    assert heat(pump_w=0)["w"] == 0                                       # pumpen står: 0 W, inte värmeeffekten
    assert heat(pump_w=float("nan"))["w"] == 11500                        # ogiltigt mätvärde ignoreras


def test_varmvatten_visar_watt():
    """Emil 2026-12-04: varje ruta visar hur många watt den drar. Står tanken still är det 0 W (förut inget värde)."""
    import live_flow
    vv = lambda row, **kw: next(n for n in live_flow.nodes(row, **kw)["nodes"] if n["key"] == "varmvatten")
    base = {"compressor_running": 1, "compressor_power_kw": 9.0, "water_temp": 52}
    assert vv({**base, "hotwater_valve": 1}, pump_w=2400)["w"] == 2400
    assert vv({**base, "hotwater_valve": 0}, pump_w=2400)["w"] == 0
    assert vv({**base, "water_mode": 0}, pump_w=2400)["w"] == 0
    assert vv({**base, "compressor_running": 0, "water_mode": live_flow.WATER_ON}, pump_w=0)["w"] == 0


def test_observed_hot_water_routes_pump_power_only_to_water():
    import live_flow

    sample = {"compressor_running": 1, "compressor_power_kw": 8.0,
              "compressor_power_w": 1400, "hotwater_valve": 1}
    for pump_w, expected_w in [(1600, 1600), (None, 1400)]:
        nodes = {node["key"]: node for node in live_flow.nodes(sample, pump_w=pump_w)["nodes"]}
        assert nodes["varmepump"]["active"] is False
        assert nodes["varmepump"]["w"] == 0
        assert nodes["varmvatten"]["active"] is True
        assert nodes["varmvatten"]["w"] == expected_w


def test_water_request_is_only_a_fallback_when_valve_is_unknown():
    import live_flow

    sample = {"compressor_running": 1, "water_temp": 48, "water_mode": live_flow.WATER_ON}
    def active(**values):
        return next(node["active"] for node in live_flow.nodes(sample | values)["nodes"]
                    if node["key"] == "varmvatten")

    assert active()
    assert not active(hotwater_valve=0)
    assert not active(hotwater_valve=1, compressor_running=0)


def test_hot_water_thermal_output_is_not_displayed_as_electricity():
    import live_flow

    sample = {"compressor_running": 1, "compressor_power_kw": 8.0, "hotwater_valve": 1}
    water = next(node for node in live_flow.nodes(sample)["nodes"] if node["key"] == "varmvatten")
    assert water["active"] is True
    assert water["w"] is None


def test_pumpen_visas_aldrig_dra_mer_an_huset_751():
    """#751: utan sol/batteri visade översikten stundtals pumpen dra mer än elnätet levererade.
    Nätet är ett minutsnitt, pumpens effekt momentan/uppskattad - pumpen kläms till husets total."""
    import live_flow
    row = {"compressor_running": 1, "compressor_power_kw": 9.0, "indoor_temp": 21.5,
           "net_power": 1800, "house_consumption_w": 1800, "pv_power_w": 0}
    vp = next(n for n in live_flow.nodes(row, pump_w=2700)["nodes"] if n["key"] == "varmepump")
    assert vp["w"] == 1800 and "uppskattad" in vp["detail"]
    # Varmvattenrutan får samma tak
    vv = next(n for n in live_flow.nodes({**row, "hotwater_valve": 1, "water_temp": 52},
                                         pump_w=2700)["nodes"] if n["key"] == "varmvatten")
    assert vv["w"] == 1800
    # Under taket visas mätvärdet som förut, utan uppskattad-märkning
    vp = next(n for n in live_flow.nodes(row, pump_w=1200)["nodes"] if n["key"] == "varmepump")
    assert vp["w"] == 1200 and "uppskattad" not in vp["detail"]
    # Sol/batteri: taket är husets total, inte nätimporten
    row2 = {**row, "net_power": 500, "house_consumption_w": 3000, "pv_power_w": 2500}
    vp = next(n for n in live_flow.nodes(row2, pump_w=2700)["nodes"] if n["key"] == "varmepump")
    assert vp["w"] == 2700
    # Okänd/0 husförbrukning (mätare saknas) klämmer inte bort pumpen
    row3 = {"compressor_running": 1, "compressor_power_kw": 2.7, "indoor_temp": 21.5}
    vp = next(n for n in live_flow.nodes(row3, pump_w=2700)["nodes"] if n["key"] == "varmepump")
    assert vp["w"] == 2700
