"""Sensor data validation, cleaning, normalization, and windowing."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

import config

REQUIRED_SENSOR_KEYS = ("heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz")


def validate_sensor_sample(sample: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    """Validate and coerce a single sensor reading dictionary."""
    if not isinstance(sample, dict):
        return False, "Sample payload is not a JSON object.", {}

    cleaned: dict[str, Any] = {
        "timestamp": str(sample.get("timestamp", "")),
        "source_mode": str(sample.get("source_mode", "SIMULATION")),
        "is_simulated": bool(sample.get("is_simulated", sample.get("source_mode", "SIMULATION") == "SIMULATION")),
        "scenario": str(sample.get("scenario", "Unknown")),
    }

    for key in REQUIRED_SENSOR_KEYS:
        if key not in sample:
            return False, f"Missing required sensor field: '{key}'.", {}
        try:
            val = float(sample[key])
        except (TypeError, ValueError):
            return False, f"Non-numeric value for '{key}': {sample[key]!r}.", {}
        if not np.isfinite(val):
            return False, f"Non-finite value for '{key}': {val}.", {}

        if key in ("heel", "mid", "toe"):
            val = float(np.clip(val, 0.0, config.FSR_MAX_KPA * 1.5))
        elif key in ("ax", "ay", "az"):
            val = float(np.clip(val, -80.0, 80.0))
        elif key in ("gx", "gy", "gz"):
            val = float(np.clip(val, -35.0, 35.0))
        cleaned[key] = val

    return True, "OK", cleaned


def preprocess_window(samples: list[dict[str, Any]]) -> pd.DataFrame:
    """Convert a list of raw sensor dictionaries into a clean, enriched DataFrame.

    Adds normalized pressure columns (`heel_norm`, `mid_norm`, `toe_norm`),
    total pressure (`pressure_total`), and vector magnitudes (`accel_mag`, `gyro_mag`).
    """
    if not samples:
        return pd.DataFrame()

    valid_rows: list[dict[str, Any]] = []
    for item in samples:
        ok, _, cleaned = validate_sensor_sample(item)
        if ok:
            valid_rows.append(cleaned)

    if not valid_rows:
        return pd.DataFrame()

    df = pd.DataFrame(valid_rows)
    for col in ("heel", "mid", "toe"):
        df[f"{col}_norm"] = (df[col] / config.FSR_MAX_KPA).clip(0.0, 1.0)

    df["pressure_total"] = df["heel"] + df["mid"] + df["toe"]
    df["pressure_avg"] = df["pressure_total"] / 3.0
    df["accel_mag"] = np.sqrt(df["ax"] ** 2 + df["ay"] ** 2 + df["az"] ** 2)
    df["gyro_mag"] = np.sqrt(df["gx"] ** 2 + df["gy"] ** 2 + df["gz"] ** 2)
    return df
