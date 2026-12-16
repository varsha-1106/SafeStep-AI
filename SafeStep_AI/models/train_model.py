"""Reproducible synthetic dataset generator and Random Forest training pipeline.

Important methodological notes:
  - Uses synthetic simulation episodes generated with fixed random seeds.
  - Prevents data leakage by splitting strictly at the EPISODE/SUBJECT level
    using non-overlapping sensor windows (never splitting overlapping windows
    randomly across train and test).
  - Clearly tags all metrics as synthetic-data testing, not real-world clinical validation.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import GroupShuffleSplit

import config
from database.database import DatabaseManager
from modules.calibration import compute_baseline_statistics
from modules.feature_extraction import extract_base_features, extract_window_features
from modules.preprocessing import preprocess_window
from modules.sensor_simulator import SensorSimulator

SCENARIO_LABELS = {
    "Normal Walking": 0,
    "Unusual Pressure Distribution": 1,
    "Unstable Walking Pattern": 1,
    "Sudden Movement": 1,
    "Irregular Gait Pattern": 1,
}


def generate_synthetic_feature_dataset(
    n_subjects: int = 16,
    windows_per_scenario: int = 12,
    sampling_hz: int = config.DEFAULT_SIMULATION_HZ,
    seed: int = config.RANDOM_SEED,
    save_sample_csv: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate leak-free synthetic gait dataset across simulated subjects and scenarios.

    For each simulated subject:
      1. Generate a dedicated calibration episode of Normal Walking to compute that
         subject's personal baseline (mu, sigma).
      2. Generate separate non-overlapping evaluation episodes for each scenario
         and extract ALL_FEATURE_NAMES against that subject's baseline.
    """
    rows: list[dict[str, Any]] = []
    sample_raw_frames: list[pd.DataFrame] = []
    window_size = config.WINDOW_SIZE_SAMPLES

    for subj_idx in range(n_subjects):
        foot_len = 235.0 + (subj_idx % 8) * 6.5
        sim = SensorSimulator(seed=seed + subj_idx * 101, sampling_hz=sampling_hz)
        sim.set_user_gait_profile(user_id=subj_idx + 1, foot_length_mm=foot_len)

        # 1. Subject calibration baseline from dedicated normal-walking samples
        cal_samples = sim.next_batch(count=window_size * 8, scenario="Normal Walking")
        cal_df = preprocess_window(cal_samples)
        cal_windows = [
            extract_base_features(cal_df.iloc[s : s + window_size], sampling_hz=sampling_hz)
            for s in range(0, len(cal_df) - window_size + 1, window_size)
        ]
        b_mean, b_std = compute_baseline_statistics(cal_windows)
        calibration = {"baseline_mean": b_mean, "baseline_std": b_std}

        # 2. Independent scenario episodes (non-overlapping windows)
        for scenario, label in SCENARIO_LABELS.items():
            # Reset simulator phase offset slightly per episode
            episode_samples = sim.next_batch(count=window_size * windows_per_scenario, scenario=scenario)
            ep_df = preprocess_window(episode_samples)

            if subj_idx == 0 and len(sample_raw_frames) < 5:
                tagged = ep_df[["timestamp", "scenario", "heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz"]].copy()
                tagged["label"] = label
                sample_raw_frames.append(tagged.head(60))

            for start in range(0, len(ep_df) - window_size + 1, window_size):
                chunk = ep_df.iloc[start : start + window_size]
                feats = extract_window_features(chunk, calibration=calibration, sampling_hz=sampling_hz)
                feats["label"] = label
                feats["scenario"] = scenario
                feats["subject_group"] = subj_idx
                rows.append(feats)

    feature_df = pd.DataFrame(rows)
    if save_sample_csv and sample_raw_frames:
        sample_csv_df = pd.concat(sample_raw_frames, ignore_index=True)
        config.SAMPLE_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        sample_csv_df.to_csv(config.SAMPLE_DATA_PATH, index=False)

    return feature_df, (pd.concat(sample_raw_frames, ignore_index=True) if sample_raw_frames else pd.DataFrame())


