"""Fasströmmarnas tecken när mätaren bara visar storleken (fas_tecken.py)."""
from fas_tecken import sign_currents
from fuse_guard import FuseThermalModel

NO_PHASE = [None, None, None]


def test_alla_faser_saljer():
    assert sign_currents([12.2, 12.2, 12.3], NO_PHASE, -8612) == [-12.2, -12.2, -12.3]


def test_en_fas_koper_over_sakringen_medan_huset_saljer():
    # 20 A köp på L1, 12 A export på L2 och L3: netto 920 W export. L1 måste synas för säkringsskyddet.
    cur = sign_currents([20.0, 12.0, 12.0], NO_PHASE, -920)
    assert cur == [20.0, -12.0, -12.0]
    m = FuseThermalModel()
    m.update(cur, ts=1000.0)
    assert m.check(16, ts=1000.0)[0] == "trip"


def test_kop_och_noll_andras_inte():
    assert sign_currents([10.0, 5.0, 3.0], NO_PHASE, 4000) == [10.0, 5.0, 3.0]
    assert sign_currents([1.0, 1.0, 1.0], NO_PHASE, 0) == [1.0, 1.0, 1.0]


def test_strom_och_effekt_som_inte_hor_ihop_lamnas():
    # Omslag: strömmen är från köpet nyss, effekten är redan stor export
    assert sign_currents([3.0, 3.0, 3.0], NO_PHASE, -9000) == [3.0, 3.0, 3.0]


def test_tveksamt_fall_raknar_storsta_fasen_som_kop():
    # -115 W: L1 köp + L2 export, eller tvärtom, passar lika bra
    assert sign_currents([5.0, 5.0, 0.5], NO_PHASE, -115)[0] == 5.0


def test_matare_med_eget_tecken_och_saknade_faser_andras_inte():
    assert sign_currents([-2.0, 5.0, 5.0], NO_PHASE, -1000) == [-2.0, 5.0, 5.0]
    assert sign_currents([4.0, None, None], NO_PHASE, -1000) == [4.0, None, None]


def test_effekt_per_fas_gar_fore_nettot():
    assert sign_currents([10.0, 5.0, 4.0], [2300, -1150, 0], 1150) == [10.0, -5.0, 4.0]
