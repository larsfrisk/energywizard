"""Bounded, driver-specific battery command recovery — Stage B of #256.

Disabled by default (opt-in via EW_BATTERY_RECOVERY=1) until the target
hardware path has been validated. Never assumes a universal HOLD command,
never retries while telemetry is settling/stale/unconfirmed, and cancels
immediately when a newer decision supersedes the command or the process restarts.
"""
from dataclasses import dataclass
import os
from typing import FrozenSet, Optional, Tuple


@dataclass(frozen=True)
class RecoveryPolicy:
    max_retries: int
    cooldown_s: float
    retry_on: Tuple[str, ...]
    fallback_intent: Optional[str]


_POLICIES = {
    "ferroamp_modbus": RecoveryPolicy(
        max_retries=2,
        cooldown_s=60.0,
        retry_on=("transport_not_confirmed", "measured_response_outside_tolerance",
                  "measured_wrong_direction", "measured_insufficient_response",
                  "measured_excessive_response"),
        fallback_intent="auto",
    ),
    "ferroamp_mqtt": RecoveryPolicy(
        max_retries=2,
        cooldown_s=60.0,
        retry_on=("transport_not_confirmed", "measured_response_outside_tolerance",
                  "measured_wrong_direction", "measured_insufficient_response",
                  "measured_excessive_response"),
        fallback_intent="auto",
    ),
    "generic_ha": RecoveryPolicy(
        max_retries=1,
        cooldown_s=90.0,
        retry_on=("transport_not_confirmed",),
        fallback_intent="auto",
    ),
    "ftw": RecoveryPolicy(
        max_retries=0,
        cooldown_s=0.0,
        retry_on=(),
        fallback_intent=None,
    ),
    "none": RecoveryPolicy(
        max_retries=0,
        cooldown_s=0.0,
        retry_on=(),
        fallback_intent=None,
    ),
    "unknown": RecoveryPolicy(
        max_retries=0,
        cooldown_s=0.0,
        retry_on=(),
        fallback_intent=None,
    ),
}


def policy_for(driver_kind: str) -> RecoveryPolicy:
    return _POLICIES.get(driver_kind, _POLICIES["unknown"])


def recovery_enabled() -> bool:
    return os.environ.get("EW_BATTERY_RECOVERY", "0") == "1"


class RecoveryCoordinator:
    """Tracks per-command retry budget and capability-aware fallback."""

    def __init__(self):
        self.command_id: Optional[str] = None
        self.session_id: Optional[str] = None
        self.attempts: int = 0
        self.last_attempt_at: Optional[float] = None
        self.fallback_done: bool = False
        self.exhausted: bool = False
        self.cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True

    def _reset_for(self, command_id: str, session_id: Optional[str]) -> None:
        self.command_id = command_id
        self.session_id = session_id
        self.attempts = 0
        self.last_attempt_at = None
        self.fallback_done = False
        self.exhausted = False
        self.cancelled = False

    def evaluate(
        self,
        event: Optional[dict],
        supported_intents: FrozenSet[str],
        now: float,
        enabled: Optional[bool] = None,
    ) -> Optional[dict]:
        """Return None, or {'action': 'retry'|'fallback', 'intent': str, 'power_w': float|None, ...}."""
        if enabled is None:
            enabled = recovery_enabled()
        if not enabled or not isinstance(event, dict):
            return None

        cmd_id = event.get("command_id")
        sess_id = event.get("session_id")
        state = event.get("state")
        reason = event.get("reason") or ""

        if not cmd_id:
            return None

        if cmd_id != self.command_id or sess_id != self.session_id:
            self._reset_for(cmd_id, sess_id)

        if state == "superseded":
            self.cancel()
            return None

        # Never retry while settling, missing/stale telemetry, shadow mode, or SOC-limited.
        if state != "failed" or self.cancelled or self.exhausted:
            return None

        policy = policy_for(event.get("driver_kind") or "unknown")
        intent = event.get("intent")
        power_w = event.get("requested_w")

        # Do not retry if the failure reason is not in this driver's retryable set.
        if reason in policy.retry_on and self.attempts < policy.max_retries:
            ref_t = self.last_attempt_at if self.last_attempt_at is not None else (event.get("sent_at") or event.get("at") or now)
            if now - float(ref_t) < policy.cooldown_s:
                return None
            self.attempts += 1
            self.last_attempt_at = now
            return {
                "action": "retry",
                "command_id": cmd_id,
                "intent": intent,
                "power_w": power_w,
                "attempt": self.attempts,
            }

        # Retries exhausted or non-retryable failure -> capability-aware fallback if available.
        fb = policy.fallback_intent
        if fb and not self.fallback_done and fb in supported_intents and intent != fb:
            self.fallback_done = True
            self.exhausted = True
            return {
                "action": "fallback",
                "command_id": cmd_id,
                "intent": fb,
                "power_w": None,
                "reason": reason,
            }

        self.exhausted = True
        return None
