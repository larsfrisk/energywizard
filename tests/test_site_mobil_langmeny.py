"""Sajten pa mobil: sprakvalet far aldrig spranga sidbredden.

14 sprakpiller pa rad i toppmenyn gjorde startsidan bredare an
telefonskarmen (sidoscroll, innehall avklippt). Sprakvalet ligger nu
i en details-meny (en knapp), och CSS:en haller menyn innanfor
skarmen aven pa RTL-sidor.
"""
from pathlib import Path
import re

DOCS = Path(__file__).resolve().parent.parent / "docs"
INDEX_PAGES = [DOCS / "index.html"] + sorted(DOCS.glob("*/index.html"))


def test_sprakpiller_ligger_i_meny_inte_pa_rad():
    checked = 0
    for page in INDEX_PAGES:
        html = page.read_text(encoding="utf-8")
        if 'class="lang"' not in html:
            continue
        checked += 1
        assert html.count('<details class="langmenu">') == 1, page
        menu = re.search(
            r'<details class="langmenu">.*?</details>', html, re.S
        ).group(0)
        # Alla sprakpiller inuti menyn, inga kvar ute i toppmenyn.
        assert menu.count('class="lang"') == html.count('class="lang"'), page
        assert menu.count('class="lang"') >= 13, page
    assert checked >= 14


def test_langmeny_css_haller_sig_innanfor_skarmen():
    css = (DOCS / "site.css").read_text(encoding="utf-8")
    assert ".langmenu { position:relative;" in css
    # Menyn ankras mot kanten (RTL-sakert) och scrollar lodrat, aldrig sidled.
    assert "inset-inline-end:0" in css
    assert "overflow-y:auto" in css
    # Sidan som helhet far aldrig scrolla i sidled.
    assert "html { overflow-x:clip;" in css
