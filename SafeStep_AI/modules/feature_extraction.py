"""Consistent gait feature extraction and personalized z-score normalization."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

import config

PERSONALIZED_SOURCE_FEATURES = [
    ("z_pressure_mean", "pressure_mean"),
    ("z_pressure_std", "pressure_std"),
    ("z_heel_to_toe_ratio", "heel_to_toe_ratio"),
    ("z_cop_shift", "cop_shift"),
    ("z_accel_mag_mean", "accel_mag_mean"),
    ("z_accel_mag_std", "accel_mag_std"),
    ("z_gyro_mag_mean", "gyro_mag_mean"),
    ("z_jerk_rms", "jerk_rms"),
]


def extract_base_features(df: pd.DataFrame, sampling_hz: int = config.DEFAULT_SIMULATION_HZ) -> dict[str, float]:
    """Extract biomechanical pressure and IMU features from a preprocessed window."""
    if df.empty:
        raise ValueError("Cannot extract features from an empty sensor window.")

    heel = df["heel"].to_numpy(dtype=float)
    mid = df["mid"].to_numpy(dtype=float)
    toe = df["toe"].to_numpy(dtype=float)
    total_p = heel + mid + toe

    heel_mean = float(np.mean(heel))
    mid_mean = float(np.mean(mid))
    toe_mean = float(np.mean(toe))

    # Window-level composite plantar pressure across the 3 FSR channels
    avg_channel_pressure = total_p / 3.0
    pressure_mean = float(np.mean(avg_channel_pressure))
    pressure_std = float(np.std(avg_channel_pressure))
    pressure_max = float(np.max(np.concatenate([heel, mid, toe])))
    pressure_rms = float(np.sqrt(np.mean(avg_channel_pressure ** 2)))

    heel_to_toe_ratio = float(np.clip(heel_mean / (toe_mean + 5.0), 0.0, 20.0))

    sum_means = heel_mean + mid_mean + toe_mean
    if sum_means > config.EPSILON:
        heel_share = float(heel_mean / sum_means)
        mid_share = float(mid_mean / sum_means)
        toe_share = float(toe_mean / sum_means)
    else:
        heel_share = mid_share = toe_share = 1.0 / 3.0

    # Centre-of-pressure longitudinal shift approximation: std of (-heel + toe) / total_p
    cop_series = (-heel + toe) / (total_p + 10.0)
    cop_shift = float(np.std(cop_series) + abs(float(np.mean(cop_series))) * 0.25)

    if "accel_mag" in df.columns:
        accel_mag = df["accel_mag"].to_numpy(dtype=float)
    else:
        accel_mag = np.sqrt(
            df["ax"].to_numpy(dtype=float) ** 2
            + df["ay"].to_numpy(dtype=float) ** 2
            + df["az"].to_numpy(dtype=float) ** 2
        )

    if "gyro_mag" in df.columns:
        gyro_mag = df["gyro_mag"].to_numpy(dtype=float)
    else:
        gyro_mag = np.sqrt(
            df["gx"].to_numpy(dtype=float) ** 2
            + df["gy"].to_numpy(dtype=float) ** 2
            + df["gz"].to_numpy(dtype=float) ** 2
        )

    accel_mag_mean = float(np.mean(accel_mag))
    accel_mag_std = float(np.std(accel_mag))
    gyro_mag_mean = float(np.mean(gyro_mag))
    gyro_mag_std = float(np.std(gyro_mag))

    if len(accel_mag) >= 2:
        jerk = np.diff(accel_mag) * float(max(1, sampling_hz))
        jerk_rms = float(np.sqrt(np.mean(jerk ** 2)))
    else:
        jerk_rms = 0.0

    return {
        "heel_mean": round(heel_mean, 4),
        "mid_mean": round(mid_mean, 4),
        "toe_mean": round(toe_mean, 4),
        "pressure_mean": round(pressure_mean, 4),
        "pressure_std": round(pressure_std, 4),
        "pressure_max": round(pressure_max, 4),
        "pressure_rms": round(pressure_rms, 4),
        "heel_to_toe_ratio": round(heel_to_toe_ratio, 4),
        "heel_share": round(heel_share, 4),
        "mid_share": round(mid_share, 4),
        "toe_share": round(toe_share, 4),
        "cop_shift": round(cop_shift, 4),
        "accel_mag_mean": round(accel_mag_mean, 4),
        "accel_mag_std": round(accel_mag_std, 4),
        "gyro_mag_mean": round(gyro_mag_mean, 4),
        "gyro_mag_std": round(gyro_mag_std, 4),
        "jerk_rms": round(jerk_rms, 4),
    }


def compute_personalized_z_features(
    base_features: dict[str, float],
    baseline_mean: dict[str, float] | None,
    baseline_std: dict[str, float] | None,
) -> dict[str, float]:
    """Compute z = (x - mu) / (sigma + eps) safely with low-variance protection."""
    if not baseline_mean or not baseline_std:
        z_dict = {z_name: 0.0 for z_name, _ in PERSONALIZED_SOURCE_FEATURES}
        z_dict["personalized_deviation_index"] = 0.0
        return z_dict

    z_values: list[float] = []
    z_dict: dict[str, float] = {}
    for z_name, base_key in PERSONALIZED_SOURCE_FEATURES:
        x = float(base_features.get(base_key, 0.0))
        mu = float(baseline_mean.get(base_key, x))
        sigma = float(baseline_std.get(base_key, 1.0))
        # Safe variance floor avoids division-by-zero or explosive z-scores on low-variance features
        safe_sigma = max(abs(sigma), 0.05 * max(abs(mu), 1.0), 0.05)
        z = float(np.clip((x - mu) / (safe_sigma + config.EPSILON), -10.0, 10.0))
        z_dict[z_name] = round(z, 4)
        z_values.append(z)

    deviation_index = float(np.sqrt(np.mean(np.square(z_values)))) if z_values else 0.0
    z_dict["personalized_deviation_index"] = round(deviation_index, 4)
    return z_dict


def extract_window_features(
    df: pd.DataFrame,
    calibration: dict[str, Any] | None = None,
    sampling_hz: int = config.DEFAULT_SIMULATION_HZ,
) -> dict[str, float]:
    """Extract full 26-feature vector (17 base + 9 personalized) consistently."""
    base = extract_base_features(df, sampling_hz=sampling_hz)
    mean_map = calibration.get("baseline_mean") if calibration else None
    std_map = calibration.get("baseline_std") if calibration else None
    personalized = compute_personalized_z_features(base, mean_map, std_map)
    return {**base, **personalized}


def features_to_vector(features: dict[str, float]) -> np.ndarray:
    """Convert feature dict to ordered 2D NumPy array matching ALL_FEATURE_NAMES."""
    return np.array([[float(features.get(name, 0.0)) for name in config.ALL_FEATURE_NAMES]], dtype=float)
