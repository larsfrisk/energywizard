"""Tests for Stage B bounded, capability-aware battery command recovery (#256)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "smartbox"))

import battery_commands as bc  # noqa: E402
import battery_recovery as br  # noqa: E402


def _failed(
    cmd_id="cmd-1",
    sess_id="sess-1",
    driver_kind="ferroamp_modbus",
    intent="charge",
    power_w=2000.0,
    reason="measured_response_outside_tolerance",
    at=1000.0,
):
    return {
        "command_id": cmd_id,
        "session_id": sess_id,
        "driver_kind": driver_kind,
        "intent": intent,
        "requested_w": power_w,
        "state": "failed",
        "reason": reason,
        "sent_at": at - 120.0,
        "at": at,
    }


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("EW_BATTERY_RECOVERY", raising=False)
    rc = br.RecoveryCoordinator()
    assert rc.evaluate(_failed(), frozenset({"charge", "auto"}), 1100.0) is None


def test_never_retries_on_settling_or_stale_telemetry():
    rc = br.RecoveryCoordinator()
    for reason in ("settling", "fresh_post_send_measurement_unavailable", "autonomous_or_soc_limited", "shadow_mode_no_physical_command"):
        ev = {**_failed(reason=reason), "state": "unconfirmed"}
        assert rc.evaluate(ev, frozenset({"charge", "auto"}), 1200.0, enabled=True) is None


def test_delayed_response_with_tracker_does_not_retry():
    events = []
    tr = bc.Tracker(events.append, settle_s=120, fresh_s=90)
    rc = br.RecoveryCoordinator()
    cid = tr.begin("charge", 2000, 100.0, driver_kind="ferroamp_modbus")
    tr.sent(cid, True, 101.0)
    # Power hasn't ramped yet, still within 120s settle window -> unconfirmed/settling -> no retry
    tr.observe(cid, {"power_w": 0.0, "power_sample_at": 130.0}, 131.0)
    assert tr.last_event["state"] == "unconfirmed"
    assert rc.evaluate(tr.last_event, frozenset({"charge", "auto"}), 131.0, enabled=True) is None


def test_ferroamp_wrong_direction_retries_bounded_then_falls_back_to_auto():
    rc = br.RecoveryCoordinator()
    supported = frozenset({"charge", "discharge", "hold", "auto"})
    ev = _failed(driver_kind="ferroamp_modbus", intent="charge", power_w=2000.0, at=1000.0)

    # Cooldown respected before first retry (sent_at=880, at=1000 -> wait 60s from last_attempt or 1000)
    # Here sent_at=880 so 1000 - 880 = 120 >= 60 -> retry 1 allowed immediately at 1000
    r1 = rc.evaluate(ev, supported, 1000.0, enabled=True)
    assert r1 == {"action": "retry", "command_id": "cmd-1", "intent": "charge", "power_w": 2000.0, "attempt": 1}

    # Too soon for retry 2
    assert rc.evaluate(ev, supported, 1030.0, enabled=True) is None

    # After 60s cooldown -> retry 2
    r2 = rc.evaluate(ev, supported, 1061.0, enabled=True)
    assert r2 == {"action": "retry", "command_id": "cmd-1", "intent": "charge", "power_w": 2000.0, "attempt": 2}

    # Budget exhausted (max_retries=2) -> single fallback to auto
    fb = rc.evaluate(ev, supported, 1130.0, enabled=True)
    assert fb == {"action": "fallback", "command_id": "cmd-1", "intent": "auto", "power_w": None, "reason": "measured_response_outside_tolerance"}

    # Subsequent evaluations do nothing once exhausted
    assert rc.evaluate(ev, supported, 1200.0, enabled=True) is None


def test_generic_ha_does_not_retry_measured_outside_tolerance_and_skips_unsupported_fallback():
    rc = br.RecoveryCoordinator()
    ev = _failed(driver_kind="generic_ha", intent="charge", reason="measured_response_outside_tolerance", at=1000.0)
    # No auto in supported_intents -> never assumes universal HOLD or auto fallback
    assert rc.evaluate(ev, frozenset({"charge", "discharge"}), 1000.0, enabled=True) is None

    # With auto supported -> falls back directly without retrying blind write
    rc2 = br.RecoveryCoordinator()
    fb = rc2.evaluate(ev, frozenset({"charge", "auto"}), 1000.0, enabled=True)
    assert fb["action"] == "fallback" and fb["intent"] == "auto"


def test_ftw_and_unknown_have_no_automatic_recovery():
    for kind in ("ftw", "none", "unknown"):
        rc = br.RecoveryCoordinator()
        ev = _failed(driver_kind=kind, reason="transport_not_confirmed", at=1000.0)
        assert rc.evaluate(ev, frozenset({"charge", "auto"}), 1200.0, enabled=True) is None


def test_supersession_and_restart_cancel_old_retries():
    rc = br.RecoveryCoordinator()
    supported = frozenset({"charge", "auto"})
    ev1 = _failed(cmd_id="cmd-1", sess_id="sess-1", at=1000.0)
    assert rc.evaluate(ev1, supported, 1000.0, enabled=True)["attempt"] == 1

    # Superseded cancels cmd-1
    sup = {**ev1, "state": "superseded", "reason": "new_decision", "at": 1010.0}
    assert rc.evaluate(sup, supported, 1010.0, enabled=True) is None
    assert rc.evaluate(ev1, supported, 1100.0, enabled=True) is None

    # New decision (cmd-2) or process restart (sess-2) resets cleanly
    ev2 = _failed(cmd_id="cmd-2", sess_id="sess-2", at=1200.0)
    r = rc.evaluate(ev2, supported, 1200.0, enabled=True)
    assert r["command_id"] == "cmd-2" and r["attempt"] == 1
