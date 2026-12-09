"""#779: ewapp-manifestet byggs ur installationen (bilar i house_config.yaml, valda lampor)
i stället för hårdkodade genvägar, och alla tider i ewapp följer installationens tidszon
(local_sql.installation_timezone) i stället för fast Europe/Stockholm."""
import importlib.util
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ewapp():
    os.environ.setdefault("POSTGRES_USER", "u")
    os.environ.setdefault("POSTGRES_PASSWORD", "p")
    os.environ.setdefault("POSTGRES_DB", "d")
    os.environ.setdefault("DASHBOARD_PASSWORD", "test")
    os.environ.setdefault("EW_NO_WATCH", "1")
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__

    def quiet(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "check_dir": False})

    StaticFiles.__init__ = quiet
    cwd = os.getcwd()
    os.chdir(ROOT / "ewapp")
    try:
        spec = importlib.util.spec_from_file_location("ewapp_779", ROOT / "ewapp" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def _shortcuts(ew, monkeypatch, cars, windows=None, up=()):
    monkeypatch.setattr(ew, "CARS", cars)
    monkeypatch.setattr(ew, "_windows_group", lambda: windows)
    monkeypatch.setattr(ew, "_up_lights", lambda: list(up))
    resp = ew.manifest()
    assert resp.media_type == "application/manifest+json"
    return json.loads(resp.body)["shortcuts"]


def test_manifest_utan_bilar_far_generisk_genvag(monkeypatch):
    ew = _ewapp()
    assert _shortcuts(ew, monkeypatch, {}) == [
        {"name": "Ladda nu", "short_name": "Ladda nu", "url": "./?pwa=1"}]


def test_manifest_en_bil(monkeypatch):
    ew = _ewapp()
    sc = _shortcuts(ew, monkeypatch, {"volvo": {"name": "Volvon"}})
    assert sc == [{"name": "Ladda Volvon nu", "short_name": "Ladda Volvon", "url": "./?do=volvo_start"}]


def test_manifest_tva_bilar_och_lampor(monkeypatch):
    ew = _ewapp()
    sc = _shortcuts(ew, monkeypatch,
                    {"tesla": {"name": "Tesla"}, "nissan": {"name": "Nissan"}},
                    windows="light.fonster", up=["light.uppe"])
    assert [s["url"] for s in sc] == ["./?do=tesla_start", "./?do=nissan_start",
                                      "./?do=goodnight", "./?do=windows_on"]
    assert sc[0]["name"] == "Ladda Tesla nu" and sc[2]["name"] == "Godnatt – släck uppe"


def test_manifest_ljusgenvagar_bara_nar_lampor_valda(monkeypatch):
    ew = _ewapp()
    sc = _shortcuts(ew, monkeypatch, {"bil": {"name": "Bilen"}}, windows="light.fonster")
    assert [s["url"] for s in sc] == ["./?do=bil_start", "./?do=windows_on"]


def test_statiska_manifestet_har_inga_hardkodade_genvagar():
    text = (ROOT / "ewapp" / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
    for word in ("Tesla", "Nissan", "Godnatt", "fönsterlampor", "shortcuts"):
        assert word not in text
    assert json.loads(text)["name"] == "EnergyWizard"      # mallen (ikoner/färger) finns kvar


def test_tz_foljer_installationens_tidszon(monkeypatch):
    ew = _ewapp()
    monkeypatch.setenv("PRICE_TIMEZONE", "Europe/Helsinki")
    assert ew.tz().key == "Europe/Helsinki"
    monkeypatch.setenv("PRICE_TIMEZONE", "Europe/Oslo")
    assert ew.tz().key == "Europe/Oslo"                     # läses vid varje anrop, ingen omstart


def test_tz_reserv_ar_svensk_tid(monkeypatch):
    ew = _ewapp()

    def boom():
        raise RuntimeError("äldre smartbox")

    monkeypatch.setattr(ew, "installation_timezone", boom)
    assert ew.tz().key == "Europe/Stockholm"
    monkeypatch.setattr(ew, "installation_timezone", None)
    assert ew.tz().key == "Europe/Stockholm"
