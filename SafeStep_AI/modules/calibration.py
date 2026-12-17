"""Adaptive personalized calibration engine for SafeStep AI."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np

import config
from database.database import DatabaseManager
from modules.feature_extraction import extract_base_features
from modules.preprocessing import preprocess_window
from modules.sensor_simulator import SensorSimulator


def compute_baseline_statistics(
    windows_features: list[dict[str, float]],
) -> tuple[dict[str, float], dict[str, float]]:
    """Calculate per-feature mean (mu) and standard deviation (sigma) from normal-walking windows."""
    if not windows_features:
        raise ValueError("No feature windows provided for calibration baseline calculation.")

    baseline_mean: dict[str, float] = {}
    baseline_std: dict[str, float] = {}
    for key in config.BASE_FEATURE_NAMES:
        vals = np.array([float(w[key]) for w in windows_features], dtype=float)
        mu = float(np.mean(vals))
        sigma = float(np.std(vals))
        # Store raw sigma with a tiny floor so low-variance features remain safe
        baseline_mean[key] = round(mu, 4)
        baseline_std[key] = round(max(sigma, 1e-4), 4)
    return baseline_mean, baseline_std


@lru_cache(maxsize=8)
def default_calibration(sampling_hz: int = config.DEFAULT_SIMULATION_HZ) -> dict[str, Any]:
    """Typical normal-walking baseline for a wearer who has not been calibrated yet.

    The model was trained on deviations from a baseline. Without one those features are all
    zero and the risk score stalls near 55%, under the confidence gate, so a slip could
    never be confirmed.
    """
    sim = SensorSimulator(seed=config.RANDOM_SEED, sampling_hz=sampling_hz)
    size = config.WINDOW_SIZE_SAMPLES
    df = preprocess_window(sim.next_batch(count=size * 8, scenario="Normal Walking"))
    windows = [
        extract_base_features(df.iloc[start : start + size], sampling_hz=sampling_hz)
        for start in range(0, len(df) - size + 1, size)
    ]
    mean, std = compute_baseline_statistics(windows)
    return {"baseline_mean": mean, "baseline_std": std}


def run_simulated_calibration(
    db: DatabaseManager,
    user: dict[str, Any],
    duration_sec: float = 6.0,
    sampling_hz: int = config.DEFAULT_SIMULATION_HZ,
    seed_offset: int = 0,
) -> dict[str, Any]:
    """Collect simulated normal-walking samples for a user, extract windows, and save baseline."""
    user_id = int(user["user_id"])
    foot_length_mm = float(user.get("foot_length_mm", 265.0))
    total_samples = max(config.WINDOW_SIZE_SAMPLES * 3, int(round(duration_sec * sampling_hz)))

    sim = SensorSimulator(seed=config.RANDOM_SEED + user_id * 17 + seed_offset, sampling_hz=sampling_hz)
    sim.set_user_gait_profile(user_id=user_id, foot_length_mm=foot_length_mm)
    sim.set_scenario("Normal Walking")

    samples = sim.next_batch(count=total_samples, scenario="Normal Walking")
    df = preprocess_window(samples)

    window_size = min(config.WINDOW_SIZE_SAMPLES, max(10, len(df) // 3))
    windows_features: list[dict[str, float]] = []
    for start in range(0, len(df) - window_size + 1, window_size):
        chunk = df.iloc[start : start + window_size]
        windows_features.append(extract_base_features(chunk, sampling_hz=sampling_hz))

    if not windows_features:
        raise ValueError("Insufficient samples collected to compute calibration windows.")

    baseline_mean, baseline_std = compute_baseline_statistics(windows_features)
    calibration_id = db.save_calibration_profile(
        user_id=user_id,
        baseline_mean=baseline_mean,
        baseline_std=baseline_std,
        sample_count=len(df),
        duration_sec=duration_sec,
    )

    return {
        "calibration_id": calibration_id,
        "user_id": user_id,
        "sample_count": len(df),
        "window_count": len(windows_features),
        "duration_sec": duration_sec,
        "baseline_mean": baseline_mean,
        "baseline_std": baseline_std,
    }


def calibrate_from_readings(
    db: DatabaseManager,
    user_id: int,
    samples: list[dict[str, Any]],
    sampling_hz: int = config.DEFAULT_SIMULATION_HZ,
) -> dict[str, Any]:
    """Compute and persist a personalized calibration profile from live/buffered readings."""
    df = preprocess_window(samples)
    if len(df) < config.WINDOW_SIZE_SAMPLES:
        raise ValueError(
            f"Need at least {config.WINDOW_SIZE_SAMPLES} valid samples to calibrate (received {len(df)})."
        )

    windows_features: list[dict[str, float]] = []
    for start in range(0, len(df) - config.WINDOW_SIZE_SAMPLES + 1, config.WINDOW_SIZE_SAMPLES):
        chunk = df.iloc[start : start + config.WINDOW_SIZE_SAMPLES]
        windows_features.append(extract_base_features(chunk, sampling_hz=sampling_hz))

    baseline_mean, baseline_std = compute_baseline_statistics(windows_features)
    duration_sec = round(len(df) / max(1, sampling_hz), 2)
    calibration_id = db.save_calibration_profile(
        user_id=user_id,
        baseline_mean=baseline_mean,
        baseline_std=baseline_std,
        sample_count=len(df),
        duration_sec=duration_sec,
    )
    return {
        "calibration_id": calibration_id,
        "user_id": user_id,
        "sample_count": len(df),
        "window_count": len(windows_features),
        "duration_sec": duration_sec,
        "baseline_mean": baseline_mean,
        "baseline_std": baseline_std,
    }
