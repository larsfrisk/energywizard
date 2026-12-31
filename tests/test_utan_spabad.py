"""Texterna nämner bara spabadet när huset har ett (Lars 2026-12-31). Okänd installation visar allt, som förut."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))
sys.path.insert(0, os.path.dirname(__file__))

import grid_rewards
import ha_card_feed
import house_config
import i18n_py

SPA = re.compile(r"spa\b|spabad", re.I)


def test_has_spa_ur_husfilen(tmp_path):
    f = tmp_path / "house.yaml"
    f.write_text("spa:\n  enabled: false\n")
    assert house_config.has_spa(str(f)) is False
    f.write_text("spa:\n  enabled: true\n  driver: generic\n")
    assert house_config.has_spa(str(f)) is True
    f.write_text("spa: [trasig\n")
    assert house_config.has_spa(str(f)) is True


def test_grid_rewards_texterna():
    assert SPA.search(grid_rewards.opt_in_info()["who"])
    assert not SPA.search(grid_rewards.opt_in_info(has_spa=False)["who"])


def test_korten_far_veta_om_spabad_finns():
    assert ha_card_feed.build({}, {}, has_spa=False)[1]["has_spa"] is False
    assert ha_card_feed.build({}, {}, has_spa=None)[1]["has_spa"] is True


def test_notisen_om_oforklarad_last(monkeypatch):
    import notifier
    sent = []
    monkeypatch.setattr(notifier, "send_emil", lambda *a, **k: sent.append(a[1]))
    notifier.alert_unexplained_load(3, 5, 1, 1, 0, has_spa=False)
    notifier.alert_unexplained_load(3, 5, 1, 1, 0)
    assert not SPA.search(sent[0]) and "Värmepump 1.0 kW.\n" in sent[0]
    assert "🛁 Spa 0.0 kW.\n" in sent[1]


def test_besluten_namner_inte_spa_och_ar_oversatta():
    """Samma slumpade lägen som facit (gpm_ext_gen), men i ett hus utan spabad. Facittestet visar att styrningen är oförändrad."""
    from unittest.mock import patch

    import gpm
    import gpm_ext_gen as ext
    lines = set()
    with patch.object(gpm.GlobalPriorityManager, "_restore_compressor_lock", lambda self: None), \
            patch("gpm.notifier"), patch("gpm.logger"), patch("gpm.learning.get_optimal_pi_params", return_value=(0.5, 0.05)):
        for seq in ext.scenarios(n=120):
            eng = gpm.GlobalPriorityManager()
            for st in seq:
                lines.update(eng.evaluate({**st, "has_spa": False})["log"])
    assert not [x for x in lines if SPA.search(x)]
    for part in ("Varmvatten AV.", "Energibudget nådd!", "till bil eller försäljning"):
        assert any(part in x for x in lines), part
    for text in ("Prio 10 (PEAK): Energibudget nådd! (1.00/2.00 kWh). STRYPER VÄRMEPUMP, Varmvatten och EV!",
                 "Prio 10 (PEAK): Energibudget nådd! (1.00/2.00 kWh). Stryper EV (VP undantagen pga kyla).",
                 "Prio 5.5 (BORTA): Bortaläge aktivt. Huset frostskyddas (15°C). Varmvatten AV.",
                 "Prio 5.5 (BORTA): Återgångsfas aktiv! Värmer huset inför hemkomst. Varmvatten AV."):
        out = i18n_py.tr(text, "en")
        assert not re.search(r"[åäöÅÄÖ]|Varmvatten", out), out
