"""Telemetrisidan (/admin i insamlaren): själva sidan innehåller ingen data, och datavägarna bakom den är fortfarande låsta."""
import asyncio
import importlib.util
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "telemetry-collector" / "admin.html").read_text(encoding="utf-8")


def _collector(monkeypatch, tmp_path, token="hemlig-nyckel-123"):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    if token:
        monkeypatch.setenv("STATS_TOKEN", token)
    else:
        monkeypatch.delenv("STATS_TOKEN", raising=False)
    spec = importlib.util.spec_from_file_location("collector_admin_page", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Req:
    def __init__(self, token=None, body=None):
        self.headers = {"X-Stats-Token": token} if token else {}
        self._body = body

    async def json(self):
        return self._body


def test_sidan_serveras_utan_nyckel_och_utan_data(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    asyncio.run(mod.ingest_drivers(Req(body={"house": "a" * 16, "version": "1.564", "drivers": ["battery:solax@Solax Gen2#X1"]})))
    r = asyncio.run(mod.admin_page())
    page = r.body.decode("utf-8")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and r.headers["content-type"].startswith("text/html")
    assert "Administratörsnyckel" in page
    assert "a" * 16 not in page and "Solax" not in page and "hemlig-nyckel-123" not in page       # ingen data eller nyckel i själva sidan


def test_datavägarna_bakom_sidan_kräver_fortfarande_nyckeln(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    for fn in (mod.stats, mod.error_groups):
        assert asyncio.run(fn(Req())).status_code == 403
        assert asyncio.run(fn(Req("fel"))).status_code == 403
    assert asyncio.run(mod.stats(Req("hemlig-nyckel-123")))["active"] == 0


def test_sidan_skickar_nyckeln_bara_som_header_till_samlaren_och_sparar_den_bara_i_fliken():
    assert 'headers: { "X-Stats-Token": KEY }' in HTML
    assert "sessionStorage" in HTML and "localStorage" not in HTML          # försvinner när fliken stängs
    assert "fetch(path" in HTML and not re.search(r"fetch\(\s*[\"']https?://", HTML)   # bara samma ursprung
    assert "?token=" not in HTML and "token=" not in re.sub(r'id="tok"', "", HTML)        # aldrig nyckeln i en adress
    assert not re.search(r"<script[^>]+src=", HTML)                          # inga externa skript
    assert 'name="robots" content="noindex' in HTML


def test_all_data_från_api_visas_via_esc():
    """Varje ${...} i en mall som bygger HTML och som kan innehålla text från samlaren (husnamn, fel, utdrag, referens) går genom esc()."""
    risky = re.findall(r"\$\{([^}]*)\}", HTML)
    allowed = ("esc(", "ago(", "bars(", "t(", "list.length", "D.houses.length", "l}", "k}", "n}", "Math.round", "L.map", "devs", "h.errors.map", "g.versions.map",
               "list.map", "d.", "cats", "k === tab", "bad ?", "old ?", "h.mine", "h.reinstalls", "live ?", "g.support ?", "h.ping_only", "TABS.map", "errHouses", "(h.reinstalls")
    # Fält som aldrig innehåller fri text från samlaren: räknare och nycklar vi själva sätter
    safe_exact = {"k", "l", "n", "list.length", "D.houses.length", "errHouses", "g.houses", "g.reports", "x.parts", "h.reinstalls", "h.reinstalls > 1 ? \"er\" : \"\""}
    for expr in risky:
        e = expr.strip()
        if e in safe_exact or any(e.startswith(a) for a in allowed):
            continue
        raise AssertionError(f"oescapad data i mall: ${{{e}}}")


def test_inga_inline_händelser_med_data():
    assert "onclick=" not in HTML and "onerror=" not in HTML and "javascript:" not in HTML
