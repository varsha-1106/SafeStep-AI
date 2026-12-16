"""Alert generation, cooldown deduplication, SQLite persistence, and vibration command prep."""

from __future__ import annotations

import time
from typing import Any

import config
from database.database import DatabaseManager
from modules.hardware_serial import ESP32SerialClient, format_vibration_command
from modules.risk_engine import RiskDecision


class AlertManager:
    """Coordinates hazard alert creation, cooldown deduplication, and haptic command output."""

    def __init__(self, db: DatabaseManager, cooldown_seconds: float = config.ALERT_COOLDOWN_SECONDS) -> None:
        self.db = db
        self.cooldown_seconds = float(cooldown_seconds)
        self._last_alert_ts_by_user: dict[int, float] = {}
        self.last_simulated_vibration: dict[str, Any] | None = None

    def trigger_alert_if_confirmed(
        self,
        user_id: int,
        source_mode: str,
        decision: RiskDecision,
        sensor_snapshot: dict[str, float],
        serial_client: ESP32SerialClient | None = None,
        notes: str = "",
        bypass_cooldown: bool = False,
    ) -> dict[str, Any] | None:
        """Persist an alert event and prepare/dispatch vibration command when risk is confirmed."""
        if not decision.should_trigger_alert or decision.decision_status != "RISK CONFIRMED":
            return None

        uid = int(user_id)
        now_mono = time.monotonic()
        last_ts = self._last_alert_ts_by_user.get(uid, 0.0)
        if not bypass_cooldown and (now_mono - last_ts) < self.cooldown_seconds:
            return None

        severity = "CRITICAL" if decision.risk_score >= 82.0 else "HIGH"
        duration_ms = 550 if severity == "CRITICAL" else 350
        pattern = "RAPID_TRIPLE" if severity == "CRITICAL" else "DOUBLE_PULSE"
        pwm = 240 if severity == "CRITICAL" else 190

        cmd_payload = format_vibration_command(intensity=pwm, duration_ms=duration_ms, pattern=pattern)
        tx_status = "Prepared (Simulation Mode — no physical motor actuated)"
        if source_mode == "HARDWARE" and serial_client is not None:
            sent, tx_msg, cmd_payload = serial_client.send_vibration_command(
                intensity=pwm, duration_ms=duration_ms, pattern=pattern
            )
            tx_status = tx_msg if sent else f"Not sent: {tx_msg}"

        alert_id = self.db.insert_alert(
            user_id=uid,
            source_mode=source_mode,
            severity=severity,
            risk_score=decision.risk_score,
            confidence=decision.confidence_pct,
            decision_status=decision.decision_status,
            sensor_snapshot=sensor_snapshot,
            vibration_command=cmd_payload,
            vibration_duration_ms=duration_ms,
            notes=notes or decision.explanation,
        )
        self._last_alert_ts_by_user[uid] = now_mono

        return {
            "alert_id": alert_id,
            "user_id": uid,
            "severity": severity,
            "risk_score": decision.risk_score,
            "confidence": decision.confidence_pct,
            "vibration_command": cmd_payload,
            "duration_ms": duration_ms,
            "tx_status": tx_status,
        }

    def simulate_vibration_test(
        self,
        intensity: int = 200,
        duration_ms: int = 400,
        pattern: str = "DOUBLE_PULSE",
    ) -> dict[str, Any]:
        """Software-only demonstration of the haptic warning payload (never claims hardware actuation)."""
        payload = format_vibration_command(intensity=intensity, duration_ms=duration_ms, pattern=pattern)
        result = {
            "simulated_only": True,
            "command_json": payload,
            "intensity_pwm": int(intensity),
            "duration_ms": int(duration_ms),
            "pattern": pattern,
            "message": (
                "Software simulation executed: haptic command packet generated and queued. "
                "No physical vibration motor is connected or actuated."
            ),
        }
        self.last_simulated_vibration = result
        return result

    def cooldown_remaining(self, user_id: int) -> float:
        """Seconds left before another alarm can be raised for this user."""
        last_ts = self._last_alert_ts_by_user.get(int(user_id), 0.0)
        if last_ts <= 0.0:
            return 0.0
        return max(0.0, self.cooldown_seconds - (time.monotonic() - last_ts))
