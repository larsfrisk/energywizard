"""HACS-dörrens checklista (ha-integration/): ärlig och tokenfri.

Laddar checklist.py direkt utan att köra integrationens __init__
(som kräver Home Assistant), så testet kör i vanliga CI.
"""
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "ha-integration" / "custom_components" / "energywizard"


def _load():
    pkg = types.ModuleType("ew_door_pkg")
    pkg.__path__ = [str(PKG)]
    sys.modules.setdefault("ew_door_pkg", pkg)
    for name in ("const", "checklist"):
        spec = importlib.util.spec_from_file_location(
            f"ew_door_pkg.{name}", PKG / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"ew_door_pkg.{name}"] = module
        spec.loader.exec_module(module)
    return sys.modules["ew_door_pkg.checklist"]


checklist = _load()


def _rows(**kw):
    return {r["check"]: r for r in checklist.build_checklist(**kw)}


def test_tillaggshus_redo_utan_token():
    rows = _rows(
        domains={"hassio", "nordpool", "mqtt", "zaptec"},
        states={"sensor.energywizard_kort": "billigt",
                "weather.home": "sunny", "climate.pump": "heat"},
        supervisor=True,
    )
    assert checklist.summary(list(rows.values()))["state"] == "ready"
    assert "ingen token" in rows["supervisor"]["detail"]


def test_nyinstallation_utan_motor_ljuger_inte_klart():
    rows = _rows(domains=set(), states={}, supervisor=True)
    assert rows["energywizard_running"]["ok"] is False
    assert checklist.summary(list(rows.values()))["state"] == "action_needed"


def test_docker_token_bara_lokalt_aldrig_moln():
    rows = _rows(domains=set(), states={}, supervisor=False)
    assert "lokalt i EnergyWizard" in rows["supervisor"]["action"]
    assert "aldrig till något moln" in rows["supervisor"]["action"]


def test_valfria_rader_blockerar_aldrig():
    rows = _rows(domains=set(),
                 states={"sensor.energywizard_kort": "dyrt"},
                 supervisor=None)
    assert checklist.summary(list(rows.values()))["state"] == "ready"
    assert rows["mqtt"]["ok"] is None
