"""Gait phase and centre-of-pressure estimates from the existing 3 FSR channels and 6-axis IMU.

The phase rule follows the same idea as a simple centre-of-pressure walk cycle
(initial contact, foot flat, mid-stance, heel lift, toe-off, swing). It is an
educational estimate for this laptop simulation. It is not a force-plate
measurement and it does not add sensors.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
import pandas as pd

PHASE_NAMES = (
    "Initial Contact",
    "Foot Flat",
    "Mid-Stance",
    "Heel Lift",
    "Toe Off",
    "Swing",
)

# Sum of heel + mid-foot + toe below this is treated as swing (foot off the ground).
_SWING_TOTAL_KPA = 30.0
# Loaded-foot centre of pressure past these values is a heel-ward or toe-ward shift.
# The ratio is (toe - heel) / (heel + mid + toe + 10), from -1 at the heel to +1 at the toe.
_COP_HEEL = -0.12
_COP_TOE = 0.12
# Mean gyroscope magnitude above this is called elevated. Normal walking stays below it.
_GYRO_ELEVATED = 1.15


def longitudinal_cop(heel: float, mid: float, toe: float) -> float:
    """Signed centre of pressure. Negative is toward the heel, positive toward the toe."""
    return float((toe - heel) / (heel + mid + toe + 10.0))


def classify_phase(heel: float, mid: float, toe: float) -> str:
    """Label one sample from heel, mid-foot, and toe pressure only."""
    total = float(heel + mid + toe)
    if total < _SWING_TOTAL_KPA:
        return "Swing"

    cop = longitudinal_cop(heel, mid, toe)
    heel_leads = heel >= mid and heel >= toe
    toe_leads = toe >= heel and toe >= mid

    if heel_leads and cop <= -0.25 and toe < max(20.0, 0.45 * heel):
        return "Initial Contact"
    if cop < -0.05 and mid >= 0.35 * max(heel, 1.0) and toe < max(heel, mid):
        return "Foot Flat"
    if toe_leads and cop >= 0.25 and heel < max(25.0, 0.45 * toe):
        return "Toe Off"
    if cop >= 0.08 and toe >= heel:
        return "Heel Lift"
    return "Mid-Stance"


def analyse_gait(
    window_df: pd.DataFrame,
    sampling_hz: int = 20,
    history_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Summarise the decision window, using a longer buffer only for heel-strike rate."""
    if window_df is None or window_df.empty or "heel" not in window_df.columns:
        return _empty_summary()

    hz = max(1, int(sampling_hz))
    labels, cop, loaded, gyro_mean = _frame_arrays(window_df)
    dominant = _dominant_phase(labels)
    current = labels[-1] if labels else "Swing"
    loaded_cop = cop[loaded] if np.any(loaded) else np.array([], dtype=float)
    if loaded_cop.size:
        cop_mean = float(np.mean(loaded_cop))
        cop_shift = float(np.std(loaded_cop) + abs(cop_mean) * 0.25)
        direction = _cop_direction(cop_mean)
    else:
        cop_mean = 0.0
        cop_shift = 0.0
        direction = "undefined"

    window_strikes, window_toe_offs = _events(labels)
    rate_frame = history_df if history_df is not None and not history_df.empty else window_df
    rate_labels, _, _, _ = _frame_arrays(rate_frame)
    rate_strikes, _rate_toe_offs = _events(rate_labels)
    cadence = _cadence(rate_strikes, hz)
    gyro_elevated = bool(gyro_mean >= _GYRO_ELEVATED)

    sentence = _sentence(
        dominant=dominant,
        direction=direction,
        cop_mean=cop_mean,
        cop_shift=cop_shift,
        heel_strikes=len(rate_strikes),
        cadence=cadence,
        gyro_elevated=gyro_elevated,
    )
    return {
        "dominant_phase": dominant,
        "current_phase": current,
        "cop_mean": round(cop_mean, 4),
        "cop_shift": round(cop_shift, 4),
        "cop_direction": direction,
        "cop_label": _cop_label(direction, cop_mean),
        "heel_strikes": len(window_strikes),
        "toe_offs": len(window_toe_offs),
        "cadence_per_min": None if cadence is None else round(cadence, 1),
        "gyro_elevated": gyro_elevated,
        "sentence": sentence,
    }


