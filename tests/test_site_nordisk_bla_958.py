"""#958: publika sajten (docs/) i Nordisk bla - platt, ljust, inga gradienter/glas.

Siffror och texter andras inte har; testet vaktar bara temat och att
mobilen inte kan scrolla i sidled (overflow-x:clip + responsiva gridar).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TOKENS = ["#F4F7FA", "#FFFFFF", "#142433", "#1D6FB8", "#0F4C81", "#E3EEF7", "#D6E2EC"]


def _read(name):
    return (DOCS / name).read_text(encoding="utf-8")


def test_tokens_finns_i_bada_css():
    for name in ("style.css", "site.css"):
        css = _read(name)
        for token in TOKENS:
            assert token in css, f"{token} saknas i {name}"


def test_inga_gradienter_eller_glas():
    for name in ("style.css", "site.css", "index.html", "en/index.html", "nyheter.html"):
        text = _read(name)
        assert "gradient(" not in text, name
        assert "linearGradient" not in text, name
        assert "backdrop-filter" not in text, name


def test_gamla_morka_grona_temat_borta():
    for name in ("style.css", "site.css", "index.html", "en/index.html", "nyheter.html"):
        text = _read(name).lower()
        for old in ("#22d3a0", "#38bdf8", "#0a0f1c", "#0b1220"):
            assert old not in text, f"{old} kvar i {name}"


def test_mobil_ingen_sidscroll():
    assert "overflow-x:clip" in _read("style.css")
    site = _read("site.css")
    assert "overflow-x:clip" in site
    assert "minmax(min(100%,280px)" in site
    assert "@media (max-width:520px)" in site


def test_arliga_siffror_ordval_kvar():
    index = _read("index.html")
    assert "styrningens egen besparing" in index
    assert "Total nytta inkl. solel är märkt som det" in index
