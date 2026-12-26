"""Planklockans förklaring följer styrläget, inte bara prisets läge inom dygnet (originalets #1180)."""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_sankt_varme_ger_aldrig_billigt_text():
    with open(os.path.join(ROOT, "smartbox/static/planclock.js"), encoding="utf-8") as f:
        js = f.read()
    assert '"Billigt – därför körs det nu"' not in js
    # Värmeläget avgör före den relativa prisnivån (lev)
    why = js[js.index("mid.why.textContent"):]
    assert why.index('s.heat === "EXPENSIVE"') < why.index("lev < 0.33")
    assert why.index('s.heat === "CHEAP"') < why.index("lev < 0.33")
    assert "Dyrt – därför sänks värmen från värmepumpen" in js
    assert "Billigt – därför värmer värmepumpen på huset" in js
    # Lasterna som körs namnges
    assert "running.join" in js and "carName(car)" in js and "L.battery" in js
