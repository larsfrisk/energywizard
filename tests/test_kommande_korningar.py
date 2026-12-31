"""Kortet Kommande körningar i mobilappen: planens kvartar blir körningar (ewapp/static/app.js, körs i Node)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
Q = 900_000
NOW = 1_800_000_000_000 // Q * Q


def _runs(slots, now=NOW):
    if not shutil.which("node"):
        pytest.skip("node saknas")
    src = JS[JS.index("const RUN_H = "):JS.index("function upcomingRunsCard()")]
    prog = src + f"""
const slots = {json.dumps(slots)}.map((s, i) => ({{ t: new Date({NOW} + i * {Q}).toISOString(), ...s }}));
console.log(JSON.stringify(upcomingRuns(slots, {now}, {{ tesla: "Tesla" }})));"""
    out = json.loads(subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True, timeout=30).stdout)
    return [(r["label"], (r["st"] - NOW) // Q, (r["en"] - NOW) // Q) for r in out]


def test_kvartar_slas_ihop_och_uppehall_delar():
    slots = [{"bat": "discharge"}, {"bat": "export"}, {"bat": "hold"}, {"bat": "charge", "ev": {"tesla": 5}}, {"ev": {"tesla": 0}}, {"bat": "charge"}]
    assert _runs(slots) == [("Använd batteri", 0, 2), ("Ladda batteri", 3, 4), ("Tesla", 3, 4), ("Ladda batteri", 5, 6)]


def test_avslutade_kvartar_och_efter_tolv_timmar_raknas_inte():
    slots = [{"hw": i in (0, 47, 48, 49)} for i in range(60)]
    assert _runs(slots, NOW + Q) == [("Varmvatten", 47, 49)]


def test_hogst_fem_och_varme_hela_natten_visas_inte():
    assert _runs([{"heat": "CHEAP"} for _ in range(48)]) == []
    assert _runs([{"heat": "CHEAP"} for _ in range(8)]) == [("Förvärm hus", 0, 8)]
    assert len(_runs([{"disk": i % 2 == 0} for i in range(40)])) == 5
    assert _runs([]) == []


def test_kortet_ligger_pa_hem():
    hem = JS[JS.index("function pageHem()"):]
    assert "${upcomingRunsCard()}${flowCard()}" in hem[:hem.index("async function")]
