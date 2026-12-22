"""Ordningen på korten i Översikt (webdashboard/static/wd2/ordning.js) och hur den sparas (api/ui-prefs)."""
import asyncio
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
    assert hus == ["hus", "lage", "nyckeltal", "mpc", "plan"]  # borttagna kort hoppas över, mpc hamnar efter sin föregångare


def test_flytt_raknar_bara_synliga_kort():
    # tariff är dolt (nycklarna är bara exempel): plan flyttas ett steg senare, alltså förbi detaljer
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


class _Klient:
    """Anropar vägarna direkt. FastAPI:s TestClient kräver httpx, som inte finns i smartbox/requirements.txt."""
    def __init__(self, mod):
        self.mod, self.who = mod, {"s": ("owner", "lars")}

    def get(self):
        return asyncio.run(self.mod.api_ui_prefs(None))

    def post(self, body):
        class Req:
            async def json(self):
                return body
        out = asyncio.run(self.mod.api_ui_prefs_save(Req()))
        return 200 if isinstance(out, dict) else out.status_code


@pytest.fixture
def client(tmp_path, monkeypatch):
    import importlib.util
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.chdir(ROOT / "webdashboard")
    spec = importlib.util.spec_from_file_location("webdash_ordning", ROOT / "webdashboard/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    c = _Klient(mod)
    monkeypatch.setattr(mod.AUTH, "session", lambda request: c.who["s"])
    return c


def test_ordning_och_husbild_skriver_inte_over_varandra(client):
    first = client.get()
    assert first["overview_order"] is None and first["can_save"] is True
    assert client.post({"house_variant": "e", "house_paused": True}) == 200
    assert client.post({"overview_order": ["hus", "lage"]}) == 200
    got = client.get()
    assert (got["overview_order"], got["house_variant"], got["house_paused"]) == (["hus", "lage"], "e", True)
    client.post({"house_variant": "f", "house_paused": False})
    assert client.get()["overview_order"] == ["hus", "lage"]
    client.who["s"] = ("family", "anna")                       # egen ordning per användare, bara ägaren sparar
    other = client.get()
    assert other["overview_order"] is None and other["can_save"] is False
    client.who["s"] = ("owner", "lars")
    assert client.post({"overview_order": None}) == 200
    assert client.get()["overview_order"] is None


def test_ogiltig_ordning_avvisas(client):
    for bad in ([], "hus", ["hus", "hus"], [1], ["<script>"], ["hus"] * 41, [["hus"]]):
        assert client.post({"overview_order": bad}) == 400, bad
    assert client.post({}) == 400
