"""Uncertainty-based slip-risk decision engine with consecutive-window confirmation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import config


@dataclass
class RiskDecision:
    decision_status: str          # "NORMAL", "UNCERTAIN", "RISK CONFIRMED"
    indicator_color: str          # "GREEN", "AMBER", "RED"
    risk_score: float             # 0.0 - 100.0
    confidence_pct: float         # 0.0 - 100.0
    normal_prob: float
    risk_prob: float
    consecutive_count: int
    required_consecutive: int
    explanation: str
    should_trigger_alert: bool


class RiskDecisionEngine:
    """Evaluates AI class probabilities with confidence gating and temporal confirmation."""

    def __init__(
        self,
        confidence_threshold: float = config.DEFAULT_CONFIDENCE_THRESHOLD,
        risk_threshold: float = config.DEFAULT_RISK_THRESHOLD,
        required_consecutive: int = config.DEFAULT_CONSECUTIVE_WINDOWS,
    ) -> None:
        self.confidence_threshold = float(confidence_threshold)
        self.risk_threshold = float(risk_threshold)
        self.required_consecutive = max(1, int(required_consecutive))
        self._consecutive_by_user: dict[int, int] = {}

    def configure(
        self,
        confidence_threshold: float | None = None,
        risk_threshold: float | None = None,
        required_consecutive: int | None = None,
    ) -> None:
        if confidence_threshold is not None:
            self.confidence_threshold = float(min(0.99, max(0.50, confidence_threshold)))
        if risk_threshold is not None:
            self.risk_threshold = float(min(0.95, max(0.30, risk_threshold)))
        if required_consecutive is not None:
            self.required_consecutive = max(1, min(10, int(required_consecutive)))

    def reset_user_counter(self, user_id: int) -> None:
        self._consecutive_by_user[int(user_id)] = 0

    def get_consecutive_count(self, user_id: int) -> int:
        return self._consecutive_by_user.get(int(user_id), 0)

    def evaluate(self, user_id: int, prediction: dict[str, Any]) -> RiskDecision:
        uid = int(user_id)
        normal_prob = float(prediction["normal_prob"])
        risk_prob = float(prediction["risk_prob"])
        confidence = float(prediction["confidence"])

        risk_score = round(risk_prob * 100.0, 1)
        confidence_pct = round(confidence * 100.0, 1)

        prev_streak = self._consecutive_by_user.get(uid, 0)

        # Case 1: Model confidence is below the configured certainty gate
        if confidence < self.confidence_threshold:
            # Decay streak slightly rather than escalating unconfident readings
            new_streak = max(0, prev_streak - 1)
            self._consecutive_by_user[uid] = new_streak
            return RiskDecision(
                decision_status="UNCERTAIN",
                indicator_color="AMBER",
                risk_score=risk_score,
                confidence_pct=confidence_pct,
                normal_prob=normal_prob,
                risk_prob=risk_prob,
                consecutive_count=new_streak,
                required_consecutive=self.required_consecutive,
                explanation=(
                    f"Model confidence ({confidence_pct:.1f}%) is below the configured "
                    f"{self.confidence_threshold * 100:.0f}% threshold. No slip-risk alert generated."
                ),
                should_trigger_alert=False,
            )

        # Case 2: Confident abnormal/slip-risk gait pattern
        if risk_prob >= self.risk_threshold:
            new_streak = prev_streak + 1
            self._consecutive_by_user[uid] = new_streak
            if new_streak >= self.required_consecutive:
                return RiskDecision(
                    decision_status="RISK CONFIRMED",
                    indicator_color="RED",
                    risk_score=risk_score,
                    confidence_pct=confidence_pct,
                    normal_prob=normal_prob,
                    risk_prob=risk_prob,
                    consecutive_count=new_streak,
                    required_consecutive=self.required_consecutive,
                    explanation=(
                        f"Risk probability ({risk_score:.1f}%) and confidence ({confidence_pct:.1f}%) "
                        f"sustained across {new_streak}/{self.required_consecutive} consecutive windows. "
                        f"Prepared haptic warning command."
                    ),
                    should_trigger_alert=True,
                )
            return RiskDecision(
                decision_status="UNCERTAIN",
                indicator_color="AMBER",
                risk_score=risk_score,
                confidence_pct=confidence_pct,
                normal_prob=normal_prob,
                risk_prob=risk_prob,
                consecutive_count=new_streak,
                required_consecutive=self.required_consecutive,
                explanation=(
                    f"Elevated slip-risk score ({risk_score:.1f}%) detected; awaiting consecutive "
                    f"confirmation ({new_streak}/{self.required_consecutive} windows) before alerting."
                ),
                should_trigger_alert=False,
            )

        # Case 3: Confident normal walking
        self._consecutive_by_user[uid] = 0
        return RiskDecision(
            decision_status="NORMAL",
            indicator_color="GREEN",
            risk_score=risk_score,
            confidence_pct=confidence_pct,
            normal_prob=normal_prob,
            risk_prob=risk_prob,
            consecutive_count=0,
            required_consecutive=self.required_consecutive,
            explanation=(
                f"Model confidently classifies gait as Normal Walking ({confidence_pct:.1f}% confidence)."
            ),
            should_trigger_alert=False,
        )