def prepare_gait(
    prediction: dict[str, Any],
    window_df: pd.DataFrame,
    sampling_hz: int,
    history_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Attach the gait summary to a prediction. This does not change model features."""
    summary = analyse_gait(window_df, sampling_hz=sampling_hz, history_df=history_df)
    prediction["gait"] = summary
    return summary


def annotate_decision(decision: Any, prediction: dict[str, Any] | None) -> None:
    """Append the gait sentence to the stored explanation without changing the alarm gates."""
    gait = (prediction or {}).get("gait") or {}
    sentence = str(gait.get("sentence") or "").strip()
    if sentence and sentence not in decision.explanation:
        decision.explanation = f"{decision.explanation} {sentence}"


def _empty_summary() -> dict[str, Any]:
    return {
        "dominant_phase": "Swing",
        "current_phase": "Swing",
        "cop_mean": 0.0,
        "cop_shift": 0.0,
        "cop_direction": "undefined",
        "cop_label": "Not estimated",
        "heel_strikes": 0,
        "toe_offs": 0,
        "cadence_per_min": None,
        "gyro_elevated": False,
        "sentence": "",
    }


def _frame_arrays(df: pd.DataFrame) -> tuple[list[str], np.ndarray, np.ndarray, float]:
    heel = df["heel"].to_numpy(dtype=float)
    mid = df["mid"].to_numpy(dtype=float)
    toe = df["toe"].to_numpy(dtype=float)
    total = heel + mid + toe
    cop = (toe - heel) / (total + 10.0)
    labels = [classify_phase(float(h), float(m), float(t)) for h, m, t in zip(heel, mid, toe)]
    loaded = total >= _SWING_TOTAL_KPA
    if {"gx", "gy", "gz"}.issubset(df.columns):
        gyro = np.sqrt(
            df["gx"].to_numpy(dtype=float) ** 2
            + df["gy"].to_numpy(dtype=float) ** 2
            + df["gz"].to_numpy(dtype=float) ** 2
        )
        gyro_mean = float(np.mean(gyro)) if gyro.size else 0.0
    else:
        gyro_mean = 0.0
    return labels, cop, loaded, gyro_mean


def _dominant_phase(labels: list[str]) -> str:
    counts = Counter(labels)
    if not counts:
        return "Swing"
    stance = {name: count for name, count in counts.items() if name != "Swing"}
    swing = counts.get("Swing", 0)
    if stance and (sum(stance.values()) >= swing or max(stance.values()) >= 3):
        return max(stance.items(), key=lambda item: item[1])[0]
    return counts.most_common(1)[0][0]


def _events(labels: list[str]) -> tuple[list[int], list[int]]:
    strikes: list[int] = []
    toe_offs: list[int] = []
    for index in range(1, len(labels)):
        if labels[index] == "Initial Contact" and labels[index - 1] == "Swing":
            strikes.append(index)
        if labels[index] == "Swing" and labels[index - 1] in ("Toe Off", "Heel Lift"):
            toe_offs.append(index)
    return strikes, toe_offs


def _cadence(strike_indexes: list[int], sampling_hz: int) -> float | None:
    if len(strike_indexes) < 2:
        return None
    intervals = [
        (strike_indexes[index] - strike_indexes[index - 1]) / float(sampling_hz)
        for index in range(1, len(strike_indexes))
    ]
    intervals = [gap for gap in intervals if gap >= 0.4]
    if not intervals:
        return None
    return 60.0 / (sum(intervals) / len(intervals))


def _cop_direction(cop_mean: float) -> str:
    if cop_mean <= _COP_HEEL:
        return "toward the heel"
    if cop_mean >= _COP_TOE:
        return "toward the toe"
    return "near the mid-foot"


def _cop_label(direction: str, cop_mean: float) -> str:
    if direction == "undefined":
        return "Off the ground"
    if direction == "toward the heel":
        return f"Toward the heel ({cop_mean:+.2f})"
    if direction == "toward the toe":
        return f"Toward the toe ({cop_mean:+.2f})"
    return f"Near the mid-foot ({cop_mean:+.2f})"


def _sentence(
    *,
    dominant: str,
    direction: str,
    cop_mean: float,
    cop_shift: float,
    heel_strikes: int,
    cadence: float | None,
    gyro_elevated: bool,
) -> str:
    parts = [f"Gait phase is {dominant}."]
    if direction == "undefined":
        parts.append("Centre of pressure is not estimated because the foot is off the ground.")
    else:
        if direction == "toward the toe":
            moved = "shifted toward the toe"
        elif direction == "toward the heel":
            moved = "shifted toward the heel"
        elif cop_shift >= 0.40:
            moved = "travelled along the foot and averaged near the mid-foot"
        else:
            moved = "stayed near the mid-foot"
        parts.append(
            f"Centre of pressure {moved} (mean {cop_mean:+.2f}, shift index {cop_shift:.2f})."
        )
    if heel_strikes == 0 and dominant in ("Toe Off", "Heel Lift", "Foot Flat"):
        parts.append("No heel strike was detected while the foot stayed loaded.")
    elif cadence is not None:
        parts.append(f"Heel-strike rate on this foot is about {cadence:.0f} per minute.")
    if gyro_elevated:
        parts.append("The gyroscope is elevated during this phase.")
    return " ".join(parts)
