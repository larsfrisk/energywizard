"""ewapp: native-läge (Android-WebView) ska aldrig visa installationsprompt/-rader,
och serverfel/offline (5xx/nätverksfel) ska ge en ärlig offline-vy med senast
kända data i stället för inloggningsformulär. 401/403 vid första hämtningen
ger login som förut."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")

NEW_STRINGS = [
    "Ingen kontakt med servern",
    "Servern svarar inte just nu. Det är inte ett inloggningsfel – kontrollera att "
    "EnergyWizard kör och att du är på rätt nätverk, och försök igen.",
    "visar senast kända data",
    "Data kan vara gammal.",
    "Tomt eller admin = ägare",
]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for mobile UI checks")
def test_native_och_offline_beteende():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_native_offline.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_alla_installationsytor_gardas_av_native():
    # Prompten, Bil-raden och Inställningar-raden går alla via needInstall/isStandalone.
    assert 'navigator.userAgent || "").includes("EnergyWizardAndroid/")' in APP_JS
    assert "const needInstall = () => !isStandalone()" in APP_JS
    assert "needInstall() && page === \"bil\"" in APP_JS                 # Bil-raden
    assert "if (_instShown || !needInstall()) return;" in APP_JS        # prompten
    assert "const standalone = isStandalone();" in APP_JS               # Inställningar
    assert "function installApp() {\n  if (isNativeApp()) return;" in APP_JS


def test_nya_strangar_finns_pa_engelska_och_tjeckiska():
    dicts = {lang: json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                               .read_text(encoding="utf-8")) for lang in ("en", "cs")}
    assert set(dicts["en"]) == set(dicts["cs"]), "en/cs-nycklarna ska vara identiska"
    for s in NEW_STRINGS:
        for lang, d in dicts.items():
            assert d.get(s), f"{lang} saknar översättning för {s!r}"
