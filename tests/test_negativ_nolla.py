"""Temperaturer får aldrig visas som "-0°": f"{-0.3:.0f}" och (-0.3).toFixed(0) ger "-0" (appens hälsningsrad visade "-0° (-0–2°)")."""
import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _deg():
    src = (ROOT / "ewapp" / "app.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_deg")
    ns = {}
    exec(compile(ast.Module([fn], []), "app.py", "exec"), ns)
    return ns["_deg"], src


def test_degrees_never_show_a_minus_sign_on_zero():
    deg, _ = _deg()
    assert [deg(v) for v in (-0.3, -0.4, 0.0, 0.4, -0.5, 0.5, 1.6, -1.6, -2.0, 12)] == ["0°", "0°", "0°", "0°", "0°", "0°", "2°", "-2°", "-2°", "12°"]


def test_the_greeting_and_the_car_line_use_it():
    _, src = _deg()
    assert "bits.append(_deg(_tnow)" in src and 'out.append(f"Ute {_deg(tmp)}")' in src
    assert "{wa['temperature']:.0f}" not in src and "{tmp:.0f}°" not in src and "{lo:.0f}" not in src


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_the_web_formatter_never_returns_negative_zero():
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    line = next(l for l in js.split("\n") if l.startswith("function fmt("))
    prog = line + "\nconsole.log(JSON.stringify([fmt(-0.3,0,'°'), fmt(-0.04,1,' °C'), fmt(-0.0,0,'x'), fmt(-0.6,0,'°'), fmt(-1.25,1,''), fmt(0.4,0,'°'), fmt(null,1,'x'), fmt(-10,0,'°')]))"
    out = subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ["0°", "0.0 °C", "0x", "-1°", "-1.3", "0°", "–", "-10°"]


def _pump_outdoor(rows):
    src = (ROOT / "ewapp" / "app.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "pump_outdoor")

    class Res:
        def first(self):
            return rows[0] if rows else None

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, q, params=None):
            if isinstance(rows, Exception):
                raise rows
            self.q, self.params = q, params
            return Res()

    ns = {"ENGINE": type("E", (), {"connect": staticmethod(lambda: Conn())}), "text": lambda q: q}
    exec(compile(ast.Module([fn], []), "app.py", "exec"), ns)
    return ns["pump_outdoor"]


def test_pump_outdoor_is_used_first_and_falls_back_to_none():
    assert _pump_outdoor([(-1,)])() == -1.0
    assert _pump_outdoor([])() is None                 # inget färskt värde: hälsningen använder väderentiteten
    assert _pump_outdoor(RuntimeError("db nere"))() is None


def test_greeting_prefers_the_pump_sensor_over_the_weather_entity():
    _, src = _deg()
    assert "_po if _po is not None else wa.get(\"temperature\")" in src
