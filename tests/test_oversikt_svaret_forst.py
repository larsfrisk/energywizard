"""Översikten "Svaret först" (webdashboard/static/wd2/oversikt.js): det som visas ska följa serverns svar."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "webdashboard/static/wd2/oversikt.js"
SETUP = """
global.window = {}; global.document = { getElementById: () => null };
eval(require('fs').readFileSync(%s, 'utf8'));
const O = window.EWOversikt;
const E = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const view = (o) => ({ d: {}, E, N: (v, n) => Number(v).toFixed(n || 0), unit: 'kr', ico: (k) => '[' + k + ']', house: '', strip: '',
  deviceHtml: () => '', verdict: () => 'utfall', decisionHtml: E, ...o });
""" % json.dumps(str(JS))
BAT = {"kind": "battery", "action": "export", "active": True, "end": "2026-12-22T20:30:00+01:00", "when": "till 20:30",
       "title": "🔋 Batteriet laddar ur och säljer", "detail": "till 44 % · spotpris 1,31 kr/kWh · mer"}


def _node(expr):
    if not shutil.which("node"):
        pytest.skip("node saknas")
    out = subprocess.run(["node", "-e", SETUP + f"console.log(JSON.stringify({expr}))"], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _html(**view):
    return _node(f"O.html(view({json.dumps(view)}))")


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_laget_sager_pris_och_batteri_utan_att_upprepa_sig():
    d = {"mode": "EXPENSIVE", "price": 1.6, "total_purchase_price": 2.66,
         "decision": "Batteriet laddar ur på dyr el. Värmen sänkt, huset har värme att ge av."}
    out = _html(d=d, plan={"ok": True, "items": [BAT]})
    top = out[:out.index("<details")]
    assert "Dyr el nu." in top and "Batteriet laddar ur till 20:30." in top and "Värmen sänkt" in top
    assert "på dyr el" not in top and "på dyr el" in out          # hela motiveringen finns under Varför?
    assert "2.66" in out and "inklusive avgifter" in out
    utan = _html(d={**d, "total_purchase_price": None}, plan=None)
    assert "spotpris" in utan and "Batteriet laddar ur på dyr el." in utan[:utan.index("<details")]
    assert "Ingen plan att visa just nu." in utan


def test_harnast_visar_fem_och_gommer_resten():
    items = [{**BAT, "active": i == 0, "title": f"🔋 Steg {i}"} for i in range(7)]
    out = _html(plan={"ok": True, "items": items})
    assert out.count("<li hidden>") == 2 and "(7)" in out and "🔋" not in out
    assert "data-visa-alla" not in _html(plan={"ok": True, "items": items[:5]})


def test_siffror_hittar_inte_pa_varden():
    tomt = _text(_html())
    assert "Samlar förbrukning" in tomt and "Solel" not in tomt and "Sparat" not in tomt and "Lokal MPC" not in tomt
    sav = {"ok": True, "periods": {"today": {"kwh": 0.1, "paid_kr": 1, "saved_kr": 0}, "week": {"kwh": 100, "paid_kr": 80, "saved_kr": -20, "pct": -33}}}
    out = _text(_html(sav=sav, mpc={"ok": True, "enabled": True, "total": {"saving": 1}},
                      plan={"ok": True, "items": [], "solar_days": {"today_kwh": 4, "produced_today_kwh": 3.5, "tomorrow_kwh": 3.1}}))
    assert "33 % högre än utan styrning" in out and "0.80" in out and "3.5 kWh" in out and "Provkör" in out and "utfall" in out


def test_mpc_sager_styr_bara_nar_dess_plan_galler():
    for why, ord_ in (("mpc", "Styr batteriet"), ("no_plan", "Provkör")):
        assert ord_ in _text(_html(mpc={"ok": True, "enabled": True, "battery": {"enabled": True, "why": why}}))


def test_perioder_och_axelsteg():
    assert _node("O.runs([1,1,0,2,2,1], (v) => v)") == [[1, 0, 2], [2, 3, 5], [1, 5, 6]]
    for hogst in (0.03, 0.4, 2.66, 7, 45):
        s = _node(f"O.step({hogst})")
        assert 1 <= hogst / s <= 4.0001, (hogst, s)
