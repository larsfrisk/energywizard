"""Auto-upptäckt FTW-drivrutiner: sök nätverk, testa läsande, föreslå.

Ingen riktig nätverkstrafik: scanner/tester injiceras. Katalogtestet läser
de riktiga 98 .lua-filerna så metadata-parsningen håller mot verkligheten.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import ftw_discovery as fd  # noqa: E402
import home_search  # noqa: E402


def _meta(driver, **kw):
    base = {"driver": driver, "name": driver, "manufacturer": "",
            "protocol": "modbus", "capabilities": ["pv", "battery", "meter"],
            "port": 502, "unit_id": 1, "setup_hint": "",
            "verification": "experimental", "description": "",
            "not_testable": None}
    base.update(kw)
    return base


def test_katalogen_laser_alla_buntade_drivrutiner():
    cat = fd.catalog()
    assert len(cat) == 98
    by = {m["driver"]: m for m in cat}
    assert by["sungrow"]["manufacturer"] == "Sungrow"
    assert by["sungrow"]["port"] == 502
    assert by["sungrow"]["verification"] == "production"
    assert "WiNet-S" in by["sungrow"]["setup_hint"]
    assert by["sigenergy"]["unit_id"] == 247
    testable = [m for m in cat if not m["not_testable"]]
    assert len(testable) >= 70
    # Moln/MQTT/serieport namnges ärligt, provas inte på nätverket.
    assert "konto" in by["zaptec_cloud"]["not_testable"]
    assert "MQTT" in by["ferroamp"]["not_testable"]
    assert by["p1_meter"]["not_testable"]


def test_nollor_pa_fel_enhet_ar_ingen_traff():
    meta = _meta("deye")
    scored = fd.score_emits(
        {"pv": {"w": 0}, "battery": {"soc": 0, "w": 0}, "meter": {"w": 0}},
        meta)
    assert scored["score"] == 0
    assert not scored["strong"]


def test_rimliga_varden_ar_stark_traff():
    meta = _meta("sungrow", manufacturer="Sungrow")
    scored = fd.score_emits(
        {"pv": {"w": -3200}, "battery": {"soc": 62, "w": 800},
         "meter": {"w": 450}}, meta, {"make": "Sungrow", "model": "SH10RT"})
    assert scored["strong"]
    assert scored["values"]["pv_w"] == 3200
    assert scored["values"]["battery_soc_pct"] == 62
    assert set(scored["found"]) == {"pv", "battery", "meter"}


def test_identitet_utan_varden_ar_ingen_traff():
    """Sungrow-drivrutinen sätter make även mot en död värd (provat mot
    stängd port): identitet utan värden får aldrig bli ett förslag."""
    meta = _meta("sungrow", manufacturer="Sungrow")
    scored = fd.score_emits({"pv": {"w": 0}, "meter": {"w": 0}}, meta,
                            {"make": "Sungrow", "model": "SH10RT"})
    assert scored["score"] == 0 and not scored["found"]


def test_orimliga_varden_avvisas():
    meta = _meta("deye")
    scored = fd.score_emits(
        {"pv": {"w": 9_999_999}, "battery": {"soc": 250, "w": 0}}, meta)
    assert scored["score"] == 0


def test_bara_privat_nat_skannas():
    assert fd.private_subnet("192.168.1.10") is not None
    assert fd.private_subnet("8.8.8.8") is None
    assert fd.private_subnet("127.0.0.1") is None
    assert fd.private_subnet(None) is None
    result = fd.discover("8.8.8.8", metas=[_meta("sungrow")],
                         scanner=lambda *a: (_ for _ in ()).throw(
                             AssertionError("får inte skanna publikt")))
    assert not result["ok"] and result["proposals"] == []


def test_stark_traff_stoppar_provningen_av_varden():
    metas = [_meta("sungrow"), _meta("deye"), _meta("huawei")]
    tried = []

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {"pv": {"w": -1000},
                          "battery": {"soc": 50, "w": 0}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], metas, [],
                           time.monotonic() + 30, tester=tester)
    assert result["best"]["driver"] == "sungrow"  # populärast först
    assert tried == ["sungrow"]                   # hamrar inte vidare


def test_markesledtrad_provas_forst():
    metas = [_meta("sungrow", manufacturer="Sungrow"),
             _meta("huawei", manufacturer="Huawei")]
    ordered = fd.order_drivers(metas, ["Huawei SUN2000 i garaget"])
    assert ordered[0]["driver"] == "huawei"


def test_discover_foreslar_med_config_och_styrning_av():
    metas = [_meta("sungrow", manufacturer="Sungrow",
                   verification="production",
                   setup_hint="Turn on Modbus TCP port 502")]
    result = fd.discover(
        "192.168.1.10", metas=metas,
        scanner=lambda subnet, ports: {"192.168.1.50": [502]},
        tester=lambda meta, host: {
            "emits": {"pv": {"w": -2500}, "battery": {"soc": 71, "w": -300},
                      "meter": {"w": 900}}, "info": {}})
    assert result["ok"] and len(result["proposals"]) == 1
    p = result["proposals"][0]
    assert p["driver"] == "sungrow" and p["host"] == "192.168.1.50"
    assert p["values"]["battery_soc_pct"] == 71
    assert p["config"]["control"] == "samarbete"
    assert p["config"]["ftw"] == {"driver": "sungrow",
                                  "host": "192.168.1.50", "port": 502,
                                  "unit_id": 1}
    assert "Styrning är av" in p["why"]
    assert p["setup_hint"]


def test_discover_utan_traff_sager_vad_som_ska_slas_pa():
    result = fd.discover(
        "192.168.1.10", metas=[_meta("sungrow")],
        scanner=lambda subnet, ports: {"192.168.1.50": [502]},
        tester=lambda meta, host: {"emits": {}, "info": {}})
    assert result["ok"] and result["proposals"] == []
    assert "Modbus TCP" in result["why"]


def test_forslaget_blir_enhetskort_i_sok_i_mitt_hem():
    proposal = fd.proposal({**_meta("sungrow", manufacturer="Sungrow"),
                            "host": "192.168.1.50", "score": 90,
                            "strong": True,
                            "values": {"pv_w": 2500, "battery_soc_pct": 71},
                            "found": ["pv", "battery"]})
    result = home_search.search_home(
        ha_devices=[], ftw_result={"ok": True, "why": "provat",
                                   "proposals": [proposal]})
    assert result["sources"]["ftw"]["ok"]
    device = result["devices"][0]
    path = device["paths"][0]
    assert path["source"] == "ftw"
    assert path["can_read"] and not path["can_control"]
    assert path["ftw"]["driver"] == "sungrow"
    assert path["ftw"]["host"] == "192.168.1.50"
    assert device["recommendation"]["owner"] == "ftw"
    assert device["recommendation"]["shadow_first"]


def test_ftw_vagen_ar_aldrig_en_andra_skrivare():
    """HA-väg + FTW-väg på samma enhet: exakt en ägare, FTW kan inte styra."""
    proposal = fd.proposal({**_meta("sungrow", manufacturer="Sungrow"),
                            "host": "192.168.1.50", "score": 90,
                            "strong": True, "values": {"pv_w": 2500},
                            "found": ["pv"]})
    ha = [{"kind": "solar", "name": "Sungrow", "maker": "Sungrow",
           "ip": "192.168.1.50",
           "paths": [{"source": "ha", "can_read": True,
                      "can_control": False, "local": True,
                      "live_value": 2500, "unit": "W"}]}]
    result = home_search.search_home(
        ha_devices=ha, ftw_result={"ok": True, "why": "",
                                   "proposals": [proposal]})
    assert len(result["devices"]) == 1
    device = result["devices"][0]
    assert {p["source"] for p in device["paths"]} == {"ha", "ftw"}
    assert all(not p["can_control"] for p in device["paths"])


# ------------------------------------------------ SunSpec common-block-cache
# FTW #2515: varje SunSpec-drivrutin läste samma common block på 40000.
# Nu läses det en gång per värd/port/unit; känd tillverkare styr vilka
# SunSpec-drivrutiner som provas alls.

def _sunspec_metas():
    return [_meta("fronius", manufacturer="Fronius"),
            _meta("pixii", manufacturer="Pixii"),
            _meta("solaredge", manufacturer="SolarEdge"),
            _meta("solaredge_pv", manufacturer="SolarEdge"),
            _meta("sungrow", manufacturer="Sungrow")]


def test_sunspec_blocket_lases_en_gang_och_fel_marke_provas_inte():
    reads, tried = [], []

    def reader(host, port, unit, timeout):
        reads.append((host, port, unit))
        return "SolarEdge Technologies"

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {"pv": {"w": -2000}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], _sunspec_metas(), [],
                           time.monotonic() + 30, tester=tester,
                           sunspec_reader=reader)
    assert reads == [("192.168.1.50", 502, 1)]      # en läsning, inte fyra
    assert tried[0] == "solaredge"                   # matchande märke först
    assert "fronius" not in tried and "pixii" not in tried
    assert result["sunspec_makers"] == {"502/1": "SolarEdge Technologies"}


def test_sunspec_okand_tillverkare_faller_tillbaka_pa_vanlig_ordning():
    tried = []

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], _sunspec_metas(), [],
                           time.monotonic() + 30, tester=tester,
                           sunspec_reader=lambda *a: None)
    # Inget hoppas över på okänt svar: alla kandidater provas som förut.
    assert set(tried) == {"fronius", "pixii", "solaredge",
                          "solaredge_pv", "sungrow"}
    assert result["sunspec_makers"] == {}


def test_sunspec_ensam_kandidat_laser_inte_blocket():
    reads = []
    metas = [_meta("fronius", manufacturer="Fronius"),
             _meta("sungrow", manufacturer="Sungrow")]
    fd.probe_host("192.168.1.50", [502], metas, [],
                  time.monotonic() + 30,
                  tester=lambda meta, host: {"emits": {}, "info": {}},
                  sunspec_reader=lambda *a: reads.append(a) or "Fronius")
    assert reads == []   # ingen vinst att läsa blocket för en kandidat


def test_parse_common_block_kraver_suns_markoren():
    import sunspec
    maker = "Pixii AS".encode().ljust(32, b"\x00")
    regs = [0x5375, 0x6E53, 1, 65] + [
        int.from_bytes(maker[i:i + 2], "big") for i in range(0, 32, 2)]
    assert sunspec.parse_common_block(regs) == "Pixii AS"
    assert sunspec.parse_common_block([0, 0] + regs[2:]) is None
    assert sunspec.parse_common_block(regs[:10]) is None
    assert sunspec.parse_common_block(None) is None
