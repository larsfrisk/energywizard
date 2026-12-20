"""Checklistelogiken: ärlig, tokenfri, ljuger aldrig klart."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from energywizard.checklist import build_checklist, summary  # noqa: E402


def rows_by_check(**kw):
    return {r["check"]: r for r in build_checklist(**kw)}


def test_addon_house_ready_without_token():
    rows = rows_by_check(
        domains={"hassio", "nordpool", "mqtt", "zaptec"},
        states={"sensor.energywizard_kort": "billigt", "weather.home": "sunny",
                "climate.pump": "heat"},
        supervisor=True,
    )
    assert summary(list(rows.values()))["state"] == "ready"
    assert rows["supervisor"]["ok"] is True
    assert "ingen token" in rows["supervisor"]["detail"]
    assert rows["equipment"]["ok"] is True


def test_fresh_house_missing_motor_is_action_not_fake_ready():
    rows = rows_by_check(domains=set(), states={}, supervisor=True)
    assert rows["energywizard_running"]["ok"] is False
    assert "tillägg" in rows["energywizard_running"]["action"]
    assert summary(list(rows.values()))["state"] == "action_needed"


def test_unavailable_motor_is_unknown_not_missing_or_ok():
    rows = rows_by_check(
        domains={"hassio"},
        states={"sensor.energywizard_kort": "unavailable"},
        supervisor=True,
    )
    assert rows["energywizard_running"]["ok"] is None
    assert summary(list(rows.values()))["state"] == "action_needed"


def test_docker_path_token_only_local_never_cloud():
    rows = rows_by_check(domains=set(), states={}, supervisor=False)
    action = rows["supervisor"]["action"]
    assert "lokalt i EnergyWizard" in action
    assert "aldrig till något moln" in action


def test_optional_rows_never_block():
    rows = rows_by_check(
        domains=set(),
        states={"sensor.energywizard_kort": "dyrt"},
        supervisor=None,
    )
    # Priser/väder/MQTT/utrustning okända — men motorn kör, så redo.
    assert summary(list(rows.values()))["state"] == "ready"
    assert rows["mqtt"]["ok"] is None
    assert rows["prices"]["ok"] is None
