"""Ordningen på korten i Översikt (webdashboard/static/wd2/ordning.js) och hur den sparas (api/ui-prefs)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "webdashboard/static/wd2/ordning.js"


def _node(expr):
    if not shutil.which("node"):
        pytest.skip("node saknas")
    src = f"global.window = {{}}; eval(require('fs').readFileSync({json.dumps(str(JS))}, 'utf8')); const O = window.EWOrdning;"
    out = subprocess.run(["node", "-e", src + f"console.log(JSON.stringify({expr}))"], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_sparad_ordning_tal_okanda_dubbla_och_nya_kort():
    std = _node("O.DEFAULT")
    assert _node("O.normalize(null)") == std and _node("O.normalize(['finnsinte'])") == std
    hus = _node("O.normalize(['hus','lage','hus','finnsinte','nyckeltal','sparat','enheter','plan','tariff','detaljer','dygnet'])")
    assert hus[0] == "hus" and sorted(hus) == sorted(std)
    assert hus[-2:] == ["dygnet", "mpc"]                     # saknat kort hamnar efter sin föregångare i standardordningen


def test_flytt_raknar_bara_synliga_kort():
    # tariff är dolt: plan flyttas ett steg senare, alltså förbi detaljer
    order = "['plan','tariff','detaljer','mpc']"
    vis = "['plan','detaljer','mpc']"
    assert _node(f"O.move({order},{vis},'plan',1)") == ["tariff", "detaljer", "plan", "mpc"]
    assert _node(f"O.move({order},{vis},'mpc',0)") == ["mpc", "plan", "tariff", "detaljer"]
    assert _node(f"O.move({order},{vis},'plan',9)") == ["tariff", "detaljer", "mpc", "plan"]
    assert _node("O.move(['plan','tariff'],['plan'],'plan',1)") == ["plan", "tariff"]


def test_ordningen_ar_inkopplad():
    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    wd2 = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    app = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert html.index("wd2/ordning.js") < html.index("wd2/wd2.js") and "wd2/ordning.css" in html
    assert "EWOrdning.load()" in wd2 and "EWOrdning.apply()" in wd2 and 'id="tariffslot"' in app


@pytest.fixture
def client(tmp_path, monkeypatch):
    testclient = pytest.importorskip("fastapi.testclient")
    import importlib.util
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.chdir(ROOT / "webdashboard")
    spec = importlib.util.spec_from_file_location("webdash_ordning", ROOT / "webdashboard/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    who = {"s": ("owner", "lars")}
    monkeypatch.setattr(mod.AUTH, "session", lambda request: who["s"])
    monkeypatch.setattr(mod.AUTH, "guard", lambda *a, **k: None, raising=False)
    c = testclient.TestClient(mod.app)
    c.who = who
    return c


def test_ordning_och_husbild_skriver_inte_over_varandra(client):
    url = "/api/ui-prefs"
    first = client.get(url).json()
    assert first["overview_order"] is None and first["can_save"] is True
    assert client.post(url, json={"house_variant": "e", "house_paused": True}).status_code == 200
    assert client.post(url, json={"overview_order": ["hus", "lage"]}).status_code == 200
    got = client.get(url).json()
    assert (got["overview_order"], got["house_variant"], got["house_paused"]) == (["hus", "lage"], "e", True)
    client.post(url, json={"house_variant": "f", "house_paused": False})
    assert client.get(url).json()["overview_order"] == ["hus", "lage"]
    client.who["s"] = ("family", "anna")                       # egen ordning per användare, bara ägaren sparar
    other = client.get(url).json()
    assert other["overview_order"] is None and other["can_save"] is False
    client.who["s"] = ("owner", "lars")
    assert client.post(url, json={"overview_order": None}).status_code == 200
    assert client.get(url).json()["overview_order"] is None


def test_ogiltig_ordning_avvisas(client):
    for bad in ([], "hus", ["hus", "hus"], [1], ["<script>"], ["hus"] * 41, [["hus"]]):
        assert client.post("/api/ui-prefs", json={"overview_order": bad}).status_code == 400, bad
    assert client.post("/api/ui-prefs", json={}).status_code == 400
