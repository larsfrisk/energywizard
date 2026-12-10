"""#774: knappraderna på HA-korten har rubrik, Borta frågar först, och knappen fastnar inte grå."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="node saknas")
def test_knappar_har_rubrik_bekraftelse_och_slapper_gra_lage():
    result = subprocess.run(["node", "tests/test_ha_card_buttons.cjs"], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ha-card-buttons-ok" in result.stdout
