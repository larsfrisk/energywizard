"""Konfigurera: delarnas ordning och vilka som är dolda på varje sida (webdashboard/static/wd2/ordning.js), och hur valen sparas (api/ui-prefs)."""
import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "webdashboard/static/wd2/ordning.js"


def _node(expr):
    if not shutil.which("node"):
        pytest.skip("node saknas")
    src = f"global.window = {{}}; global.document = {{ getElementById: () => null }}; eval(require('fs').readFileSync({json.dumps(str(JS))}, 'utf8')); const O = window.EWOrdning;"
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
    assert "EWOrdning.load()" in wd2 and "EWOrdning.apply()" in wd2 and "EWOrdning.sync()" in wd2 and 'EWOrdning.first("installningar")' in app and 'id="tariffslot"' in app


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
    assert first["layouts"] == {} and first["can_save"] is True
    assert client.post({"house_variant": "e", "house_paused": True}) == 200
    assert client.post({"layout": {"page": "oversikt", "order": ["hus", "lage"], "hidden": ["mpc"]}}) == 200
    assert client.post({"layout": {"page": "kurvlabb", "order": None, "hidden": ["insikter"]}}) == 200
    want = {"oversikt": {"order": ["hus", "lage"], "hidden": ["mpc"]}, "kurvlabb": {"order": None, "hidden": ["insikter"]}}
    got = client.get()
    assert (got["layouts"], got["house_variant"], got["house_paused"]) == (want, "e", True)
    client.post({"house_variant": "f", "house_paused": False})
    assert client.get()["layouts"] == want
    client.who["s"] = ("family", "anna")                       # egna val per användare, bara ägaren sparar
    other = client.get()
    assert other["layouts"] == {} and other["can_save"] is False
    client.who["s"] = ("owner", "lars")
    assert client.post({"layout": {"page": "oversikt", "order": None, "hidden": []}}) == 200     # Återställ rör bara sin egen sida
    assert client.get()["layouts"] == {"kurvlabb": want["kurvlabb"]}


def test_ordning_sparad_fore_dolda_delar_foljer_med(client):
    import ew_settings
    ew_settings.update(ui_prefs={"lars": {"overview_order": ["hus", "lage"]}})
    assert client.get()["layouts"] == {"oversikt": {"order": ["hus", "lage"], "hidden": []}}
    client.post({"layout": {"page": "ekonomi", "order": None, "hidden": ["elstod"]}})
    assert client.get()["layouts"]["oversikt"]["order"] == ["hus", "lage"]
    client.post({"layout": {"page": "oversikt", "order": None, "hidden": []}})                   # återställd: den gamla kommer inte tillbaka
    assert client.get()["layouts"] == {"ekonomi": {"order": None, "hidden": ["elstod"]}}


def test_ogiltiga_val_avvisas(client):
    for bad in ("hus", ["hus", "hus"], [1], ["<script>"], [f"a{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(41)], [["hus"]]):
        assert client.post({"layout": {"page": "oversikt", "order": bad, "hidden": []}}) == 400, bad
        assert client.post({"layout": {"page": "oversikt", "order": None, "hidden": bad}}) == 400, bad
    for bad in (None, [], {"order": ["hus"]}, {"page": "finnsinte", "hidden": ["hus"]}, {"page": ["oversikt"], "hidden": []}):
        assert client.post({"layout": bad}) == 400, bad
    assert client.post({}) == 400


def test_varje_del_finns_pa_sin_sida():
    """En del som tappat sitt data-del eller id (till exempel när originalet ändrar en sida) försvinner annars tyst ur Konfigurera."""
    parts = _node("O.PARTS")
    static = ROOT / "webdashboard/static"
    src = {f: (static / f).read_text(encoding="utf-8") for f in ("app.js", "news_systest.js", "wd2/wd2.js", "wd2/oversikt.js", "wd2/tesla.js")}
    text = "\n".join(src.values())
    start = {m.group(1).lower(): m.start() for m in re.finditer(r"function render([A-Z]\w+)\(", src["app.js"])}
    groups = re.search(r"const SETTINGS_GROUPS = \[(.*?)\];", src["app.js"], re.S).group(1)
    assert [p[:2] for p in parts["installningar"]] == [list(x) for x in re.findall(r'id: "(\w+)", name: "([^"]+)"', groups)]
    for page, rows in parts.items():
        assert page in start or page in ("nyheter", "kurvlabb"), page
        assert len({r[0] for r in rows}) == len(rows) > 1, page
        for row in rows:
            for sel in ([] if page == "installningar" else (row[2] if len(row) > 2 and row[2] else [f"[{row[0]}]"]) + (row[3] if len(row) > 3 else [])):
                name = re.findall(r"[\w-]+", sel)[-1]
                want = f'data-del="{name}"' if sel[0] == "[" else f'id="{name}"' if "#" + name in sel else name
                assert want in text, f"{page}/{row[0]}: {want}"
