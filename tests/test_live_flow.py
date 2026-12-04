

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


def test_varmvatten_syns_nar_pumpen_rapporterar_det():
    """2026-12-04: NIBE laddade varmvatten men översikten visade husvärme (EW såg bara kompressorn)."""
    import live_flow
    row = {"compressor_running": 1, "compressor_power_kw": 1.4, "indoor_temp": 21.3, "water_temp": 47.5}
    node = lambda r, k: next(n for n in live_flow.nodes(r)["nodes"] if n["key"] == k)
    hw = dict(row, hotwater_valve=1)
    assert node(hw, "varmepump")["detail"].startswith("varmvatten") and node(hw, "varmvatten")["active"] is True
    assert node(hw, "varmepump")["active"] is False                                  # ingen husvärme-indikering under varmvatten
    assert node(hw, "varmvatten")["w"] == 1400                                       # elen visas på Varmvatten-rutan
    assert "· värms" in node(hw, "varmvatten")["detail"]
    heat = dict(row, hotwater_valve=0)
    assert "varmvatten" not in node(heat, "varmepump")["detail"] and node(heat, "varmvatten")["active"] is False
    assert node(heat, "varmepump")["active"] is True and node(heat, "varmepump")["detail"].startswith("Går")
    assert "varmvatten" not in node(row, "varmepump")["detail"]                      # utan givare som förut
    # uppmätt läge går före EW:s begäran: begärd varmvattenproduktion men pumpen värmer huset
    assert node(dict(heat, water_mode=2), "varmvatten")["active"] is False
    assert node(dict(row, water_mode=2), "varmvatten")["active"] is True              # utan givare gäller begäran som förut
    # kompressorn står: ventilläget ensamt är inte "går"
    stopped = {"compressor_running": 0, "compressor_power_kw": 0.0, "hotwater_valve": 1, "water_temp": 47.0}
    assert "varmvatten" not in node(stopped, "varmepump")["detail"] and node(stopped, "varmvatten")["active"] is False
