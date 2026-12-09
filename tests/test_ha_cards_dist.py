"""HACS hämtar korten ur dist/ (hacs.json i roten). ha-cards/ är källan och förhandsvisningen; de två filerna måste vara lika."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dist_ar_samma_fil_som_kallan():
    assert (ROOT / "dist" / "energywizard-cards.js").read_text(encoding="utf-8") == \
        (ROOT / "ha-cards" / "energywizard-cards.js").read_text(encoding="utf-8"), "kopiera ha-cards/energywizard-cards.js till dist/"


def test_hacs_json_pekar_pa_filen():
    h = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert h["filename"] == "energywizard-cards.js" and (ROOT / "dist" / h["filename"]).is_file()


def test_korten_ar_registrerade():
    js = (ROOT / "dist" / "energywizard-cards.js").read_text(encoding="utf-8")
    for tag in ("energywizard-house-card", "energywizard-heat-card", "energywizard-car-card", "energywizard-economy-card", "energywizard-battery-card", "energywizard-bath-card"):
        assert f'customElements.define("{tag}"' in js
    assert "a.eco" in js and "button[data-period]" in js and "Sparat genom tajmning" in js
    assert "Mot självförbrukning" in js and 'data-period="all"' not in js and "data-period=\"all\"" not in js
    assert "a.batt" in js and "a.solar" in js and "Sparar" in js
    assert "a.bath" in js and "Uppvärmning planeras inför badtiden" in js


def test_bilkortets_knappar_anropar_ha_och_visas_bara_med_vaeljare():
    js = (ROOT / "dist" / "energywizard-cards.js").read_text(encoding="utf-8")
    assert 'callService("select", "select_option"' in js and "select.energywizard_ev_${c.id}_mode" in js
    assert "select.energywizard_away_mode" in js and "t.awayWhy" in js and "cmdFailed" in js
    assert "controls !== false" in js and "config.controls === false" in js
    assert "select.energywizard_heat_mode" in js and "t.heatWhy" in js and "cmdFailed" in js
    assert "select.energywizard_summer_strategy" in js and "t.summerModes" in js and "t.summerHint" in js
    assert "controls !== false" in js            # kan stängas av i kortets inställningar


def test_marknadsplatsen_lovas_inte_nar_arkivet_innehaller_appen():
    """#736: Marknadsplatsen (HA 2026.11+) vägrar arkiv med HA-appar. Så länge det här arkivet
    är tilläggsarkiv (repository.yaml) får dokumentationen inte anvisa Marknadsplatsen som
    installationsväg för korten - den ska säga varför och peka på manuell installation."""
    if not (ROOT / "repository.yaml").is_file():
        return  # appen har flyttat ut: då kan korten installeras via Marknadsplatsen igen
    readme = (ROOT / "ha-cards" / "README.md").read_text(encoding="utf-8")
    assert "innehåller appar" in readme and "Manuellt" in readme
    assert "Lägg till från länk" not in readme
    assert "Marknadsplatsen\ninstallerar inte arkiv med appar" in (ROOT / "README.md").read_text(encoding="utf-8")
