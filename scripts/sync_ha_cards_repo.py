#!/usr/bin/env python3
"""Genererar innehållet i det separata kortarkivet `energywizard-cards` (#736).

Varför ett eget arkiv: Marknadsplatsen (HA 2026.11+) vägrar arkiv som innehåller
HA-appar, och det här arkivet är tilläggsarkiv för EnergyWizard-appen
(`repository.yaml` + `ha-addon/`). Korten kan därför inte installeras den vägen
härifrån. Ett arkiv kan bara vara en sak i taget.

Modellen (beslut väntar, se docs/ha-cards-repo.md): källan stannar här i
`ha-cards/`, där sensorns schema (`smartbox/ha_card_feed.py`) och testerna bor.
Kortarkivet är en genererad spegel som aldrig redigeras för hand - det här
skriptet skriver hela dess innehåll, så de två kan inte glida isär tyst.

  python scripts/sync_ha_cards_repo.py --out ../energywizard-cards
  python scripts/sync_ha_cards_repo.py --out ../energywizard-cards --check

`--check` skriver ingenting och avslutar med 1 om målet avviker från det som
skulle genereras (saknad, ändrad eller extra fil). Kör den innan en release av
kortarkivet, och efter varje kortändring här för att se om en synk behövs.

Skriptet vägrar skriva i en katalog som ser ut som det här arkivet
(`repository.yaml`/`ha-addon/`) och i en icke-tom katalog som saknar
synkstämpeln `.energywizard-cards-sync.json`, om inte `--force` ges.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAMP = ".energywizard-cards-sync.json"
REPO = "murre87/energywizard-cards"
SOURCE_REPO = "murre87/energywizard"

# Installationsavsnittet i kortarkivets README. Markörerna gör att
# Marknadsplatsen (HA 2026.12+) döljer avsnittet på arkivets sida där
# installera-knappen redan finns; på GitHub syns det som vanligt.
INSTALL = """<!-- ha-marketplace:exclude-start -->
## Installera

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=murre87&repository=energywizard-cards&category=plugin)

**Marknadsplatsen (Home Assistant 2026.11 eller senare)**
Inställningar → Marknadsplatsen → ⋮ → Lägg till från länk →
`https://github.com/murre87/energywizard-cards`, kategori **Dashboard**.
Installera *EnergyWizard cards* och ladda om webbläsaren (Ctrl+F5).

**HACS (HA 2026.10 och äldre)**
1. HACS → ⋮ → Anpassade arkiv → lägg till `https://github.com/murre87/energywizard-cards`, kategori **Dashboard**.
2. Sök efter *EnergyWizard cards* och installera.
3. Ladda om webbläsaren (Ctrl+F5).

**Manuellt**
1. Kopiera `dist/energywizard-cards.js` till `/config/www/`.
2. Inställningar → Dashboards → ⋮ → Resurser → lägg till `/local/energywizard-cards.js` som *JavaScript-modul*.
<!-- ha-marketplace:exclude-end -->
"""

DEVELOPMENT = """## Utveckling