def validate_dataset(df: pd.DataFrame) -> None:
    """Validate dataset integrity, feature completeness, and label balance."""
    if df.empty:
        raise ValueError("Training dataset is empty.")
    missing_cols = [c for c in config.ALL_FEATURE_NAMES + ["label", "subject_group"] if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Dataset missing required columns: {missing_cols}")
    if df[config.ALL_FEATURE_NAMES].isna().any().any():
        raise ValueError("Dataset contains NaN feature values.")
    unique_labels = set(df["label"].unique().tolist())
    if unique_labels != {0, 1}:
        raise ValueError(f"Expected binary labels {{0, 1}}, found {unique_labels}.")


def train_and_save_model(
    db: DatabaseManager | None = None,
    n_estimators: int = 150,
    max_depth: int = 12,
    seed: int = config.RANDOM_SEED,
) -> dict[str, Any]:
    """Train RandomForestClassifier with group-aware train/test split and persist artifact."""
    feature_df, _ = generate_synthetic_feature_dataset(seed=seed, save_sample_csv=True)
    validate_dataset(feature_df)

    X = feature_df[config.ALL_FEATURE_NAMES]
    y = feature_df["label"].to_numpy(dtype=int)
    groups = feature_df["subject_group"].to_numpy(dtype=int)

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed)
    train_idx, test_idx = next(splitter.split(X, y, groups=groups))

    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y[train_idx], y[test_idx]

    clf = RandomForestClassifier(
        n_estimators=int(n_estimators),
        max_depth=int(max_depth),
        min_samples_leaf=3,
        class_weight="balanced",
        random_state=seed,
        n_jobs=-1,
    )
    clf.fit(X_train, y_train)

    y_pred = clf.predict(X_test)
    accuracy = float(accuracy_score(y_test, y_pred))
    precision = float(precision_score(y_test, y_pred, zero_division=0))
    recall = float(recall_score(y_test, y_pred, zero_division=0))
    f1 = float(f1_score(y_test, y_pred, zero_division=0))
    cm = confusion_matrix(y_test, y_pred, labels=[0, 1]).tolist()

    importances = {
        name: round(float(imp), 5)
        for name, imp in sorted(
            zip(config.ALL_FEATURE_NAMES, clf.feature_importances_),
            key=lambda x: x[1],
            reverse=True,
        )
    }

    trained_at = datetime.now().isoformat(timespec="seconds")
    metadata = {
        "model_name": "RandomForestClassifier",
        "dataset_type": "Synthetic Simulation Dataset (Subject-Grouped Split)",
        "n_samples_total": int(len(feature_df)),
        "n_train_samples": int(len(X_train)),
        "n_test_samples": int(len(X_test)),
        "n_features": len(config.ALL_FEATURE_NAMES),
        "feature_names": config.ALL_FEATURE_NAMES,
        "random_seed": seed,
        "n_estimators": int(n_estimators),
        "max_depth": int(max_depth),
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "confusion_matrix": cm,
        "feature_importances": importances,
        "trained_at": trained_at,
        "validation_note": "Evaluated on held-out synthetic subjects only (not real-world clinical data).",
    }

    bundle = {
        "model": clf,
        "metadata": metadata,
    }
    config.MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, config.MODEL_PATH)
    config.MODEL_METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    if db is not None:
        db.insert_training_record(
            model_name="RandomForestClassifier",
            dataset_type=metadata["dataset_type"],
            n_samples=metadata["n_samples_total"],
            n_features=metadata["n_features"],
            accuracy=metadata["accuracy"],
            precision_score=metadata["precision"],
            recall_score=metadata["recall"],
            f1_score=metadata["f1_score"],
            confusion_matrix=cm,
            feature_importances=importances,
            trained_at=trained_at,
        )

    return metadata


if __name__ == "__main__":
    database = DatabaseManager()
    summary = train_and_save_model(db=database)
    print(json.dumps(summary, indent=2))
