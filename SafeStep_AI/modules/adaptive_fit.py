"""AdaptiveFit digital footwear sizing and mechanical adjustment management module.

Note: Software digital representation of the planned mechanical sliding/locking sole
mechanism. Does not claim to physically expand or actuate footwear hardware.
"""

from __future__ import annotations

from typing import Any

import config
from database.database import DatabaseManager


FIT_PREFERENCES = [
    "Snug Stability",
    "Balanced Support",
    "Relaxed Comfort",
]


def recommend_adjustment_state(
    foot_length_mm: float,
    foot_width_mm: float,
    shoe_size_eu: float,
    fit_preference: str = "Balanced Support",
) -> dict[str, Any]:
    """Compute recommended mechanical adjustment state (Small/Medium/Large) from dimensions."""
    # Baseline EU shoe internal length approximation: ~ (EU * 6.67) - 10 mm
    nominal_length_mm = (float(shoe_size_eu) * 6.67) - 10.0
    nominal_width_mm = 86.0 + (float(shoe_size_eu) - 36.0) * 1.9

    length_delta = float(foot_length_mm) - nominal_length_mm
    width_delta = float(foot_width_mm) - nominal_width_mm

    pref_bias = 0.0
    if fit_preference == "Snug Stability":
        pref_bias = -2.0
    elif fit_preference == "Relaxed Comfort":
        pref_bias = 2.5

    composite_score = (length_delta * 0.65) + (width_delta * 0.85) + pref_bias

    if composite_score <= -3.5:
        recommended = "Small"
        rationale = "Foot profile is narrower/shorter than baseline shoe cavity or Snug Stability is preferred."
    elif composite_score >= 3.5:
        recommended = "Large"
        rationale = "Foot profile exceeds nominal sole cavity or Relaxed Comfort allowance is requested."
    else:
        recommended = "Medium"
        rationale = "Foot dimensions align cleanly with nominal baseline footwear geometry."

    spec = config.ADAPTIVE_FIT_STATES[recommended]
    return {
        "recommended_state": recommended,
        "lock_notch": spec["lock_notch"],
        "length_offset_mm": spec["length_offset_mm"],
        "width_offset_mm": spec["width_offset_mm"],
        "length_delta_mm": round(length_delta, 1),
        "width_delta_mm": round(width_delta, 1),
        "rationale": rationale,
    }


def apply_fit_configuration(
    db: DatabaseManager,
    user_id: int,
    foot_length_mm: float,
    foot_width_mm: float,
    shoe_size_eu: float,
    selected_state: str,
    fit_preference: str,
    notes: str = "",
) -> dict[str, Any]:
    """Validate and persist a mechanical adjustment configuration record."""
    if selected_state not in config.ADAPTIVE_FIT_STATES:
        raise ValueError(f"Invalid fit state '{selected_state}'. Choose Small, Medium, or Large.")

    rec = recommend_adjustment_state(
        foot_length_mm=foot_length_mm,
        foot_width_mm=foot_width_mm,
        shoe_size_eu=shoe_size_eu,
        fit_preference=fit_preference,
    )
    spec = config.ADAPTIVE_FIT_STATES[selected_state]

    # Update preference + dimensions + fit state
    user = db.get_user(user_id)
    if user is None:
        raise ValueError(f"User ID {user_id} not found.")

    db.update_user(
        user_id=user_id,
        name=user["name"],
        age=user["age"],
        foot_length_mm=foot_length_mm,
        foot_width_mm=foot_width_mm,
        shoe_size_eu=shoe_size_eu,
        fit_preference=fit_preference,
    )
    record_id = db.record_fit_configuration(
        user_id=user_id,
        foot_length_mm=foot_length_mm,
        foot_width_mm=foot_width_mm,
        shoe_size_eu=shoe_size_eu,
        adjustment_state=selected_state,
        recommended_state=rec["recommended_state"],
        lock_notch=spec["lock_notch"],
        notes=notes or f"Configured {selected_state} ({spec['lock_notch']})",
    )

    return {
        "record_id": record_id,
        "selected_state": selected_state,
        "recommended_state": rec["recommended_state"],
        "lock_notch": spec["lock_notch"],
        "effective_length_mm": round(foot_length_mm + spec["length_offset_mm"], 1),
        "effective_width_mm": round(foot_width_mm + spec["width_offset_mm"], 1),
    }