Det här arkivet är en genererad spegel. Källan är `ha-cards/` i
[energywizard](https://github.com/murre87/energywizard), där sensorns schema
och testerna bor; ändringar görs där och synkas hit med
`scripts/sync_ha_cards_repo.py`. Redigera inte filer här för hand - nästa synk
skriver över dem. Fel rapporteras i
[energywizard](https://github.com/murre87/energywizard/issues), så att kort och
sensor kan felsökas ihop.

`preview.html` visar korten med exempeldata, utan Home Assistant. Öppna den i
en webbläsare.
"""

VALIDATE_YAML = """name: Validate

on:
  push:
  pull_request:
  schedule:
    - cron: "0 0 * * *"
  workflow_dispatch:

permissions: {}

jobs:
  validate-hacs:
    runs-on: "ubuntu-latest"
    steps:
      - name: HACS validation
        uses: "hacs/action@main"
        with:
          category: "plugin"
"""

# Marketplace/HACS hämtar filen ur senaste releasens assets i första hand och
# ur dist/ i andra hand. Releasejobbet bifogar samma fil som ligger i dist/,
# så båda vägarna ger exakt samma innehåll.
RELEASE_YAML = """name: Release

on:
  release:
    types: [published]

permissions:
  contents: write

jobs:
  attach-card:
    runs-on: "ubuntu-latest"
    steps:
      - uses: "actions/checkout@v4"
      - name: Bifoga kortfilen till releasen
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh release upload "${{ github.event.release.tag_name }}" dist/energywizard-cards.js --clobber
"""


def _section(text: str, start: str, end: str | None, replacement: str) -> str:
    """Byt ut avsnittet från rubriken `start` till rubriken `end` (eller EOF).

    Saknas en rubrik är käll-README:n omstrukturerad: stanna hellre än att
    generera en README med fel installationsväg.
    """
    i = text.find(start)
    if i < 0:
        raise ValueError(f"hittar inte {start!r} i ha-cards/README.md")
    if end is None:
        return text[:i] + replacement
    j = text.find(end, i)
    if j < 0:
        raise ValueError(f"hittar inte {end!r} i ha-cards/README.md")
    return text[:i] + replacement + "\n" + text[j:]


def build_readme(source: str) -> str:
    text = _section(source, "## Installera\n", "## Lägg till korten\n", INSTALL)
    text = _section(text, "## Utveckling\n", None, DEVELOPMENT)
    return text.rstrip() + "\n"


def source_commit(root: Path) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else "okänd"
    except (OSError, subprocess.TimeoutExpired):
        return "okänd"


def generate(root: Path = ROOT, commit: str | None = None) -> dict[str, bytes]:
    """Hela kortarkivets innehåll som {relativ sökväg: bytes}. Deterministiskt."""
    cards = root / "ha-cards"
    js = (cards / "energywizard-cards.js").read_bytes()
    # dist/ här och dist/ i kortarkivet är samma fil; test_ha_cards_dist.py
    # vaktar att de inte glider isär i det här arkivet.
    if (root / "dist" / "energywizard-cards.js").read_bytes() != js:
        raise ValueError("dist/energywizard-cards.js skiljer sig från ha-cards/ - kopiera källan till dist/ först")
    preview = (cards / "preview.html").read_text(encoding="utf-8")
    if 'src="energywizard-cards.js"' not in preview:
        raise ValueError("preview.html laddar inte energywizard-cards.js som väntat")
    preview = preview.replace('src="energywizard-cards.js"', 'src="dist/energywizard-cards.js"')
    hacs = {
        "name": "EnergyWizard cards",
        "filename": "energywizard-cards.js",
        "render_readme": True,
        # README:ns krav: HA 2024.1 eller senare. Nyckeln prövas bara för
        # arkiv med releaser, och då erbjuds äldre versioner i stället.
        "homeassistant": "2024.1.0",
    }
    files: dict[str, bytes] = {
        "README.md": build_readme((cards / "README.md").read_text(encoding="utf-8")).encode(),
        "hacs.json": (json.dumps(hacs, indent=2, ensure_ascii=False) + "\n").encode(),
        "dist/energywizard-cards.js": js,
        "preview.html": preview.encode(),
        "LICENSE": (root / "LICENSE").read_bytes(),
        ".github/workflows/validate.yaml": VALIDATE_YAML.encode(),
        ".github/workflows/release.yaml": RELEASE_YAML.encode(),
    }
    stamp = {
        "generated_by": f"{SOURCE_REPO} scripts/sync_ha_cards_repo.py",
        "source_repo": SOURCE_REPO,
        "source_commit": commit if commit is not None else source_commit(root),
        "target_repo": REPO,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
    }
    files[STAMP] = (json.dumps(stamp, indent=2, ensure_ascii=False) + "\n").encode()
    return files


def check(out: Path, files: dict[str, bytes]) -> list[str]:
    problems = []
    for name, data in sorted(files.items()):
        target = out / name
        if not target.is_file():
            problems.append(f"saknas: {name}")
        elif target.read_bytes() != data:
            problems.append(f"skiljer sig: {name}")
    if out.is_dir():
        for path in sorted(out.rglob("*")):
            if path.is_file() and ".git" not in path.relative_to(out).parts:
                rel = path.relative_to(out).as_posix()
                if rel not in files:
                    problems.append(f"extra fil (genereras inte): {rel}")
    return problems


def write(out: Path, files: dict[str, bytes], force: bool = False) -> None:
    if (out / "repository.yaml").is_file() or (out / "ha-addon").is_dir():
        raise ValueError(f"{out} ser ut som energywizard-arkivet självt - vägrar skriva dit")
    if out.is_dir() and any(out.iterdir()) and not (out / STAMP).is_file() and not force:
        raise ValueError(f"{out} är inte tom och saknar {STAMP} - ge --force om det verkligen är kortarkivet")
    for name, data in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path, help="katalogen som är (eller ska bli) kortarkivets rot")
    ap.add_argument("--check", action="store_true", help="skriv ingenting, avsluta med 1 vid avvikelse")
    ap.add_argument("--force", action="store_true", help="skriv även i en icke-tom katalog utan synkstämpel")
    args = ap.parse_args(argv)
    try:
        files = generate()
        if args.check:
            problems = check(args.out, files)
            for problem in problems:
                print(problem)
            if problems:
                print(f"{len(problems)} avvikelse(r) - kör utan --check för att synka")
                return 1
            print(f"{args.out} stämmer med ha-cards/ ({len(files)} filer)")
            return 0
        write(args.out, files, force=args.force)
    except (OSError, ValueError) as e:
        print(f"fel: {e}", file=sys.stderr)
        return 2
    print(f"skrev {len(files)} filer till {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
