"""#469: batteriet visade 81 % i appen mot 95 % i HA, utan logg/sensor att avgöra orsaken på.
Värdet visas direkt ur senaste sensor_log-raden; det som saknades var när det lästes. Nu följer
läsåldern med, och ett gammalt värde markeras i stället för att se aktuellt ut."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _age_fn():
    src = (ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_battery_soc_age_min")
    ns = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "_battery_soc_age_min", "exec"), ns)
    return ns["_battery_soc_age_min"]


def test_alder_i_minuter():
    now = datetime(2026, 11, 16, 16, 30, tzinfo=timezone.utc)
    assert _age_fn()({"timestamp": now - timedelta(minutes=3)}, now) == 3.0
    assert _age_fn()({"timestamp": now - timedelta(hours=2)}, now) == 120.0
    assert _age_fn()({"timestamp": None}, now) is None
    assert _age_fn()({"timestamp": (now - timedelta(minutes=5)).replace(tzinfo=None)}, now) == 5.0


def test_api_och_ui_visar_lastid_och_gammalt_varde():
    app = (ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8")
    assert '"battery_soc_age_min": _battery_soc_age_min(row)' in app
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Värdet är gammalt" in js and "battery_soc_age_min > 10" in js
