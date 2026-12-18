"""#1013: säkringen härleds ur uppmätt fasström som undre gräns, aldrig tyst 25 A."""
import entity_health as eh


def test_fuse_floor():
    assert eh.fuse_floor(14.2) == 16
    assert eh.fuse_floor(16.0) == 16
    assert eh.fuse_floor(21) == 25
    assert eh.fuse_floor(40) == 50
    assert eh.fuse_floor(None) is None and eh.fuse_floor(0) is None and eh.fuse_floor(500) is None


def test_sakringskortet_visar_undre_grans_men_blockerar_fortfarande():
    rows = eh.collect({}, {}, fuse_peak_a=18.4)
    sak = [r for r in rows if r["type"] == "sakring"][0]
    assert sak["status"] == "blocking"
    assert any("minst 20 A" in m and "18 A" in m for m in sak["messages"])
    vald = [r for r in eh.collect({}, {}, fuse_chosen=20, fuse_peak_a=18.4) if r["type"] == "sakring"][0]
    assert vald["status"] == "ok" and len(vald["messages"]) == 1
