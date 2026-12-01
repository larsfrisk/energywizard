"""Tidslinjens tooltip: banornas serie (custom) har bara celler med värde > 0,02, så dess dataIndex är en plats i laneData och inte timmen.
Över banorna blev tooltipen fel timme. Timmens index ligger i value[0]. Testet kör själva uttrycket ur app.js i node (fix från Lars Frisk)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = (Path(__file__).resolve().parents[1] / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")


def snippet():
    m = re.search(r"(const p0 = ps\.find.*?;\n\s*const i = .*?, h = d\.hours\[i\];)", APP, re.S)
    assert m, "tooltip-uttrycket finns inte i app.js"
    return m.group(1)


def index_for(ps):
    code = "const d = {hours: Array.from({length: 24}, (_, k) => k)};\nconst ps = %s;\n%s\nconsole.log(JSON.stringify([i, h]));" % (json.dumps(ps), snippet())
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")


def test_över_banorna_används_timmens_index_inte_platsen_i_laneData():
    assert index_for([{"seriesType": "custom", "dataIndex": 3, "value": [17, 2, 0.5, 0]}]) == [17, 17]


def test_vanlig_serie_går_före_banorna_och_använder_sitt_dataIndex():
    assert index_for([{"seriesType": "custom", "dataIndex": 3, "value": [17, 2, 0.5, 0]}, {"seriesType": "line", "dataIndex": 9}]) == [9, 9]
    assert index_for([{"seriesType": "line", "dataIndex": 5}]) == [5, 5]


def test_banserie_utan_värdelista_faller_tillbaka_på_dataIndex():
    assert index_for([{"seriesType": "custom", "dataIndex": 4, "value": 0.7}]) == [4, 4]
