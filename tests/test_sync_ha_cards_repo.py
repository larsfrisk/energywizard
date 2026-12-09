"""#736: kortarkivet energywizard-cards genereras ur ha-cards/ av
scripts/sync_ha_cards_repo.py. Det genererade innehållet ska uppfylla
Marknadsplatsens/HACS krav för ett dashboard-arkiv (hacs.json i roten, filen
namngiven efter arkivet i dist/, README med installationsväg) och aldrig
peka tillbaka på det här arkivet, som Marknadsplatsen vägrar för att det
innehåller appen."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sync_ha_cards_repo", ROOT / "scripts" / "sync_ha_cards_repo.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

FILES = sync.generate(commit="testcommit")


def test_genererade_filer():
    assert set(FILES) == {
        "README.md", "hacs.json", "dist/energywizard-cards.js", "preview.html",
        "LICENSE", ".github/workflows/validate.yaml", ".github/workflows/release.yaml",
        ".energywizard-cards-sync.json",
    }
    # Inget som gör arkivet till ett app-arkiv får följa med.
    assert not any(name.startswith(("ha-addon/", "custom_components/")) or name == "repository.yaml"
                   for name in FILES)


def test_hacs_json_och_filnamn():
    hacs = json.loads(FILES["hacs.json"])
    assert hacs["name"] == "EnergyWizard cards"
    # Filnamnet är arkivnamnet + .js, så Marknadsplatsen hittar filen även
    # utan filename-nyckeln; nyckeln står ändå där för HACS.
    assert hacs["filename"] == "energywizard-cards.js"
    assert FILES["dist/energywizard-cards.js"] == (ROOT / "ha-cards" / "energywizard-cards.js").read_bytes()


def test_readme_anvisar_kortarkivet_inte_app_arkivet():
    readme = FILES["README.md"].decode()
    assert "https://github.com/murre87/energywizard-cards" in readme
    assert "Marknadsplatsen" in readme and "HACS" in readme and "Manuellt" in readme
    # Den gamla, trasiga vägen (#736) får inte följa med i genereringen.
    assert "fungerar inte än" not in readme
    assert "Lägg **inte** till" not in readme
    # Kortbeskrivningarna kommer från käll-README:n och ska vara kvar.
    for card in ("energywizard-house-card", "energywizard-heat-card", "energywizard-car-card",
                 "energywizard-economy-card", "energywizard-battery-card", "energywizard-bath-card"):
        assert card in readme
    # Installationsavsnittet döljs på Marknadsplatsens arkivsida (HA 2026.12+).
    assert "<!-- ha-marketplace:exclude-start -->" in readme
    assert "<!-- ha-marketplace:exclude-end -->" in readme


def test_preview_och_licens():
    assert b'src="dist/energywizard-cards.js"' in FILES["preview.html"]
    assert FILES["LICENSE"] == (ROOT / "LICENSE").read_bytes()
    assert b"GNU AFFERO GENERAL PUBLIC LICENSE" in FILES["LICENSE"]


def test_validate_workflow_ar_plugin():
    assert b'category: "plugin"' in FILES[".github/workflows/validate.yaml"]
    assert b"hacs/action@main" in FILES[".github/workflows/validate.yaml"]


def test_staempel_staemmer_med_innehallet():
    stamp = json.loads(FILES[".energywizard-cards-sync.json"])
    assert stamp["source_commit"] == "testcommit"
    assert stamp["target_repo"] == "murre87/energywizard-cards"
    for name, digest in stamp["files"].items():
        assert hashlib.sha256(FILES[name]).hexdigest() == digest


def test_skriv_och_kontrollera(tmp_path):
    out = tmp_path / "energywizard-cards"
    sync.write(out, FILES)
    assert sync.check(out, FILES) == []
    # Handredigering i spegeln upptäcks.
    (out / "README.md").write_text("handredigerad", encoding="utf-8")
    assert sync.check(out, FILES) == ["skiljer sig: README.md"]
    # Extra och saknade filer upptäcks också.
    (out / "extra.txt").write_text("x", encoding="utf-8")
    (out / "hacs.json").unlink()
    assert sync.check(out, FILES) == [
        "skiljer sig: README.md", "saknas: hacs.json", "extra fil (genereras inte): extra.txt"]


def test_vaegrar_skriva_i_app_arkivet(tmp_path):
    (tmp_path / "repository.yaml").write_text("name: x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="energywizard-arkivet"):
        sync.write(tmp_path, FILES, force=True)


def test_vaegrar_okand_icke_tom_katalog(tmp_path):
    (tmp_path / "annat.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="--force"):
        sync.write(tmp_path, FILES)
    sync.write(tmp_path, FILES, force=True)  # med --force går det
